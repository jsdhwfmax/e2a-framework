from dataclasses import replace
import time

import pytest
import e2a
import e2a_base
from e2a.port_contract import FakeClock, check_conversation_store

USER = e2a.Identity('a', 'alice')


def test_registry():
    called = []
    decision = e2a.RouteDecision('lookup', {'id': 1}, 'direct', confidence=1)
    binding = e2a.RouteBinding('direct', 'read', {'id': int},
                               lambda who, args: who == USER and args['id'] == 1,
                               lambda who, args: called.append(args['id']), min_confidence=0.5)
    router = e2a.IntentRouter({'lookup': binding}, lambda text: decision if text else None,
                              lambda text: called.append('inference'))
    assert router.route('', explicit=decision) is decision
    assert router.route('sure') is decision
    assert not called
    assert router.route('').clarification
    called.clear()
    for bad in (replace(decision, capability_id='unknown'), replace(decision, mode='workflow'),
                replace(decision, arguments={'id': 2}), replace(decision, clarification='which?'),
                replace(decision, confidence=float('nan'))):
        with pytest.raises(PermissionError):
            router.dispatch(bad, USER, allowed={'lookup'})
    for who in (e2a.Identity('b', 'alice'), e2a.Identity('a', 'bob'), e2a.Identity('a')):
        with pytest.raises(PermissionError):
            router.dispatch(decision, who, allowed={'lookup'})
    with pytest.raises(PermissionError):
        router.dispatch(decision, USER, allowed=set())
    for args in ({'id': True}, {'id': 1, 'tenant_id': 'a'}, {}):
        with pytest.raises(ValueError):
            router.dispatch(replace(decision, arguments=args), USER, allowed={'lookup'})
    with pytest.raises(ValueError):
        e2a.IntentRouter({'write': replace(binding, mode='adaptive', risk='material')}, None)
    router.dispatch(decision, USER, allowed={'lookup'})
    assert called == [1]


def test_conversation_contract_and_retention():
    def make(clock):
        return e2a.InMemoryConversationStore(retention_seconds=10, clock=clock,
                                             redact=lambda text: text.replace('secret', '***'))
    assert check_conversation_store(make)
    clock = FakeClock()
    store = make(clock)
    store.create(USER, 'c', participants={'alice', 'bob'})
    m = e2a.ConversationMessage('turn', 'secret', (e2a.EvidenceRef('line', 'v1'),),
                                e2a.WorkflowRef('w', 'pending'))
    assert store.compare_and_append(USER, 'c', 0, m).messages == (replace(m, text='***'),)
    with pytest.raises(PermissionError):
        store.delete(e2a.Identity('a', 'bob'), 'c', 1)
    with pytest.raises(e2a.ConversationConflict):
        store.delete(USER, 'c', 0)
    clock.advance(10)
    with pytest.raises(PermissionError):
        store.load(USER, 'c')


def test_approval_is_exact_and_current():
    source = e2a.ArgumentSource(e2a.SourceKind.READ, 'ledger', 'a', time.time(), 'v1', 123)
    args = {'cents': source}
    saved = e2a.operation_digest(USER, 'adjust', '7', args)

    def check(who=USER, op='adjust', rev='7', fact=source, fresh=True, digest=saved):
        return e2a.verify_approval(digest, who, op, rev, {'cents': fact}, max_age=30,
                                   current=lambda *_: fresh)

    assert check() == {'cents': 123}
    for change in (dict(who=e2a.Identity('a', 'other')), dict(who=e2a.Identity('b', 'alice')),
                   dict(op='credit'), dict(rev='8'), dict(fresh=False),
                   dict(fact=replace(source, value=124)), dict(fact=replace(source, version='v2'))):
        with pytest.raises(PermissionError):
            check(**change)
    old = replace(source, observed_at=time.time() - 100)
    with pytest.raises(PermissionError):
        check(fact=old, digest=e2a.operation_digest(USER, 'adjust', '7', {'cents': old}))


def test_turn_budget(monkeypatch):
    monkeypatch.setenv('ADAPTIVE_MODEL_CALLS', '2')
    assert e2a.TurnBudget().limits['model_calls'] == 2
    b = e2a.TurnBudget({'adaptive_model_calls': 3}, overrides={'adaptive_model_calls': 1})
    with b.reserve('model', depth=1, tokens=1, cost_micros=2):
        with pytest.raises(e2a.BudgetExceeded):
            with b.reserve('tool', depth=1, cost_micros=0):
                pytest.fail()
    with pytest.raises(e2a.BudgetExceeded):
        with b.reserve('model', depth=1, tokens=1, cost_micros=0):
            pytest.fail()
    for key in ('tokens', 'depth', 'cost_micros'):
        with pytest.raises(e2a.BudgetExceeded):
            with b.reserve('tool', **{**dict(depth=1, cost_micros=0), key: b.limits[key] + 1}):
                pytest.fail()
    assert b.used['cost_micros'] == 2
    with pytest.raises(e2a.DeadlineExceeded):
        with e2a.TurnBudget(deadline=e2a.Deadline.after(-1)).reserve('tool', depth=1, cost_micros=0):
            pytest.fail()
    assert e2a_base.TurnBudget is e2a.TurnBudget


def test_failed_turn_reservations_and_tool_limit():
    budget = e2a.TurnBudget({'adaptive_tool_calls': 1})
    with pytest.raises(ValueError):
        with budget.reserve('model', depth=1, tokens=2):
            pytest.fail()
    with pytest.raises(OSError):
        with budget.reserve('tool', depth=1, cost_micros=0):
            raise OSError('no response')
    with pytest.raises(e2a.BudgetExceeded):
        with budget.reserve('tool', depth=1, cost_micros=0):
            pytest.fail()
    with budget.reserve('model', depth=2, tokens=2, cost_micros=3):
        assert budget.used['tool_calls'] == 1


def test_deleted_history_cannot_be_replaced_during_redaction():
    def redact(text):
        store.delete(USER, 'c', 0)
        store.create(USER, 'c', participants={'alice'})
        return text

    store = e2a.InMemoryConversationStore(retention_seconds=60, redact=redact)
    store.create(USER, 'c', participants={'alice'})
    with pytest.raises(e2a.ConversationConflict):
        store.compare_and_append(USER, 'c', 0, e2a.ConversationMessage('m', 'hidden'))
    assert not store.load(USER, 'c').messages


@pytest.mark.parametrize("score", [None, 0.05, float("nan"), float("inf"), -1, True, "0.9"])
def test_confidence_gate_clarifies_and_blocks_direct_dispatch(score):
    def unexpected(*args):
        pytest.fail("ineligible decision reached a handler")

    decision = e2a.RouteDecision("lookup", {"id": 1}, "direct", confidence=score)
    binding = e2a.RouteBinding("direct", "read", {"id": int}, lambda *_: True, unexpected,
                               min_confidence=0.7)
    router = e2a.IntentRouter({"lookup": binding}, lambda _: None, lambda _: decision)
    clarified = router.route("ambiguous")
    assert clarified.mode == "clarify" and clarified.reason == "insufficient_confidence"
    with pytest.raises(PermissionError):
        router.dispatch(decision, USER, allowed={"lookup"})


def test_confidence_boundary_and_trusted_rule_keep_dispatch_semantics():
    decision = e2a.RouteDecision("lookup", {"id": 1}, "direct")
    binding = e2a.RouteBinding("direct", "read", {"id": int}, lambda *_: True,
                               lambda _, args: args["id"], min_confidence=0.7)
    router = e2a.IntentRouter({"lookup": binding}, lambda text: decision if text == "exact" else None,
                              lambda _: replace(decision, confidence=0.7))
    assert router.dispatch(router.route("exact"), USER, allowed={"lookup"}) == 1
    assert router.dispatch(router.route("classified"), USER, allowed={"lookup"}) == 1
    with pytest.raises(ValueError):
        e2a.IntentRouter({"lookup": replace(binding, min_confidence=float("nan"))}, None)


def test_approval_clock_skew_is_opt_in_and_future_only(monkeypatch):
    monkeypatch.setattr(e2a.provenance.time, "time", lambda: 100.0)

    def verify(at, **policy):
        facts = {"cents": e2a.ArgumentSource(e2a.SourceKind.READ, "ledger", "a", at, "v1", 123)}
        digest = e2a.operation_digest(USER, "adjust", "7", facts)
        current = policy.pop("current", lambda *_: True)
        return e2a.verify_approval(digest, USER, "adjust", "7", facts, max_age=30,
                                   current=current, **policy)

    assert verify(100) == {"cents": 123}
    assert verify(102, future_skew_seconds=2) == {"cents": 123}
    assert verify(70, future_skew_seconds=2) == {"cents": 123}
    for timestamp, policy in ((102, {}), (102.01, {"future_skew_seconds": 2}),
                              (69.99, {"future_skew_seconds": 2}),
                              (102, {"future_skew_seconds": 2, "current": lambda *_: False})):
        with pytest.raises(PermissionError):
            verify(timestamp, **policy)
    for invalid in (True, -0.01, 5.01, float("nan"), float("inf"), "2"):
        with pytest.raises(ValueError, match="tolerance"):
            verify(100, future_skew_seconds=invalid)


@pytest.mark.parametrize("floor", [None, 0])
def test_classifier_requires_positive_route_floor(floor):
    binding = e2a.RouteBinding("direct", "read", {}, lambda *_: True, lambda *_: None,
                               min_confidence=floor)
    with pytest.raises(ValueError, match="positive confidence floor"):
        e2a.IntentRouter({"lookup": binding}, lambda _: None, lambda _: None)
    e2a.IntentRouter({"lookup": binding}, lambda _: None)
