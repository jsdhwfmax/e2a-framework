"""Rules suggest a capability. Only trusted application bindings may dispatch it."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from math import isfinite
from types import MappingProxyType
from typing import TYPE_CHECKING, Callable, Literal, Mapping

from .context import ReadAccess, RequestContext
from .identity import Identity, _principal

if TYPE_CHECKING:
    from .adaptive import TurnBudget
    from .capability_resolution import CapabilityRegistry

Mode = Literal['direct', 'adaptive', 'workflow', 'clarify']


@dataclass(frozen=True)
class RouteDecision:
    capability_id: str = ''
    arguments: Mapping[str, object] = field(default_factory=dict)
    mode: Mode = 'clarify'
    reason: str = ''
    confidence: float | None = None
    clarification: str | None = None
    capability_version: int | None = None


@dataclass(frozen=True)
class RouteBinding:
    mode: Mode
    risk: Literal['read', 'material']
    schema: Mapping[str, type]
    authorize: Callable[[Identity, Mapping], bool]
    handler: Callable[[Identity, Mapping], object]
    min_confidence: float | None = None


@dataclass(frozen=True)
class CapabilityRoute:
    """Map a direct intent to the exact business contract owned by the registry."""

    version: int
    min_confidence: float | None = None
    mode: Literal['direct'] = field(default='direct', init=False)


def _version_matches(binding, decision):
    version = decision.capability_version
    if isinstance(binding, CapabilityRoute):
        return decision.mode == binding.mode and type(version) is int and version == binding.version
    return version is None


def _valid_score(score):
    return type(score) in (int, float) and 0 <= score <= 1


class IntentRouter:
    """Trusted callers inject rules and optionally a classifier. None means no match."""
    def __init__(self, registry: Mapping[str, RouteBinding | CapabilityRoute], rules, classifier=None, *,
                 capabilities: CapabilityRegistry | None = None):
        if classifier is not None and not callable(classifier):
            raise ValueError("classifier must be callable")
        self.rules, self.classifier = rules, classifier
        self._registry = {}
        self._capabilities = capabilities
        for key, binding in registry.items():
            minimum = binding.min_confidence
            if classifier is not None and (not _valid_score(minimum) or minimum <= 0):
                raise ValueError("classifier routes require a positive confidence floor")
            if isinstance(binding, CapabilityRoute):
                from .capability_resolution import CapabilityRegistry

                if not isinstance(capabilities, CapabilityRegistry):
                    raise ValueError('versioned routes require a capability registry')
                try:
                    spec = capabilities.get(key, binding.version)
                except KeyError:
                    raise ValueError('unregistered route capability version') from None
                if spec.risk not in ('read', 'compute') or (
                    binding.min_confidence is not None and not _valid_score(binding.min_confidence)
                ):
                    raise ValueError('versioned direct routes require a read or compute capability and valid threshold')
                self._registry[key] = binding
                continue
            schema = dict(binding.schema)
            if (type(key) is not str or not key.strip()
                    or (binding.min_confidence is not None and not _valid_score(binding.min_confidence))
                    or not callable(binding.authorize) or not callable(binding.handler)
                    or any(type(name) is not str or not name.strip() for name in schema)
                    or binding.mode not in ('direct', 'adaptive', 'workflow')
                    or binding.risk not in ('read', 'material')
                    or (binding.risk == 'material' and binding.mode != 'workflow')
                    or any(t not in (str, int, float, bool) for t in schema.values())
                    or schema.keys() & {'tenant', 'tenant_id', 'actor', 'subject', 'user_id', 'roles', 'role'}):
                raise ValueError('invalid capability binding')
            self._registry[key] = replace(binding, schema=schema)

    def route(self, text: str, *, explicit: RouteDecision | None = None) -> RouteDecision:
        decision = explicit if explicit is not None else self.rules(text)
        classified = decision is None and self.classifier is not None
        if classified:
            decision = self.classifier(text)
        if not isinstance(decision, RouteDecision):
            return RouteDecision(reason='unresolved', clarification='Which operation and record?')
        if decision.mode == 'clarify' and decision.clarification:
            return decision
        if not isinstance(decision.capability_id, str):
            return RouteDecision(reason='unresolved', clarification='Which operation and record?')
        binding = self._registry.get(decision.capability_id)
        if binding is None or not _version_matches(binding, decision):
            return RouteDecision(reason='unresolved', clarification='Which operation and record?')
        minimum = binding.min_confidence
        if classified and (minimum is None or minimum <= 0):
            return RouteDecision(reason='insufficient_confidence', clarification='Which operation and record?')
        if minimum is not None:
            if not classified and decision.confidence is None:
                return replace(decision, confidence=1.0)
            if not _valid_score(decision.confidence) or decision.confidence < minimum:
                return RouteDecision(reason='insufficient_confidence', clarification='Which operation and record?')
        return decision

    def _checked_binding(self, decision, identity, allowed):
        _principal(identity)
        if not isinstance(allowed, (set, frozenset)) or not isinstance(decision, RouteDecision):
            raise PermissionError('explicit capability grants and a decision required')
        key = decision.capability_id
        if not isinstance(key, str):
            raise PermissionError('unresolved or disallowed operation')
        binding = self._registry.get(key)
        score = decision.confidence
        if (binding is None or key not in allowed or decision.mode != binding.mode
                or decision.clarification is not None or not _version_matches(binding, decision)
                or (score is not None and not _valid_score(score))
                or (binding.min_confidence is not None
                    and (score is None or score < binding.min_confidence))):
            raise PermissionError('unresolved or disallowed operation')
        if not isinstance(decision.arguments, Mapping):
            raise ValueError('expected named arguments')
        return binding

    def _read_access(self, key, binding, identity, ctx, granted_implementations, features, region, budget):
        from .capability_resolution import CapabilityReadTool

        if (not isinstance(ctx, RequestContext) or ctx.tenant_id != identity.tenant_id
                or not isinstance(granted_implementations, (set, frozenset))):
            raise PermissionError('same-tenant context and explicit implementation grants required')
        tool = CapabilityReadTool(self._capabilities, key, binding.version, identity=identity,
                                  granted_implementations=granted_implementations,
                                  features=features, region=region, budget=budget)
        return ReadAccess(ctx, tools={key: tool}, allowed={key})

    def dispatch(self, decision: RouteDecision, identity: Identity, *, allowed: set[str],
                 granted_implementations: set[str] | frozenset[str] | None = None,
                 ctx: RequestContext | None = None, features=(), region=None, budget: TurnBudget | None = None):
        binding = self._checked_binding(decision, identity, allowed)
        if isinstance(binding, CapabilityRoute):
            key = decision.capability_id
            access = self._read_access(key, binding, identity, ctx, granted_implementations,
                                       features, region, budget)
            return access.call(key, decision.arguments)
        if budget is not None:
            raise ValueError('route budgets require a versioned capability')
        args = MappingProxyType(dict(decision.arguments))
        if args.keys() != binding.schema.keys() or any(
                type(v) is not binding.schema[k] or (type(v) is float and not isfinite(v))
                for k, v in args.items()):
            raise ValueError('invalid operation arguments')
        if binding.authorize(identity, args) is not True:
            raise PermissionError('operation denied')
        return binding.handler(identity, args)


    async def adispatch(self, decision: RouteDecision, identity: Identity, *, allowed: set[str],
                        granted_implementations: set[str] | frozenset[str] | None = None,
                        ctx: RequestContext | None = None, features=(), region=None, budget: TurnBudget | None = None):
        """Dispatch versioned reads asynchronously through the same governance checks."""
        binding = self._checked_binding(decision, identity, allowed)
        if not isinstance(binding, CapabilityRoute):
            raise TypeError('async dispatch requires a versioned capability')
        key = decision.capability_id
        access = self._read_access(key, binding, identity, ctx, granted_implementations,
                                   features, region, budget)
        return await access.acall(key, decision.arguments)
