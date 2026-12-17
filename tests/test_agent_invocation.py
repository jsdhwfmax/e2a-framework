import asyncio
import json
import logging
from threading import Event

import pytest
from pydantic import BaseModel, ConfigDict

from e2a import (BaseAgent, BaseLLMAgentService, CapabilityReadTool, CapabilityRegistry,
                 CapabilitySpec, Identity, ImplementationBinding, LocalAgentDelegate,
                 LocalAgentExecutor, ReadAccess, RequestContext, SpecialistModelBudget,
                 ToolDenied, TurnBudget)


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: str


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str


class Deterministic(BaseAgent):
    def _build_messages(self, state, ctx):
        state["response"] = {"value": state["arguments"]["record_id"]}
        return None


class ModelSpecialist(BaseAgent):
    def _build_messages(self, state, ctx):
        return [{"role": "user", "content": state["arguments"]["record_id"]}]

    def _evaluate_output(self, response, state, ctx):
        return float(response["text"] == "verified")

    def _fallback(self, state, ctx):
        return {"value": "unverified"}


class CountingModel(BaseLLMAgentService):
    def __init__(self, usage):
        super().__init__(config={"pod_concurrency": 1, "tenant_concurrency": 1})
        self.usage = usage
        self.calls = 0

    async def _dispatch_upstream_call(self, messages, model_id, temperature, max_tokens,
                                      tools, stop_sequences, cache_handle, config, **kwargs):
        self.calls += 1
        assert max_tokens == 8
        assert not tools and cache_handle is None
        return {"text": "verified", "usage": self.usage}

    async def _dispatch_upstream_stream(self, *args, **kwargs):
        pytest.fail("delegation must not stream")


class CallsChild(BaseAgent):
    def _build_messages(self, state, ctx):
        return None

    def _prepare(self, state, ctx, io_read, messages):
        result = io_read.call("nested", state["arguments"])
        if result["status"] == "DENIED":
            raise ToolDenied("nested read denied")
        state["response"] = result.get("body") or {"value": result["status"]}


def allow(identity, args):
    return identity.tenant_id == "finance" and identity.subject == "reader"


IDENTITY = Identity("finance", "reader")
ARGS = {"record_id": "r123"}


def read_tool(name, handler, budget=None, *, identity=IDENTITY, cost_micros=0):
    binding = ImplementationBinding(f"finance.{name}", 1, (1,),
                                    "agent" if isinstance(handler, LocalAgentDelegate) else "service",
                                    "local", "read", 0, handler, allow, cost_micros=cost_micros)
    spec = CapabilitySpec(f"finance.{name}", 1, "Look up an answer", Arguments, Answer,
                          "read", allow, (binding,))
    return CapabilityReadTool(CapabilityRegistry([spec]), spec.capability_id, 1, identity=identity,
                              granted_implementations={binding.implementation_id}, budget=budget)


@pytest.fixture
def pool():
    executor = LocalAgentExecutor(2)
    try:
        yield executor
    finally:
        executor.close()


def access(tool):
    ctx = RequestContext.begin(tenant_id="finance", correlation_id="root",
                               idempotency_key="parent-effect", trace={"execution_id": "parent"})
    return ReadAccess(ctx, tools={"go": tool})


def test_nested_read_inherits_correlation_and_one_budget_without_holding_leaf_slot(pool):
    budget = TurnBudget({"adaptive_concurrency": 1})
    seen = []

    async def leaf(args, ctx):
        seen.append(dict(ctx.trace))
        assert ctx.correlation_id == "root" and ctx.tenant_id == "finance"
        assert ctx.idempotency_key is None and ctx.deadline.remaining() <= budget.deadline.remaining() + 0.01
        return {"value": args.record_id}

    nested = read_tool("nested", leaf)
    parent = LocalAgentDelegate(pool, CallsChild, lambda response: response,
                                config={"tools": {"nested": nested}}, granted_tools={"nested"})
    bound = access(read_tool("parent", parent, budget))
    for _ in range(2):
        assert bound.call("go", ARGS)["body"] == {"value": "r123"}
    assert budget.used["tool_calls"] == budget.used["delegation_calls"] == 2
    assert budget.used["model_calls"] == 0
    assert all(trace["parent_execution_id"] == "parent" for trace in seen)
    assert seen[0]["execution_id"] != seen[1]["execution_id"]


@pytest.mark.parametrize("usage,status", [
    ({"input_tokens": 5, "output_tokens": 2}, "COMPLETED"),
    (None, "EXHAUSTED"),
    ({"input_tokens": 5, "output_tokens": 9}, "EXHAUSTED"),
])
def test_nested_model_uses_one_provider_permit_and_explicit_usage(pool, usage, status):
    budget = TurnBudget({"adaptive_concurrency": 1, "adaptive_model_calls": 1})
    llm = CountingModel(usage)
    delegate = LocalAgentDelegate(pool, ModelSpecialist, lambda response: {"value": response["text"]},
                                  config={"llm_service": llm}, model=SpecialistModelBudget(8, 1))
    nested = read_tool("nested", delegate, cost_micros=13)
    parent = LocalAgentDelegate(pool, CallsChild, lambda response: response,
                                config={"tools": {"nested": nested}}, granted_tools={"nested"})
    result = asyncio.run(access(read_tool("parent", parent, budget)).acall("go", ARGS))
    assert result["body"] == {"value": "verified" if status == "COMPLETED" else status}
    assert llm.calls == budget.used["model_calls"] == 1
    assert budget.used["delegation_calls"] == 2
    assert budget.used["tool_calls"] == 0
    messages = [{"role": "user", "content": "r123"}]
    assert budget.used["cost_micros"] == 13 + len(json.dumps(messages).encode()) + 128 + 8


def test_enforces_worker_and_delegation_caps_and_removes_material_access():
    executor = LocalAgentExecutor(1)
    budget = TurnBudget({"adaptive_delegation_calls": 2})
    try:
        inner = read_tool("nested", LocalAgentDelegate(executor, Deterministic, lambda response: response))
        outer = LocalAgentDelegate(executor, CallsChild, lambda response: response,
                                   config={"tools": {"nested": inner}}, granted_tools={"nested"})
        bound = access(read_tool("outer", outer, budget))
        assert bound.call("go", ARGS)["body"] == {"value": "UNAVAILABLE"}
        assert bound.call("go", ARGS)["body"] == {"value": "UNAVAILABLE"}
        assert bound.call("go", ARGS)["status"] == "EXHAUSTED"

        class Material(Deterministic):
            def _act(self, state, ctx, io_modify):
                pytest.fail("material hook ran")

        delegate = LocalAgentDelegate(executor, Material, lambda response: response)
        assert access(read_tool("material", delegate, TurnBudget())).call("go", ARGS)["status"] == "DENIED"
    finally:
        executor.close()


def test_refuses_direct_and_transitive_escalation(pool):
    async def secret(args, ctx):
        pytest.fail("a specialist expanded its grants")

    nested = read_tool("nested", secret)
    denied = LocalAgentDelegate(pool, CallsChild, lambda response: response, config={"tools": {"nested": nested}})
    scoped = access(read_tool("ungranted", denied, TurnBudget()))
    assert scoped.call("go", ARGS)["status"] == "FAILED"
    inner = LocalAgentDelegate(pool, CallsChild, lambda response: response,
                               config={"tools": {"nested": nested}}, granted_tools={"nested"})
    intermediate = read_tool("intermediate", inner)

    class Outer(BaseAgent):
        def _build_messages(self, state, ctx):
            state["response"] = {"value": "isolated"}
            return None

        def _prepare(self, state, ctx, io_read):
            result = io_read.call("intermediate", state["arguments"])
            assert result["status"] == "FAILED"

    async def granted(args, ctx):
        return {"value": "different resource"}

    parent_tool = read_tool("permitted", granted)
    outer = LocalAgentDelegate(
        pool, Outer, lambda response: response,
        config={"tools": {"intermediate": intermediate, "nested": parent_tool}},
        granted_tools={"intermediate", "nested"},
    )
    assert access(read_tool("outer", outer, TurnBudget())).call("go", ARGS)["body"] == {"value": "isolated"}


def test_repeated_active_binding_is_refused_before_allocating_another_worker(pool):
    recursive = []

    class Reentrant(Deterministic):
        def _prepare(self, state, ctx, io_read):
            result = access(recursive[0]).call("go", state["arguments"])
            assert result["status"] == "DENIED"

    budget = TurnBudget()
    delegate = LocalAgentDelegate(pool, Reentrant, lambda response: response)
    recursive.append(read_tool("recursive", delegate, budget))
    assert access(recursive[0]).call("go", ARGS)["body"] == {"value": "r123"}
    assert budget.used["delegation_calls"] == 1


def test_cancelled_worker_keeps_its_slot_until_it_finishes():
    started, release, finished = Event(), Event(), Event()
    late_statuses = []
    executor = LocalAgentExecutor(1)

    async def must_not_read(args, ctx):
        pytest.fail("cancelled specialist started another read")

    class Slow(Deterministic):
        def _prepare(self, state, ctx, io_read):
            started.set()
            try:
                assert release.wait(5)
                late_statuses.append(io_read.call("late", state["arguments"])["status"])
            finally:
                finished.set()

    async def run():
        budget = TurnBudget()
        delegate = LocalAgentDelegate(executor, Slow, lambda response: response,
                                      config={"tools": {"late": read_tool("late", must_not_read)}},
                                      granted_tools={"late"})
        bound = access(read_tool("slow", delegate, budget, cost_micros=7))
        task = asyncio.create_task(bound.acall("go", ARGS))
        assert await asyncio.to_thread(started.wait, 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not finished.is_set()
        assert (await bound.acall("go", ARGS))["status"] == "UNAVAILABLE"
        assert budget.used["delegation_calls"] == 1
        assert budget.used["cost_micros"] == 7

    try:
        asyncio.run(run())
    finally:
        release.set()
        executor.close()
    assert finished.is_set() and late_statuses == ["DEADLINE"]


def test_nested_depth_is_checked_before_the_factory_runs(pool):
    budget = TurnBudget({"adaptive_depth": 1})

    def unavailable():
        pytest.fail("a specialist was created beyond the depth limit")

    inner = read_tool("nested", LocalAgentDelegate(pool, unavailable, lambda response: response))
    outer = LocalAgentDelegate(pool, CallsChild, lambda response: response,
                               config={"tools": {"nested": inner}}, granted_tools={"nested"})
    result = access(read_tool("outer", outer, budget)).call("go", ARGS)
    assert result["body"] == {"value": "EXHAUSTED"}
    assert budget.used["delegation_calls"] == 1

@pytest.mark.parametrize("kind", ["workflow", "managed_agent", "adaptive"])
@pytest.mark.parametrize("local_alternative", [False, True])
def test_delegation_exclusions_are_auditable(pool, caplog, kind, local_alternative):
    async def forbidden(args, ctx):
        pytest.fail("excluded handler was called")

    async def local(args, ctx):
        return {"value": args.record_id}

    bindings = [ImplementationBinding("finance.excluded", 1, (1,), kind, "rest", "read", 0,
                                      forbidden, allow, cost_micros=0)]
    if local_alternative:
        bindings.append(ImplementationBinding("finance.local", 1, (1,), "service", "local", "read", 10,
                                              local, allow, cost_micros=0))
    spec = CapabilitySpec("finance.nested", 1, "Read one record", Arguments, Answer, "read", allow, tuple(bindings))
    nested = CapabilityReadTool(CapabilityRegistry([spec]), spec.capability_id, 1, identity=IDENTITY,
                                granted_implementations={binding.implementation_id for binding in bindings})
    class ChecksScopeReason(CallsChild):
        def _prepare(self, state, ctx, io_read, messages):
            result = io_read.call("nested", state["arguments"])
            if local_alternative:
                assert "reason" not in result
                state["response"] = result["body"]
            else:
                assert (result["status"], result["reason"]) == ("DENIED", "delegation_scope")
                raise ToolDenied("nested read denied")

    parent = LocalAgentDelegate(pool, ChecksScopeReason, lambda response: response,
                                config={"tools": {"nested": nested}}, granted_tools={"nested"})
    with caplog.at_level(logging.INFO, logger="e2a.capability_resolution"):
        result = access(read_tool("parent", parent, TurnBudget())).call("go", ARGS)
    assert result["status"] == ("COMPLETED" if local_alternative else "DENIED")
    record, = [row for row in caplog.records if row.msg == "capability_binding_skipped"]
    assert (record.status, record.reason, record.implementation_kind) == ("SKIPPED", "delegation_scope", kind)
    assert record.implementation_id == "finance.excluded"
    assert "r123" not in str(record.__dict__) and "finance.excluded" not in str(result)


def test_parallel_specialists_isolate_partial_failure_under_one_budget(pool):
    started, release = Event(), Event()

    class Slow(Deterministic):
        def _prepare(self, state, ctx, io_read):
            started.set()
            assert release.wait(4)

    class Failing(Deterministic):
        def _prepare(self, state, ctx, io_read):
            raise RuntimeError("specialist fixture failed")

    async def run():
        budget = TurnBudget({"adaptive_concurrency": 1, "adaptive_delegation_calls": 2})
        slow = access(read_tool("slow", LocalAgentDelegate(pool, Slow, lambda value: value),
                                budget, cost_micros=3))
        failing = access(read_tool("failing", LocalAgentDelegate(pool, Failing, lambda value: value),
                                   budget, cost_micros=5))
        sibling = asyncio.create_task(slow.acall("go", ARGS))
        try:
            assert await asyncio.to_thread(started.wait, 2)
            assert (await failing.acall("go", ARGS))["status"] == "FAILED"
            assert not sibling.done()
            assert (await failing.acall("go", ARGS))["status"] == "EXHAUSTED"
        finally:
            release.set()
            successful = await sibling
        assert successful["status"] == "COMPLETED"
        assert successful["body"] == {"value": "r123"}
        assert budget.used["delegation_calls"] == 2
        assert budget.used["cost_micros"] == 8
        assert budget.used["tool_calls"] == 0

    asyncio.run(run())
