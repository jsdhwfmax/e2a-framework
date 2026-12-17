import asyncio
from dataclasses import replace

import pytest
from pydantic import BaseModel, ConfigDict

from e2a import (CapabilityRoute, IntentRouter, RouteDecision, CapabilityReadTool, CapabilityReadUnavailable, CapabilityRegistry, CapabilitySpec,
                 Deadline, Identity, ImplementationBinding, MCPToolService, ModifyAccess,
                 PhysicalOutcome, ReadAccess, RequestContext, RestToolService, ToolDenied, TurnBudget)


class RecordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: str


class RecordOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    count: int


IDENTITY = Identity("tenant", "analyst", ["read"])


def allow(who, args):
    return who.tenant_id == "tenant" and "read" in who.roles and args.record_id == "record"


def candidate(name, handler, *, transport="local", priority=10, **metadata):
    return ImplementationBinding(f"finance.{name}", 1, (1,), "service", transport, "read",
                                 priority, handler, metadata.pop("authorize", allow), **metadata)


def logical_tool(*bindings, authorize=allow, **policy):
    spec = CapabilitySpec("finance.count", 1, "Read the record count", RecordInput, RecordOutput,
                          "read", authorize, bindings)
    policy.setdefault("granted_implementations", {binding.implementation_id for binding in bindings})
    return CapabilityReadTool(CapabilityRegistry([spec]), "finance.count", 1, identity=IDENTITY, **policy)


def context(tenant="tenant", **options):
    return RequestContext.begin(tenant_id=tenant, correlation_id="test", **options)


def invoke(tool, arguments=None, *, ctx=None):
    access = ReadAccess(ctx or context(), tools={"count": tool})
    return access.call("count", {"record_id": "record"} if arguments is None else arguments)


class RestFixture(RestToolService):
    async def _send_request(self, endpoint, body, token=None, timeout=None, config=None, **kwargs):
        assert endpoint == "https://rest.invalid/count"
        assert kwargs["tenant_id"] == "tenant"
        assert body == {"record_id": "record"}
        return {"physical_success": True, "body": {"count": 7}, "endpoint": endpoint}


class MCPFixture(MCPToolService):
    async def _send_request(self, endpoint, body, token=None, timeout=None, config=None, **kwargs):
        assert endpoint == "https://mcp.invalid"
        assert kwargs["tenant_id"] == "tenant"
        assert body["params"] == {"name": "count", "arguments": {"record_id": "record"}}
        return {"physical_success": True, "body": {"count": 7}, "endpoint": endpoint}


@pytest.mark.parametrize("transport", ["local", "mcp", "rest"])
def test_equivalent_bindings_reuse_existing_transports_and_access(transport):
    calls = []
    rest, mcp = RestFixture(), MCPFixture()

    async def local(args, ctx):
        calls.append("local")
        assert args.record_id == "record" and ctx.tenant_id == "tenant"
        return {"count": 7}

    async def via_rest(args, ctx):
        calls.append("rest")
        result = await rest.execute(args.model_dump(), {"retries": 0}, ctx=ctx,
                                    base_url="https://rest.invalid/count")
        assert result["physical_success"] is True
        return result["body"]

    async def via_mcp(args, ctx):
        calls.append("mcp")
        result = await mcp.execute(args.model_dump(), {"retries": 0}, ctx=ctx,
                                   mcp_server_url="https://mcp.invalid", mcp_tool_name="count")
        assert result["physical_success"] is True
        return result["body"]

    implementations = [
        candidate(name, handler, transport=name, priority=0 if name == transport else n)
        for n, (name, handler) in enumerate((("local", local), ("mcp", via_mcp), ("rest", via_rest)), 1)
    ]
    tool = logical_tool(*implementations)
    trajectory = []
    access = ReadAccess(context(), tools={"count": tool}, trajectory=trajectory)
    scoped = access.scoped(allowed={"count"}, authorize=lambda *_: True)
    payload = {"record_id": "record"}
    sync = scoped.call("count", payload)
    assert sync == asyncio.run(scoped.acall("count", payload))
    assert sync["body"] == {"count": 7}
    assert sync["implementation_id"] == f"finance.{transport}"
    assert sync["outcome"] is PhysicalOutcome.NOT_COMMITTED
    assert calls == [transport, transport]
    assert all("args" not in entry and "payload_sha256" not in entry for entry in trajectory)
    assert "endpoint" not in sync
    with pytest.raises(ToolDenied):
        ModifyAccess(context(), tools={"count": tool}).call("count", payload, idempotency_key="effect")
    restricted = access.scoped(allowed={"count"}, authorize=lambda *_: False)
    with pytest.raises(ToolDenied):
        restricted.call("count", payload)


def test_feature_region_health_grants_and_pin_filter_before_dispatch():
    async def selected(args, ctx):
        return {"count": 7}

    async def unexpected(args, ctx):
        pytest.fail("ineligible binding was invoked")

    bindings = [
        candidate("feature", unexpected, priority=1, required_features={"mcp"}),
        candidate("region", unexpected, priority=2, regions={"eu"}),
        candidate("ungranted", unexpected, priority=3),
        candidate("unhealthy", unexpected, priority=4),
        candidate("local", selected, priority=5),
    ]
    grants = {b.implementation_id for b in bindings} - {"finance.ungranted"}
    policy = dict(granted_implementations=grants, region="us",
                  healthy=lambda b: b.implementation_id != "finance.unhealthy")
    assert invoke(logical_tool(*bindings, **policy))["implementation_id"] == "finance.local"
    assert invoke(logical_tool(*bindings, **policy, pinned_implementation="finance.feature"))["status"] == "UNAVAILABLE"


@pytest.mark.parametrize("case, expected", [
    ("scope", "DENIED"), ("capability", "DENIED"), ("binding", "DENIED"),
    ("identity_forgery", "INVALID"), ("unknown_field", "INVALID"), ("expired", "DEADLINE"),
])
def test_terminal_refusals_never_dispatch(case, expected):
    async def unexpected(args, ctx):
        pytest.fail("refused request was dispatched")

    first = candidate("first", unexpected, authorize=(lambda *_: False) if case == "binding" else allow)
    tool = logical_tool(first, candidate("second", unexpected, priority=20),
                        authorize=(lambda *_: False) if case == "capability" else allow, max_attempts=2)
    payload = {"record_id": "record"}
    if case in {"identity_forgery", "unknown_field"}:
        payload["tenant_id" if case == "identity_forgery" else "extra"] = "foreign"
    ctx = context("other" if case == "scope" else "tenant",
                  deadline=Deadline.after(0) if case == "expired" else None)
    result = invoke(tool, payload, ctx=ctx)
    assert result["status"] == expected
    assert result["attempts"] == 0
    assert not result["physical_success"]


@pytest.mark.parametrize("failure, expected", [
    (CapabilityReadUnavailable("transient"), "COMPLETED"),
    (PermissionError("secret"), "DENIED"),
    (RuntimeError("secret"), "FAILED"),
    (None, "INVALID_OUTPUT"),
])
def test_fallback_is_limited_to_explicit_transient_read_failures(failure, expected):
    calls = []

    async def first(args, ctx):
        calls.append("first")
        if failure:
            raise failure
        return {"count": "invalid"}

    async def second(args, ctx):
        calls.append("second")
        return {"count": 12}

    tool = logical_tool(candidate("first", first), candidate("second", second, priority=20), max_attempts=2)
    result = invoke(tool)
    assert result["status"] == expected
    assert calls == (["first", "second"] if expected == "COMPLETED" else ["first"])
    assert "secret" not in str(result)


def test_attempt_limit_and_shared_budget_prevent_alternate_dispatch():
    async def first(args, ctx):
        raise CapabilityReadUnavailable

    async def unexpected(args, ctx):
        pytest.fail("alternate dispatch exceeded a bound")

    first_binding = candidate("first", first, cost_micros=0)
    second_binding = candidate("second", unexpected, priority=20, cost_micros=0)
    assert invoke(logical_tool(first_binding, second_binding))["status"] == "UNAVAILABLE"
    budget = TurnBudget({"adaptive_tool_calls": 1})
    tool = logical_tool(first_binding, second_binding, max_attempts=2, budget=budget)
    result = invoke(tool)
    assert result["status"] == "EXHAUSTED" and result["attempts"] == 1
    assert budget.used["tool_calls"] == 1
    with pytest.raises(ValueError, match="cost bound"):
        logical_tool(replace(first_binding, cost_micros=None), budget=budget)


def test_cancellation_propagates_and_material_binding_cannot_be_exposed():
    async def cancelled(args, ctx):
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(ReadAccess(context(), tools={"count": logical_tool(candidate("first", cancelled))})
                    .acall("count", {"record_id": "record"}))
    material = replace(candidate("material", cancelled), risk="material", kind="workflow")
    spec = CapabilitySpec("finance.count", 1, "Commit", RecordInput, RecordOutput,
                          "material", allow, (material,))
    with pytest.raises(ValueError, match="governed workflow"):
        CapabilityReadTool(CapabilityRegistry([spec]), "finance.count", 1, identity=IDENTITY,
                           granted_implementations={material.implementation_id})
    with pytest.raises(ValueError, match="read or compute"):
        IntentRouter({"finance.count": CapabilityRoute(1)}, lambda _: None,
                     capabilities=CapabilityRegistry([spec]))


def test_versioned_route_reuses_capability_contract_and_authorization():
    calls = []

    async def count(args, ctx):
        calls.append((args.record_id, ctx.tenant_id))
        return {"count": 7}

    def dispatch(decision, **overrides):
        grants = dict(allowed={"finance.count"}, ctx=context(),
                      granted_implementations={"finance.local"})
        return router.dispatch(decision, IDENTITY, **(grants | overrides))

    spec = CapabilitySpec("finance.count", 1, "Read count", RecordInput, RecordOutput,
                          "read", allow, (candidate("local", count),))
    proposal = RouteDecision("finance.count", {"record_id": "record"}, "direct",
                             confidence=0.9, capability_version=1)
    registry = CapabilityRegistry([spec])
    router = IntentRouter({"finance.count": CapabilityRoute(1, 0.8)}, lambda _: None,
                          classifier=lambda _: proposal, capabilities=registry)
    for invalid in (replace(proposal, confidence=0.1), replace(proposal, capability_version=None),
                    replace(proposal, capability_version=True), replace(proposal, capability_version=2),
                    replace(proposal, mode="workflow")):
        assert router.route("", explicit=invalid).mode == "clarify"
        with pytest.raises(PermissionError):
            dispatch(invalid)

    with pytest.raises(ValueError, match="unregistered"):
        IntentRouter({"finance.count": CapabilityRoute(2)}, lambda _: None, capabilities=registry)
    with pytest.raises(PermissionError):
        dispatch(proposal, allowed=set())
    with pytest.raises(PermissionError):
        dispatch(proposal, ctx=context("other"))
    with pytest.raises(PermissionError):
        dispatch(proposal, granted_implementations=None)
    assert dispatch(proposal, granted_implementations=set())["status"] != "COMPLETED"
    assert dispatch(replace(proposal, arguments={"record_id": "other"}))["status"] != "COMPLETED"
    assert dispatch(replace(proposal, arguments={"record_id": 3}))["status"] != "COMPLETED"
    assert calls == []
    assert dispatch(router.route("count"))["body"] == {"count": 7}
    assert calls == [("record", "tenant")]


def test_async_versioned_route_on_bridge_shares_checks_and_budget():
    from e2a.resilience import run_sync

    async def count(args, ctx):
        return {"count": 7}

    spec = CapabilitySpec("finance.count", 1, "Read count", RecordInput, RecordOutput,
                          "read", allow, (candidate("local", count, cost_micros=0),))
    router = IntentRouter({"finance.count": CapabilityRoute(1, 0.8)}, lambda _: None,
                          capabilities=CapabilityRegistry([spec]))
    proposal = RouteDecision("finance.count", {"record_id": "record"}, "direct",
                             confidence=0.9, capability_version=1)
    budget = TurnBudget({"adaptive_tool_calls": 1})
    opts = dict(allowed={"finance.count"}, ctx=context(),
                granted_implementations={"finance.local"}, budget=budget)

    async def host():
        with pytest.raises(PermissionError):
            await router.adispatch(replace(proposal, confidence=0.1), IDENTITY, **opts)
        with pytest.raises(PermissionError):
            await router.adispatch(proposal, IDENTITY, **(opts | {"ctx": context("other")}))
        with pytest.raises(RuntimeError, match="await access.acall"):
            router.dispatch(proposal, IDENTITY, **opts)
        assert (await router.adispatch(proposal, IDENTITY, **opts))["body"] == {"count": 7}
        assert (await router.adispatch(proposal, IDENTITY, **opts))["status"] == "EXHAUSTED"

    run_sync(host())
    assert budget.used["tool_calls"] == 1
