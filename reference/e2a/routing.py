"""Rules suggest a capability. Only trusted application bindings may dispatch it."""
from dataclasses import dataclass, field, replace
from math import isfinite
from types import MappingProxyType
from typing import Callable, Literal, Mapping

from .identity import Identity

Mode = Literal['direct', 'adaptive', 'workflow', 'clarify']


@dataclass(frozen=True)
class RouteDecision:
    capability_id: str = ''
    arguments: Mapping[str, object] = field(default_factory=dict)
    mode: Mode = 'clarify'
    reason: str = ''
    confidence: float | None = None
    clarification: str | None = None


@dataclass(frozen=True)
class RouteBinding:
    mode: Mode
    risk: Literal['read', 'material']
    schema: Mapping[str, type]
    authorize: Callable[[Identity, Mapping], bool]
    handler: Callable[[Identity, Mapping], object]
    min_confidence: float | None = None


def _valid_score(score):
    return type(score) in (int, float) and 0 <= score <= 1


def _principal(identity):
    if not isinstance(identity, Identity) or not all(
            type(v) is str and v.strip() for v in (identity.tenant_id, identity.subject)):
        raise PermissionError('verified tenant and actor required')
    return identity.tenant_id, identity.subject


class IntentRouter:
    """Trusted callers inject rules and optionally a classifier. None means no match."""
    def __init__(self, registry: Mapping[str, RouteBinding], rules, classifier=None):
        self.rules, self.classifier = rules, classifier
        self._registry = {}
        for key, binding in registry.items():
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
        if decision.capability_id not in self._registry:
            return RouteDecision(reason='unresolved', clarification='Which operation and record?')
        minimum = self._registry[decision.capability_id].min_confidence
        if minimum is not None:
            if not classified and decision.confidence is None:
                return replace(decision, confidence=1.0)
            if not _valid_score(decision.confidence) or decision.confidence < minimum:
                return RouteDecision(reason='insufficient_confidence', clarification='Which operation and record?')
        return decision

    def dispatch(self, decision: RouteDecision, identity: Identity, *, allowed: set[str]):
        _principal(identity)
        if not isinstance(allowed, (set, frozenset)) or not isinstance(decision, RouteDecision):
            raise PermissionError('explicit capability grants and a decision required')
        key = decision.capability_id
        binding = self._registry.get(key)
        score = decision.confidence
        if (binding is None or key not in allowed or decision.mode != binding.mode
                or decision.clarification is not None
                or (score is not None and not _valid_score(score))
                or (binding.min_confidence is not None
                    and (score is None or score < binding.min_confidence))):
            raise PermissionError('unresolved or disallowed operation')
        if not isinstance(decision.arguments, Mapping):
            raise ValueError('expected named arguments')
        args = MappingProxyType(dict(decision.arguments))
        if args.keys() != binding.schema.keys() or any(
                type(v) is not binding.schema[k] or (type(v) is float and not isfinite(v))
                for k, v in args.items()):
            raise ValueError('invalid operation arguments')
        if binding.authorize(identity, args) is not True:
            raise PermissionError('operation denied')
        return binding.handler(identity, args)
