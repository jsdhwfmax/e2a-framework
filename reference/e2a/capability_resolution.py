"""Versioned business capability declarations for trusted applications."""
import asyncio
import json
import logging
import re
from collections.abc import Callable, Iterable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from pydantic import BaseModel, ValidationError

from .adaptive import BudgetExceeded, TurnBudget
from .core import AdmissionTimeout, BulkheadFullError, CircuitOpenError, Deadline, DeadlineExceeded, PhysicalOutcome
from .identity import Identity
from .agent_invocation import LocalAgentDelegate, _LocalInvocation, active_delegation

_LOG = logging.getLogger(__name__)

Risk = Literal["read", "compute", "proposal", "material"]
ExecutionKind = Literal["service", "agent", "adaptive", "rag", "workflow", "managed_agent"]
Transport = Literal["local", "rest", "mcp"]
Authorization = Callable[[Identity, BaseModel], bool]

_ID = re.compile(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+")
_RISKS = {"read", "compute", "proposal", "material"}
_RESERVED = {
    "identity", "tenant", "tenantid", "actor", "actorid", "subject", "userid", "role", "roles",
    "credential", "credentials", "authorization", "headers", "budget", "deadline", "correlationid",
    "operationid", "idempotencykey", "transport", "endpoint", "url", "priority", "implementationid",
}
_MAX_PAYLOAD_BYTES = 64 * 1024
_MAX_DEPTH = 16
_MAX_ITEMS = 4096


def _check_key(identifier: str, version: int) -> None:
    if type(identifier) is not str or len(identifier) > 128 or not _ID.fullmatch(identifier):
        raise ValueError("expected a namespaced capability or implementation ID")
    if type(version) is not int or version < 1:
        raise ValueError("expected a positive integer version")


def _reserved(name: str) -> bool:
    return re.sub(r"[^a-z0-9]", "", name.lower()) in _RESERVED


def _payload_json(payload: Mapping, *, request: bool) -> bytes:
    if not isinstance(payload, Mapping):
        raise ValueError("expected named capability fields")
    remaining = _MAX_ITEMS
    text_remaining = _MAX_PAYLOAD_BYTES

    def charge_text(value):
        nonlocal text_remaining
        text_remaining -= len(value)
        if text_remaining < 0:
            raise ValueError("capability payload exceeds size limit")

    def copy(value, depth):
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or depth > _MAX_DEPTH:
            raise ValueError("capability payload exceeds structural limits")
        if isinstance(value, Mapping):
            result = {}
            for key, child in value.items():
                if type(key) is not str or not key or len(key) > 128 or (request and _reserved(key)):
                    raise ValueError("invalid capability field name")
                charge_text(key)
                result[key] = copy(child, depth + 1)
            return result
        if isinstance(value, (list, tuple)):
            return [copy(child, depth + 1) for child in value]
        if type(value) is str:
            charge_text(value)
        if type(value) in (str, int, float, bool) or value is None:
            return value
        raise ValueError("expected JSON-compatible capability fields")

    try:
        encoded = json.dumps(copy(payload, 0), allow_nan=False, separators=(",", ":")).encode()
    except (ValueError, OverflowError):
        raise ValueError("invalid or oversized capability payload") from None
    if len(encoded) > _MAX_PAYLOAD_BYTES:
        raise ValueError("capability payload exceeds size limit")
    return encoded


def _check_schema(model: type[BaseModel], *, request: bool) -> None:
    if not isinstance(model, type) or not issubclass(model, BaseModel):
        raise ValueError("expected a Pydantic object contract")
    schema = model.model_json_schema()
    if schema.get("type") != "object":
        raise ValueError("expected a Pydantic object contract")

    def visit(node):
        if not isinstance(node, dict):
            return
        if node.get("type") == "object":
            if node.get("additionalProperties") is not False:
                raise ValueError("capability contracts require closed objects")
            if request and any(_reserved(name) for name in node.get("properties", {})):
                raise ValueError("capability input declares a reserved field")
        for name in ("properties", "$defs", "patternProperties"):
            for child in node.get(name, {}).values():
                visit(child)
        for name in ("items", "additionalProperties"):
            visit(node.get(name))
        for name in ("allOf", "anyOf", "oneOf", "prefixItems"):
            for child in node.get(name, ()):
                visit(child)

    visit(schema)
    if request:
        visit(model.model_json_schema(by_alias=False))


@dataclass(frozen=True, slots=True)
class ImplementationBinding:
    implementation_id: str
    version: int
    contract_versions: tuple[int, ...]
    kind: ExecutionKind
    transport: Transport
    risk: Risk
    priority: int
    handler: Callable = field(repr=False)
    authorize: Authorization = field(repr=False)
    required_features: frozenset[str] = frozenset()
    regions: frozenset[str] = frozenset()
    cost_micros: int | None = None

    def __post_init__(self):
        _check_key(self.implementation_id, self.version)
        versions = tuple(self.contract_versions)
        if not versions or any(type(v) is not int or v < 1 for v in versions):
            raise ValueError("expected supported contract versions")
        if len(set(versions)) != len(versions):
            raise ValueError("duplicate supported contract version")
        if self.kind not in ("service", "agent", "adaptive", "rag", "workflow", "managed_agent"):
            raise ValueError("unknown execution kind")
        if self.transport not in ("local", "rest", "mcp"):
            raise ValueError("unknown transport")
        if self.risk not in _RISKS or (self.risk == "material" and self.kind != "workflow"):
            raise ValueError("invalid implementation risk")
        if type(self.priority) is not int or self.priority < 0:
            raise ValueError("expected a nonnegative integer priority")
        if self.cost_micros is not None and (type(self.cost_micros) is not int or self.cost_micros < 0):
            raise ValueError("expected a nonnegative cost bound")
        if isinstance(self.handler, LocalAgentDelegate) and (
            self.kind != "agent" or self.transport != "local" or self.risk == "material"
        ):
            raise ValueError("local delegates require a read-only in-process agent binding")
        if not callable(self.handler) or not callable(self.authorize):
            raise ValueError("a trusted handler and authorization callable are required")
        object.__setattr__(self, "contract_versions", versions)
        for name in ("required_features", "regions"):
            values = getattr(self, name)
            if isinstance(values, str):
                raise ValueError(f"{name} requires a collection of names")
            values = frozenset(values)
            if any(type(value) is not str or not value.strip() for value in values):
                raise ValueError(f"{name} requires a collection of names")
            object.__setattr__(self, name, values)


@dataclass(frozen=True, slots=True)
class CapabilitySpec:
    capability_id: str
    version: int
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    risk: Risk
    authorize: Authorization = field(repr=False)
    implementations: tuple[ImplementationBinding, ...]

    def __post_init__(self):
        _check_key(self.capability_id, self.version)
        if type(self.description) is not str or not self.description.strip() or len(self.description) > 1024:
            raise ValueError("a bounded capability description is required")
        if self.risk not in _RISKS or not callable(self.authorize):
            raise ValueError("capability risk and authorization are required")
        _check_schema(self.input_schema, request=True)
        _check_schema(self.output_schema, request=False)
        bindings = tuple(self.implementations)
        if not bindings or any(not isinstance(binding, ImplementationBinding) for binding in bindings):
            raise ValueError("explicit implementation bindings are required")
        if len({binding.implementation_id for binding in bindings}) != len(bindings):
            raise ValueError("duplicate implementation ID")
        if len({binding.priority for binding in bindings}) != len(bindings):
            raise ValueError("ambiguous implementation priority")
        if any(binding.risk != self.risk or self.version not in binding.contract_versions for binding in bindings):
            raise ValueError("implementation risk and version must match the capability")
        object.__setattr__(self, "implementations", tuple(sorted(bindings, key=lambda binding: binding.priority)))

    def validate_output(self, output: Mapping) -> BaseModel:
        return _validate(self.output_schema, _payload_json(output, request=False))


def _validate(schema: type[BaseModel], payload: bytes) -> BaseModel:
    try:
        return schema.model_validate_json(payload, strict=True)
    except ValidationError:
        raise ValueError("capability payload does not match its contract") from None


@dataclass(frozen=True, slots=True, init=False)
class CapabilityRequest:
    capability_id: str
    version: int
    _payload: bytes = field(repr=False)

    def __init__(self, capability_id: str, version: int, arguments: Mapping):
        _check_key(capability_id, version)
        object.__setattr__(self, "capability_id", capability_id)
        object.__setattr__(self, "version", version)
        object.__setattr__(self, "_payload", _payload_json(arguments, request=True))

    @property
    def arguments(self) -> dict:
        """Return a detached copy of the recorded business arguments."""
        return json.loads(self._payload)


@dataclass(frozen=True, slots=True, init=False)
class CapabilityRegistry:
    """An immutable snapshot of application-owned declarations."""

    _specs: Mapping[tuple[str, int], CapabilitySpec] = field(repr=False)

    def __init__(self, specs: Iterable[CapabilitySpec]):
        indexed = {}
        for spec in specs:
            if not isinstance(spec, CapabilitySpec):
                raise ValueError("expected a capability declaration")
            key = (spec.capability_id, spec.version)
            if key in indexed:
                raise ValueError("duplicate capability version")
            indexed[key] = spec
        object.__setattr__(self, "_specs", MappingProxyType(indexed))

    def get(self, capability_id: str, version: int) -> CapabilitySpec:
        _check_key(capability_id, version)
        try:
            return self._specs[(capability_id, version)]
        except KeyError:
            raise KeyError("unregistered capability version") from None

    def validate_request(self, request: CapabilityRequest) -> tuple[CapabilitySpec, BaseModel]:
        if not isinstance(request, CapabilityRequest):
            raise TypeError("expected a capability request")
        spec = self.get(request.capability_id, request.version)
        return spec, _validate(spec.input_schema, request._payload)


class CapabilityReadUnavailable(Exception):
    """A trusted adapter reports a replay-safe transient failure."""


class CapabilityReadTool:
    """One logical capability exposed through the existing ReadAccess boundary."""

    material = False
    record_payload = False

    def __init__(self, registry: CapabilityRegistry, capability_id: str, version: int, *,
                 identity: Identity, granted_implementations: set[str] | frozenset[str],
                 features: Iterable[str] = (), region: str | None = None,
                 pinned_implementation: str | None = None, healthy: Callable | None = None,
                 max_attempts: int = 1, budget: TurnBudget | None = None, depth: int = 1):
        if not isinstance(identity, Identity) or not all(
            type(value) is str and value.strip() for value in (identity.tenant_id, identity.subject)
        ):
            raise ValueError("verified tenant and actor required")
        if not isinstance(granted_implementations, (set, frozenset)):
            raise ValueError("explicit implementation grants required")
        if type(max_attempts) is not int or not 1 <= max_attempts <= 8:
            raise ValueError("expected an attempt limit between 1 and 8")
        if type(depth) is not int or depth < 1:
            raise ValueError("expected a positive depth")
        if healthy is not None and not callable(healthy):
            raise ValueError("expected a trusted health predicate")
        if budget is not None and not isinstance(budget, TurnBudget):
            raise ValueError("expected an E2A turn budget")

        self._spec = registry.get(capability_id, version)
        if self._spec.risk == "material":
            raise ValueError("material capabilities must use governed workflow dispatch")
        self._identity = Identity(identity.tenant_id, identity.subject, list(identity.roles), identity.issuer)
        self._healthy, self._max_attempts = healthy, max_attempts
        self._budget, self._depth = budget, depth
        available_features = frozenset(features)
        self._candidates = tuple(
            binding for binding in self._spec.implementations
            if binding.implementation_id in granted_implementations
            and (pinned_implementation is None or binding.implementation_id == pinned_implementation)
            and binding.required_features <= available_features
            and (not binding.regions or region in binding.regions)
        )
        if budget is not None and any(binding.cost_micros is None for binding in self._candidates):
            raise ValueError("budgeted candidates require an explicit cost bound")

    def _result(self, status, ctx, attempts, *, binding=None, body=None):
        result = dict(status=status, physical_success=status == "COMPLETED",
                      outcome=PhysicalOutcome.NOT_COMMITTED, correlation_id=ctx.correlation_id,
                      capability_id=self._spec.capability_id, version=self._spec.version, attempts=attempts)
        if binding is not None:
            result.update(body=body, implementation_id=binding.implementation_id,
                          implementation_version=binding.version)
        return result

    def _allows(self, authorize, args):
        identity = self._identity
        # Each gate receives detached data so incidental mutation never changes dispatch arguments.
        return authorize(Identity(identity.tenant_id, identity.subject, list(identity.roles), identity.issuer),
                         args.model_copy(deep=True)) is True

    async def execute(self, payload, config=None, *, ctx, safe_to_retry=False):
        scope = active_delegation.get()
        if ctx.tenant_id != self._identity.tenant_id or (scope is not None and (
            self._identity != scope.identity or ctx.correlation_id != scope.context.correlation_id
            or (self._budget is not None and self._budget is not scope.budget)
        )):
            return self._result("DENIED", ctx, 0)
        # Even direct invocations have a finite deadline. ReadAccess can further bound the await.
        deadline = ctx.deadline or Deadline.after(float(ctx.setting("timeout", 5.0)))
        budget = scope.budget if scope is not None else self._budget
        depth = scope.depth if scope is not None else self._depth
        if budget is not None and budget.deadline.remaining() < deadline.remaining():
            deadline = budget.deadline
        if scope is not None:
            try:
                scope.check()
            except DeadlineExceeded:
                return self._result("DEADLINE", ctx, 0)
            if scope.context.deadline.remaining() < deadline.remaining():
                deadline = scope.context.deadline
            ctx = scope.context.child(deadline=deadline)
        if deadline.expired():
            return self._result("DEADLINE", ctx, 0)
        try:
            request = CapabilityRequest(self._spec.capability_id, self._spec.version, payload)
            args = _validate(self._spec.input_schema, request._payload)
        except ValueError:
            return self._result("INVALID", ctx, 0)

        attempts = 0
        scope_exclusions = 0
        try:
            if not self._allows(self._spec.authorize, args):
                return self._result("DENIED", ctx, attempts)
            for binding in self._candidates:
                if scope is not None and binding.kind in ("workflow", "managed_agent", "adaptive"):
                    scope_exclusions += 1
                    _LOG.info("capability_binding_skipped", extra={
                        "capability_id": self._spec.capability_id,
                        "capability_version": self._spec.version,
                        "implementation_id": binding.implementation_id,
                        "implementation_kind": binding.kind,
                        "status": "SKIPPED",
                        "reason": "delegation_scope",
                    })
                    continue
                if not self._allows(binding.authorize, args):
                    return self._result("DENIED", ctx, attempts)
                if self._healthy is not None and self._healthy(binding) is not True:
                    continue
                deadline.check("capability dispatch")
                if scope is not None:
                    scope.check()
                try:
                    if isinstance(binding.handler, LocalAgentDelegate):
                        key = (self._spec.capability_id, binding.implementation_id)
                        child_ctx = ctx.child(deadline=deadline, idempotency_key=None)
                        attempts += 1
                        invocation = _LocalInvocation(self._identity, budget, key, binding.cost_micros, depth)
                        output = await asyncio.wait_for(
                            binding.handler(args, child_ctx, invocation=invocation), deadline.remaining())
                    else:
                        if budget is not None and binding.cost_micros is None:
                            raise BudgetExceeded("missing capability cost bound")
                        reservation = (nullcontext() if budget is None else
                                       budget.reserve("tool", depth=depth, cost_micros=binding.cost_micros))
                        with reservation:
                            deadline.check("capability dispatch")
                            attempts += 1
                            child_ctx = ctx.child(deadline=deadline, idempotency_key=None)
                            output = await asyncio.wait_for(binding.handler(args, child_ctx), deadline.remaining())
                except (CapabilityReadUnavailable, CircuitOpenError, BulkheadFullError, AdmissionTimeout):
                    if self._spec.risk != "read" or not safe_to_retry or attempts >= self._max_attempts:
                        return self._result("UNAVAILABLE", ctx, attempts)
                    continue
                deadline.check("capability output validation")
                try:
                    validated = self._spec.validate_output(output)
                except ValueError:
                    return self._result("INVALID_OUTPUT", ctx, attempts)
                deadline.check("capability completion")
                return self._result("COMPLETED", ctx, attempts, binding=binding,
                                    body=validated.model_dump(mode="json"))
        except BudgetExceeded:
            return self._result("EXHAUSTED", ctx, attempts)
        except PermissionError:
            return self._result("DENIED", ctx, attempts)
        except (DeadlineExceeded, asyncio.TimeoutError):
            return self._result("DEADLINE", ctx, attempts)
        except Exception:
            return self._result("FAILED", ctx, attempts)
        if scope_exclusions and scope_exclusions == len(self._candidates):
            return {**self._result("DENIED", ctx, attempts), "reason": "delegation_scope"}
        return self._result("UNAVAILABLE", ctx, attempts)
