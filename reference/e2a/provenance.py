"""Verify a trusted, persisted approval against current authoritative facts."""
from dataclasses import asdict, dataclass
from enum import Enum
from hashlib import sha256
from hmac import compare_digest
import json
import math
import time
from typing import Callable, Mapping

from .identity import Identity
from .routing import _principal


class SourceKind(str, Enum):
    INPUT = 'user_input'
    READ = 'authorized_read'
    HISTORY = 'conversation_entity'
    DERIVED = 'deterministic_derivation'


@dataclass(frozen=True)
class ArgumentSource:
    kind: SourceKind
    source_id: str
    tenant_id: str
    observed_at: float
    version: str
    value: str | int | bool


def operation_digest(identity: Identity, operation: str, revision: str,
                     arguments: Mapping[str, ArgumentSource]) -> str:
    tenant, actor = _principal(identity)
    fields = {}
    for name, fact in arguments.items():
        if fact.tenant_id != tenant:
            raise PermissionError('foreign source')
        if (not isinstance(fact.kind, SourceKind) or type(fact.value) not in (str, int, bool)
                or type(fact.observed_at) not in (float, int) or not math.isfinite(fact.observed_at)
                or not all(type(v) is str and v.strip() for v in (name, fact.source_id, fact.version))):
            raise ValueError('invalid provenance')
        fields[name] = asdict(fact)
    if not fields or not all(type(v) is str and v.strip() for v in (operation, revision)):
        raise ValueError('operation, revision and sourced arguments required')
    data = json.dumps([tenant, actor, operation, revision, fields], sort_keys=True,
                      separators=(',', ':'), allow_nan=False)
    return sha256(data.encode()).hexdigest()


def verify_approval(approved_digest: str, identity: Identity, operation: str, revision: str,
                    arguments: Mapping[str, ArgumentSource], *, max_age: float,
                    current: Callable[[Identity, str, str, str, ArgumentSource], bool]):
    """Return only checked values. The workflow must condition the write on revision."""
    facts = dict(arguments)
    digest = operation_digest(identity, operation, revision, facts)
    if not compare_digest(approved_digest, digest) or not math.isfinite(max_age) or max_age <= 0:
        raise PermissionError('approval mismatch')
    for key, fact in facts.items():
        if current(identity, operation, revision, key, fact) is not True:
            raise PermissionError('stale or unauthorized evidence')
    now = time.time()
    if any(not 0 <= now - fact.observed_at <= max_age for fact in facts.values()):
        raise PermissionError('expired or future observation')
    return {k: v.value for k, v in facts.items()}
