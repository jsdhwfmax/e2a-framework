from dataclasses import FrozenInstanceError, replace

import pytest
from pydantic import BaseModel, ConfigDict, Field

from e2a import CapabilityRegistry, CapabilityRequest, CapabilitySpec, ImplementationBinding


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: str = Field(min_length=1, max_length=40)


class LookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record: Record


class LookupOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total: int


def unused(*args):
    pytest.fail("declaration and validation must not dispatch or authorize")


def binding(name="finance.local", priority=10, **changes):
    fields = dict(implementation_id=name, version=1, contract_versions=(1,),
                  kind="service", transport="local", risk="read", priority=priority,
                  handler=unused, authorize=unused)
    return ImplementationBinding(**(fields | changes))


def capability(*implementations):
    return CapabilitySpec("finance.lookup", 1, "Read a record", LookupInput, LookupOutput,
                          "read", unused, implementations or (binding(),))


def request(arguments):
    return CapabilityRequest("finance.lookup", 1, arguments)


def test_registry_snapshots_versions_order_and_input():
    regions = {"eu"}
    entries = [binding("finance.remote", 20, transport="mcp"), binding(regions=regions)]
    spec = capability(*entries)
    source = [spec, replace(spec, version=2, implementations=(binding(contract_versions=(1, 2)),))]
    registry = CapabilityRegistry(source)
    source.clear()
    entries.clear()
    regions.add("us")
    assert registry.get("finance.lookup", 2).version == 2
    declared, typed = registry.validate_request(request({"record": {"record_id": "A"}}))
    assert typed.record.record_id == "A"
    assert [item.implementation_id for item in declared.implementations] == ["finance.local", "finance.remote"]
    assert declared.implementations[0].regions == {"eu"}
    assert spec.validate_output({"total": 5}).total == 5
    with pytest.raises(FrozenInstanceError):
        declared.version = 4
    with pytest.raises(KeyError, match="unregistered capability version"):
        registry.get("finance.lookup", 3)


def test_request_detaches_nested_data_and_hides_it_from_repr():
    arguments = {"record": {"record_id": "private-value"}}
    call = request(arguments)
    arguments["record"]["record_id"] = "changed"
    call.arguments["record"]["record_id"] = "changed-again"
    assert call.arguments["record"]["record_id"] == "private-value"
    assert "private-value" not in repr(call)


@pytest.mark.parametrize("arguments", [
    {"record": {"record_id": 42}},
    {"record": {"record_id": "A", "surprise": True}},
    {"record": {"record_id": "A" * 41}},
])
def test_request_schema_is_strict_and_closed(arguments):
    with pytest.raises(ValueError, match="does not match its contract"):
        CapabilityRegistry([capability()]).validate_request(request(arguments))


@pytest.mark.parametrize("arguments", [
    {"tenantId": "other"},
    {"record": {"record_id": "A", "implementation-id": "finance.remote"}},
    {"headers": {"authorization": "private"}},
    {"record": "x" * 65536},
    {"record": ["x"] * 4096},
    {"record": float("nan")},
])
def test_request_rejects_reserved_fields_and_unbounded_or_invalid_data(arguments):
    with pytest.raises(ValueError, match="invalid or oversized"):
        request(arguments)


@pytest.mark.parametrize("output", [{"total": "5"}, {"total": 5, "extra": "value"}])
def test_output_must_match_the_declared_contract(output):
    with pytest.raises(ValueError, match="does not match its contract"):
        capability().validate_output(output)


@pytest.mark.parametrize("bindings, error", [
    ((binding(), binding(priority=20)), "duplicate implementation ID"),
    ((binding(), binding("finance.remote")), "ambiguous implementation priority"),
    ((binding(contract_versions=(2,)),), "risk and version"),
    ((binding(kind="workflow", risk="material"),), "risk and version"),
])
def test_startup_rejects_incompatible_or_ambiguous_bindings(bindings, error):
    with pytest.raises(ValueError, match=error):
        capability(*bindings)


def test_rejects_excessive_nesting():
    value = "record"
    for _ in range(17):
        value = [value]
    with pytest.raises(ValueError, match="invalid or oversized"):
        request({"record": value})


def test_startup_requires_closed_nested_schemas_and_registered_workflow_for_material_risk():
    class OpenRecord(BaseModel):
        name: str

    class OpenInput(BaseModel):
        model_config = ConfigDict(extra="forbid")
        record: OpenRecord

    class ForgedInput(BaseModel):
        model_config = ConfigDict(extra="forbid")
        tenant_id: str = Field(alias="account")

    with pytest.raises(ValueError, match="closed objects"):
        replace(capability(), input_schema=OpenInput)
    with pytest.raises(ValueError, match="reserved field"):
        replace(capability(), input_schema=ForgedInput)
    with pytest.raises(ValueError, match="implementation risk"):
        binding(risk="material")
    with pytest.raises(ValueError, match="duplicate capability version"):
        CapabilityRegistry((capability(), capability()))
