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

## Migration and verification

C1 validates declarations and typed data. C2 provides governed selection,
authorization and execution. Continue to use the existing `ReadAccess` and
workflow paths for execution during the migration. Registry construction and
validation call neither the handler nor the policy. The registry provides
metadata to trusted code; access to metadata alone grants no right to execute.

Run `python -m pytest -q tests/test_capability_resolution.py`. The tests cover
strict inputs and outputs, forged control fields, oversized requests, mutable
source collections, explicit versions, ordering, and material classification.
Existing routing, transport and workflow contracts retain their prior behavior.
To roll back a declaration-only adoption, remove the new startup registration
and keep using the established handlers through their existing guarded paths.
