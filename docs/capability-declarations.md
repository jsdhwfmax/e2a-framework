# Business capability declarations

Applications can declare a versioned business operation and its eligible
implementation choices in `e2a.capability_resolution`. Use the technical
capability checks in `e2a.capabilities` and `Bindings.verify` for deployment
features. Keep intent selection in `IntentRouter`, or create a capability
request directly when the operation is known.

## Contract and trust boundary

Declare a namespaced ID such as `finance.lookup`, a positive integer version,
closed Pydantic input and output models, and a risk classification. A binding
has its own namespaced ID and revision, the supported contract versions,
execution kind, transport, priority and matching risk. Lower priority numbers
come first. Duplicate priorities and implementation IDs fail construction.
A deliberately configured alternative must satisfy the same business contract
and risk. Only a workflow binding can declare material risk.

Build the registry in trusted application startup code from vetted callable
handlers and authorization predicates. Switch configuration by creating a new
snapshot. Declarations carry optional required deployment features and allowed
regions for later eligibility checks. Changes to the sequence or sets used to
construct a snapshot have no effect on it. Treat schema classes and callable
configuration as startup-owned. Define a fresh version or rebuild the trusted
snapshot when changing their behavior.

The request carries exact capability ID, version and business arguments.
The caller supplies verified identity and execution context through the
governed path. Reserved keys for identity, transport and execution controls
are rejected, including nested fields. Payloads are limited to 64 KiB of
serialized JSON, 16 nesting levels and 4,096 values. Input and output
validation apply strict Pydantic checks. Validation errors expose a generic
reason and omit field values.

## Explicit construction

```python
from pydantic import BaseModel, ConfigDict, Field
from e2a import CapabilityRegistry, CapabilityRequest, CapabilitySpec, ImplementationBinding


class LookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: str = Field(min_length=1, max_length=40)


class LookupOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    count: int


def build_registry(local_lookup, may_view_record):
    binding = ImplementationBinding(
        implementation_id="finance.local_lookup", version=1, contract_versions=(1,),
        kind="service", transport="local", risk="read", priority=10,
        handler=local_lookup, authorize=may_view_record,
    )
    spec = CapabilitySpec(
        capability_id="finance.lookup", version=1, description="Read a record count",
        input_schema=LookupInput, output_schema=LookupOutput, risk="read",
        authorize=may_view_record, implementations=(binding,),
    )
    return CapabilityRegistry([spec])


def validate_lookup(registry, record_id):
    return registry.validate_request(CapabilityRequest(
        "finance.lookup", 1, {"record_id": record_id},
    ))
```

## Governed read dispatch

Instantiate `CapabilityReadTool` at the trusted request boundary with the
verified identity, a registry snapshot and an explicit set of implementation
grants. Install the instance in that request's `config['tools']`, or pass it
through the existing `ReadAccess` constructor as shown below. The same adapter
supports `call` and `acall`; inside an async hook use `await access.acall(...)`.

```python
from e2a import CapabilityReadTool, ReadAccess

lookup = CapabilityReadTool(
    registry, "finance.lookup", 1, identity=verified_identity,
    granted_implementations=allowed_bindings, features=verified_features,
    region=trusted_region,
)
access = ReadAccess(ctx, tools={"lookup": lookup}, allowed={"lookup"})
result = access.call("lookup", {"record_id": "A123"})
```

The underlying implementation callable is asynchronous and takes the typed
arguments and inherited request context. It returns a business-output mapping.
For REST and MCP, bind a preconfigured service per dependency and use a
trusted wrapper to translate arguments and project its result. Derive
credentials and endpoints from trusted configuration. Project a body only
after confirming the transport's success field. Denials must propagate as
permission errors. Map a replay-safe transient result explicitly to
`CapabilityReadUnavailable`. A business failure or lack of verified evidence
must never be translated into successful output.

Trusted grants, required features, region and an optional implementation pin
restrict the sorted candidates. Capability authorization runs once. Each
candidate must pass its own policy before health selection or invocation.
A refusal stops selection. The default dispatch limit is one attempt.
Applications may opt into up to eight attempts across equivalent read bindings.
Each eligible binding is invoked at most once. Leave same-binding transport
retry ownership with its adapter, and account for those retries when setting
the request budget. Invalid output and unknown exceptions terminate selection.
Cancellation propagates. The adapter never exposes raw transport errors.
Existing workflow execution continues to own every material operation.

The result uses the ordinary read envelope. `physical_success` reports a
validated read and `outcome` is `NOT_COMMITTED`. Success includes the projected
`body` and capability and implementation versions. Failures distinguish
`DENIED`, `INVALID`, `UNAVAILABLE`, `EXHAUSTED`, `DEADLINE`,
`INVALID_OUTPUT` and `FAILED`. Only trusted consumers should see binding IDs.
Apply a separate projection before including any result in an adaptive prompt.
The read trajectory keeps the status and elapsed time while omitting arguments.

A caller can supply an existing `TurnBudget` with the invocation depth. Each
actual dispatch reserves one tool call and the binding's explicit cost bound.
Set a binding cost to zero only for a known zero-cost read. The adapter uses the
earlier request and budget deadlines. Callers that supply the ledger must assign
tool-call accounting to this boundary for those invocations.

## Migration and verification

Run `python -m pytest -q tests/test_capability_resolution.py tests/test_governed_capability_resolution.py`.
The tests cover strict input and output, reserved fields, explicit versions,
local/REST/MCP parity, priority, eligibility, terminal denial, scoped access,
deadline, cancellation, shared budget and bounded read failover. The legacy
MCP-first tool selection remains available through its existing entry points.
To roll back, remove the logical read registration and keep using the established
handlers through their guarded paths.

## Local specialist delegation

A trusted application owns one bounded `LocalAgentExecutor(max_workers=...)`
for its specialists and calls `close()` during shutdown from its owner thread.
Bind a `LocalAgentDelegate` as a local agent implementation, supply the usual
capability and implementation policies, and use a request-owned
`CapabilityReadTool` with the existing `TurnBudget`. The worker pool refuses
admission immediately when saturated. A nested worker must have a free worker
slot. A delegation reservation increments the delegation count and charges
its incremental invocation cost without holding the leaf I/O concurrency
slot. Use the binding's `cost_micros` for overhead alone. Child tool and model
usage reserve separately against the same ledger. Use zero for a worker
invocation with no additional charge. Cancelled attempts retain their charges.

```python
from e2a import ImplementationBinding, LocalAgentDelegate, LocalAgentExecutor

executor = LocalAgentExecutor(max_workers=2)
specialist = LocalAgentDelegate(
    executor, factory=make_read_only_agent, project=project_verified_response,
    config={"tools": approved_logical_reads}, granted_tools=delegated_read_names,
)
binding = ImplementationBinding(
    implementation_id="finance.local_specialist", version=1, contract_versions=(1,),
    kind="agent", transport="local", risk="read", priority=0, handler=specialist,
    authorize=may_view_record, cost_micros=0,
)
```

The factory creates a fresh trusted `BaseAgent`. Its hooks receive fresh state
with validated business arguments under `state["arguments"]`. It may use
`io_read` for explicitly delegated logical tools. The child inherits tenant,
correlation, a shorter-or-equal deadline and a trace linking its execution
to the parent. It has no parent effect key, resource handles or mutable parent
state. The configured tool set is intersected with ancestor delegation grants,
the agent allowlist and applicable governance checks. A nested delegate must
receive the same bound tool for any inherited name. The typed capability
boundary returns only the projection of the child response. Treat that response
as untrusted evidence.

The worker retains its slot through cancellation until it actually exits.
Cancellation and budget checks block further governed child I/O, and all
model and tool calls keep the inherited deadline. Trusted specialist hooks
still need to finish promptly and must use framework I/O. Python threads do
not enforce a sandbox for untrusted specialist code. The active binding path
refuses cycles, and the shared ledger limits delegation depth and total
invocations. A later sequential call may use the same binding.

For an LLM-backed specialist, supply a `SpecialistModelBudget` and a trusted
bounded E2A model service. The standard model bridge reserves from the same
ledger before inference, requests an explicit output cap, suppresses framework
retries and alternative model routes, and rejects missing or excessive
provider token usage. The provider binding must honor these limits, including
disabling any independent retries that the framework cannot account for.
Opaque managed runtimes and remote delegation remain outside this scope.
Deterministic specialists use zero model calls. Material operations continue
through BaseWorkflow.

Run `python -m pytest -q tests/test_agent_invocation.py` to check nested local
work, single-permit inference, missing usage, depth and worker admission,
transitive scope, cycles and cancelled worker cleanup. Roll back by removing
local specialist bindings and retaining the previous governed direct reads.


Inside a delegation scope, workflow, adaptive and managed-agent bindings are
excluded. The core logs a `capability_binding_skipped` event at INFO with
status `SKIPPED` and reason `delegation_scope`. Operators may retain these
registration identifiers in trusted diagnostics. When only excluded
bindings remain, the result is `DENIED`. A permitted local alternative
can still run in its declared order. The result exposes no skipped binding
metadata.

## Versioned intent routing

For v1.16.0, register a direct route using the capability ID as its key and
an exact version from the same startup registry used by governed reads.
Define the argument schema, business authorization and implementations once
in the capability declaration.

```python
from e2a import CapabilityRoute, IntentRouter, RouteDecision

router = IntentRouter(
    {"finance.lookup": CapabilityRoute(version=1, min_confidence=0.8)},
    rules=lambda text: None,
    capabilities=registry,
)
decision = router.route("", explicit=RouteDecision(
    capability_id="finance.lookup", capability_version=1,
    arguments={"record_id": "example"}, mode="direct",
))
result = router.dispatch(
    decision, identity, allowed={"finance.lookup"}, ctx=request_context,
    granted_implementations={"finance.local_lookup"},
)
```

A router with a classifier requires an explicit positive confidence floor on
each binding. Classifier proposals need a valid score at or above that floor
and the configured version for versioned routes. A rule-only router can omit
the floor. An unscored trusted rule is treated as 1.0 on a thresholded route.

Both `dispatch` and `await adispatch` repeat the route checks and require a
same-tenant request context plus explicit capability and implementation
grants. For versioned read and compute routes, async dispatch uses the same
governed result envelope and can run on the bridge loop. Existing
`RouteBinding` handlers use synchronous `dispatch()`. Calling `adispatch()` with
a valid legacy binding raises `TypeError`.

Versioned routes use a deadline and one implementation attempt. Standalone
reads can use a host-owned turn ledger by passing `budget=turn_budget`.
Budgeted implementations must declare a cost bound. An active local
delegation scope inherits its parent ledger. Hosts can migrate one route
at a time and roll back by restoring its previous binding and caller.

### Migrate classifier routes to v1.17.0

Before v1.17.0, a binding with `min_confidence=None` could be selected by
a classifier without an enforced score. Starting in v1.17.0, constructing
a classifier-enabled router with a missing, zero or invalid floor raises
`ValueError: classifier routes require a positive confidence floor`.

```python
# Before
binding = CapabilityRoute(version=1)

# After. Choose the threshold using application evaluation.
binding = CapabilityRoute(version=1, min_confidence=0.8)
```

Set a floor in `(0, 1]` for each binding in a classifier-enabled router,
including legacy `RouteBinding` registrations. Ensure classifier responses
emit a score. Missing, invalid or below-floor scores clarify during routing
and fail at dispatch. Rule-only routers can omit the floor.

For direct routes that need asynchronous execution, use `CapabilityRoute` with
a versioned registry declaration and call `await router.adispatch(...)`.
Existing synchronous `RouteBinding` handlers remain supported.

When all granted implementations are excluded by local delegation scope,
the governed result has `status="DENIED"` and `reason="delegation_scope"`.
The reason is envelope metadata. Authorization refusals remain generic.
