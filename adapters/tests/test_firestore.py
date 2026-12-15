"""The Firestore adapters pass the port contract kit on the Firestore emulator.
Run the emulator and set FIRESTORE_EMULATOR_HOST (CI does both); otherwise these are skipped."""
import os
import uuid

import pytest

pytestmark = pytest.mark.skipif(not os.getenv('FIRESTORE_EMULATOR_HOST'),
                                reason='FIRESTORE_EMULATOR_HOST not set (Firestore emulator not running)')

from e2a.port_contract import check_checkpoint_store, check_idempotency_store, check_lease, check_transactional_store


@pytest.fixture
def client():
    from google.cloud import firestore
    return firestore.Client(project='demo-e2a-adapters')


@pytest.fixture
def collection():
    return f'e2a-test-{uuid.uuid4().hex[:8]}'


def test_idempotency(client, collection):
    from e2a_adapters.gcp import FirestoreIdempotencyStore
    assert len(check_idempotency_store(lambda c: FirestoreIdempotencyStore(client, collection, clock=c))) == 24


def test_transactional(client, collection):
    from e2a_adapters.gcp import FirestoreTransactionalStore
    assert len(check_transactional_store(lambda c: FirestoreTransactionalStore(client, collection, clock=c))) == 13


def test_lease(client, collection):
    from e2a_adapters.gcp import FirestoreLease
    assert len(check_lease(lambda c: FirestoreLease(client, collection, clock=c))) == 11


def test_checkpoint(client, collection):
    from e2a_adapters.gcp import FirestoreCheckpointStore
    assert len(check_checkpoint_store(lambda c: FirestoreCheckpointStore(client, collection, clock=c))) == 8


def test_layout_and_ttl_field(client, collection):
    from e2a_adapters.gcp import FirestoreIdempotencyStore
    store = FirestoreIdempotencyStore(client, collection)
    c = store.claim('orders/42', tenant_id='acme', ttl_seconds=3600)
    store.complete('orders/42', {'ok': True}, tenant_id='acme', owner=c.owner)
    [doc] = list(client.collection(collection).stream())
    assert doc.id == 'e2a-IDEM#acme#orders%2F42'
    data = doc.to_dict()
    assert data['state'] == 'SUCCEEDED' and data['ttl'].timestamp() > 0, 'ttl is a timestamp for the TTL policy'
    again = store.claim('orders/42', tenant_id='acme')
    assert again.result == {'ok': True}


@pytest.fixture
def conversations(client, collection):
    from e2a_adapters.gcp import FirestoreConversationStore
    now = [1800000000.]
    def make():
        return FirestoreConversationStore(client, collection, retention_seconds=60,
                                          redact=lambda s: s.replace('secret', '***'), clock=lambda: now[0])
    return make, now


def test_conversation_restart_and_acl(conversations, client, collection):
    from e2a import Identity
    from e2a.conversation import ConversationConflict, ConversationMessage, EvidenceRef, WorkflowRef
    make, _ = conversations
    owner, member = Identity('a/b', 'ana'), Identity('a/b', 'bo')
    store = make()
    with pytest.raises(PermissionError):
        store.create(owner, 'c', participants={'bo'})
    store.create(owner, 'c', participants={'ana', 'bo'})
    with pytest.raises(ConversationConflict):
        make().create(owner, 'c', participants={'ana'})
    msg = ConversationMessage('turn', 'secret', (EvidenceRef('line', 'v1'),), WorkflowRef('w', 'PENDING'))
    for outsider, cid in [(Identity('a/b', 'eve'), 'c'), (Identity('a', 'ana'), 'b/c'),
                          (Identity('other', 'ana'), 'c')]:
        with pytest.raises(PermissionError):
            store.load(outsider, cid)
        with pytest.raises(PermissionError):
            store.compare_and_append(outsider, cid, 0, msg)
    history = store.compare_and_append(member, 'c', 0, msg)
    assert history.messages[0].text == '***'
    assert history.messages[0].workflow == msg.workflow and history.messages[0].evidence == msg.evidence
    assert make().load(owner, 'c') == history
    docs = list(client.collection(collection).stream())
    assert len(docs) == 2 and all('secret' not in str(d.to_dict()) and d.get('ttl') for d in docs)
    with pytest.raises(PermissionError):
        store.delete(member, 'c', 1)
    with pytest.raises(ConversationConflict):
        store.delete(owner, 'c', 0)
    store.delete(owner, 'c', 1)
    assert not list(client.collection(collection).stream())


def test_conversation_race(conversations):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from e2a import Identity
    from e2a.conversation import ConversationConflict, ConversationMessage
    make, _ = conversations
    who = Identity('acme', 'ana')
    make().create(who, 'c', participants={'ana'})
    ready = Barrier(2)

    def append(i):
        store = make()
        store.redact = lambda s: (ready.wait(10), s)[1]
        try:
            return store.compare_and_append(who, 'c', 0, ConversationMessage(str(i), 'text'))
        except ConversationConflict:
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(append, range(2)))
    assert results.count(None) == 1
    assert make().load(who, 'c') in results


def test_conversation_ambiguous_commit(conversations, monkeypatch):
    from e2a import Identity
    from e2a.conversation import ConversationConflict, ConversationMessage
    make, _ = conversations
    who, msg = Identity('tenant', 'ana'), ConversationMessage('stable-id', 'hello')
    store = make()
    store.create(who, 'c', participants={'ana'})
    commit = store._commit

    def lost_response(batch):
        commit(batch)
        raise TimeoutError

    monkeypatch.setattr(store, '_commit', lost_response)
    with pytest.raises(TimeoutError):
        store.compare_and_append(who, 'c', 0, msg)
    for version in (0, 1):
        with pytest.raises(ConversationConflict):
            make().compare_and_append(who, 'c', version, msg)
    assert make().load(who, 'c').messages == (msg,)


def test_conversation_expiry_and_bounds(conversations):
    from e2a import Identity
    from e2a.conversation import ConversationMessage
    make, clock = conversations
    who, msg = Identity('tenant', 'ana'), ConversationMessage('a', 'x')
    store = make()
    store.create(who, 'c', participants={'ana'})
    with pytest.raises(ValueError):
        store.compare_and_append(who, 'c', 0, ConversationMessage('big', '€' * 6000))
    store.compare_and_append(who, 'c', 0, msg)
    clock[0] += 60
    with pytest.raises(PermissionError):
        make().load(who, 'c')
    with pytest.raises(PermissionError):
        make().compare_and_append(who, 'c', 1, msg)
    make().create(who, 'c', participants={'ana'})
    assert store.load(who, 'c').messages == ()


def test_conversation_recreated_during_append(conversations):
    from e2a import Identity
    from e2a.conversation import ConversationConflict, ConversationMessage
    make, _ = conversations
    who = Identity('tenant', 'ana')
    store = make()
    store.create(who, 'c', participants={'ana'})

    def replace(text):
        make().delete(who, 'c', 0)
        make().create(who, 'c', participants={'ana'})
        return text

    store.redact = replace
    with pytest.raises(ConversationConflict):
        store.compare_and_append(who, 'c', 0, ConversationMessage('old', 'private'))
    assert make().load(who, 'c').messages == ()


def test_conversation_chunk_order_and_missing_chunk(conversations, client, collection):
    from e2a import Identity
    from e2a.conversation import ConversationConflict, ConversationMessage
    make, _ = conversations
    who = Identity('tenant', 'ana')
    store = make()
    store.create(who, 'c', participants={'ana'})
    for i in range(12):
        store.compare_and_append(who, 'c', i, ConversationMessage(str(i), 'text'))
    assert [m.message_id for m in make().load(who, 'c').messages] == list(map(str, range(12)))
    next(s for s in client.collection(collection).stream() if 'payload' in s.to_dict()).reference.delete()
    with pytest.raises(ConversationConflict):
        make().load(who, 'c')
    with pytest.raises(ConversationConflict):
        make().compare_and_append(who, 'c', 12, ConversationMessage('next', 'text'))
