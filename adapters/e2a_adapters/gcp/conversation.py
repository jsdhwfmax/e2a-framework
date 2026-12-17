"""Versioned Firestore conversation history, separate from workflow checkpoints."""
import hashlib
import json
import time
from dataclasses import asdict
from datetime import datetime, timezone
from math import isfinite
from uuid import uuid4

from google.api_core import exceptions as gx

from e2a.conversation import (Conversation, ConversationConflict, ConversationMessage,
                              EvidenceRef, WorkflowRef, _id)
try:
    from e2a.identity import _principal
except ImportError:
    # Released cores through v1.16.1 expose the helper from routing.
    from e2a.routing import _principal

from .firestore import FirestoreBackend

MAX_MESSAGES = 128
MAX_PARTICIPANTS = 32
MAX_BYTES = 16_384


def _key(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(',', ':')).encode()).hexdigest()


def _encode(message, redact):
    if type(message) is not ConversationMessage or type(message.text) is not str:
        raise ValueError('invalid message')
    _id(message.message_id)
    if type(message.evidence) is not tuple or len(message.evidence) > 64:
        raise ValueError('invalid evidence')
    for ref in message.evidence:
        if type(ref) is not EvidenceRef:
            raise ValueError('invalid evidence')
        _id(ref.source_id)
        _id(ref.version)
    if message.workflow is not None:
        if type(message.workflow) is not WorkflowRef:
            raise ValueError('invalid workflow')
        _id(message.workflow.workflow_id)
        _id(message.workflow.status)
    text = redact(message.text)
    if type(text) is not str:
        raise ValueError('redaction failed')
    clean = ConversationMessage(message.message_id, text, message.evidence, message.workflow)
    payload = json.dumps(asdict(clean), ensure_ascii=False).encode()
    if len(payload) > MAX_BYTES:
        raise ValueError('message too large')
    return clean, payload


def _decode(payload):
    data = json.loads(payload)
    workflow = WorkflowRef(**data['workflow']) if data['workflow'] else None
    return ConversationMessage(data['message_id'], data['text'],
                               tuple(EvidenceRef(**e) for e in data['evidence']), workflow)


class FirestoreConversationStore:
    """One ACL header and one immutable document per message. All reads use exact keys."""

    def __init__(self, client, collection='e2a_conversations', *, retention_seconds, redact, clock=time.time):
        if not isfinite(retention_seconds) or retention_seconds <= 0 or not callable(redact):
            raise ValueError('finite retention and redaction required')
        self.backend = FirestoreBackend(client, collection)
        self.clock, self.retention, self.redact = clock, retention_seconds, redact

    def _scope(self, identity, conversation_id):
        tenant, actor = _principal(identity)
        return 'chat-' + _key(tenant, _id(conversation_id)), _key(tenant, actor)

    def _chunks(self, key, header):
        count = header['version']
        if type(count) is not int or not 0 <= count <= MAX_MESSAGES:
            raise ValueError('invalid conversation version')
        return [self.backend._ref(f"{key}-{header['generation']}-{i}") for i in range(count)]

    def _commit(self, batch):
        try:
            batch.commit()
        except (gx.AlreadyExists, gx.FailedPrecondition, gx.NotFound, gx.Aborted) as exc:
            raise ConversationConflict('conversation changed') from exc

    def create(self, identity, conversation_id, *, participants):
        key, owner = self._scope(identity, conversation_id)
        if not isinstance(participants, (set, frozenset)) or len(participants) > MAX_PARTICIPANTS:
            raise ValueError('explicit bounded participant set required')
        acl = sorted(_key(identity.tenant_id, _id(subject)) for subject in participants)
        if owner not in acl:
            raise PermissionError('owner must participate')
        previous = self.backend.get(key)
        now = self.clock()
        if previous and previous[0]['expires'] > now:
            raise ConversationConflict('already exists')
        expires = now + self.retention
        header = dict(owner=owner, acl=acl, version=0, expires=expires, generation=uuid4().hex)
        if previous:
            old, token = previous
            batch = self.backend.client.batch()
            for ref in self._chunks(key, old):
                batch.delete(ref)
            batch.update(self.backend._ref(key), self.backend._with_ttl(header, expires),
                         option=self.backend.client.write_option(last_update_time=token))
            self._commit(batch)
        elif not self.backend.create(key, header, expires):
            raise ConversationConflict('already exists')
        return Conversation()

    def _access(self, identity, cid, expected=None, *, owner_only=False):
        key, actor = self._scope(identity, cid)
        record = self.backend.get(key)
        if not record or actor not in record[0]['acl'] or self.clock() >= record[0]['expires']:
            raise PermissionError('conversation unavailable')
        header, token = record
        if owner_only and actor != header['owner']:
            raise PermissionError('owner required')
        if expected is not None and (type(expected) is not int or header['version'] != expected):
            raise ConversationConflict('version conflict')
        return key, header, self.backend.client.write_option(last_update_time=token)

    def _history(self, key, header):
        refs = self._chunks(key, header)
        if not refs:
            return Conversation()
        docs = {s.id: s.to_dict() for s in self.backend.client.get_all(refs) if s.exists}
        if len(docs) != len(refs):
            raise ConversationConflict('incomplete history')
        return Conversation(len(refs), tuple(_decode(docs[r.id]['payload']) for r in refs))

    def load(self, identity, conversation_id):
        key, header, _ = self._access(identity, conversation_id)
        return self._history(key, header)

    def compare_and_append(self, identity, conversation_id, expected_version, message):
        key, header, option = self._access(identity, conversation_id, expected_version)
        if type(expected_version) is not int or expected_version >= MAX_MESSAGES:
            raise ConversationConflict('invalid or exhausted version')
        history = self._history(key, header)
        clean, payload = _encode(message, self.redact)
        if any(m.message_id == clean.message_id for m in history.messages):
            raise ConversationConflict('duplicate message')
        if self.clock() >= header['expires']:
            raise PermissionError('conversation expired')
        batch = self.backend.client.batch()
        batch.update(self.backend._ref(key), {'version': expected_version + 1}, option=option)
        chunk = self.backend._ref(f"{key}-{header['generation']}-{expected_version}")
        batch.create(chunk, {'payload': payload, 'ttl': datetime.fromtimestamp(header['expires'], timezone.utc)})
        self._commit(batch)
        return Conversation(expected_version + 1, history.messages + (clean,))

    def delete(self, identity, conversation_id, expected_version):
        key, header, option = self._access(identity, conversation_id, expected_version, owner_only=True)
        if type(expected_version) is not int:
            raise ConversationConflict('invalid version')
        batch = self.backend.client.batch()
        batch.delete(self.backend._ref(key), option=option)
        for ref in self._chunks(key, header):
            batch.delete(ref)
        self._commit(batch)
