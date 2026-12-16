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
