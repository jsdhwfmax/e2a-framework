"""reconcile() never replays a dead letter it cannot claim: one without a key or a tenant (E2A-006)."""
import pytest

from e2a import BaseReconciliationService
from e2a.core import PhysicalOutcome
from e2a.messaging import IdempotentConsumer, InMemoryBroker
from e2a_inmemory_adapters import InMemoryIdempotencyStore

OUTCOMES = [PhysicalOutcome.COMMITTED, PhysicalOutcome.NOT_COMMITTED, PhysicalOutcome.UNKNOWN]


class Consumer(IdempotentConsumer):
    def __init__(self, *args, truth=PhysicalOutcome.NOT_COMMITTED, **kwargs):
        super().__init__(*args, **kwargs)
        self.truth, self.handled = truth, []

    def _handle(self, message, config, tenant_id, idempotency_key):
        self.handled.append((tenant_id, idempotency_key))
        return {'physical_success': True}

    def _confirm(self, message, config):
        return self.truth


@pytest.mark.parametrize('truth', OUTCOMES)
@pytest.mark.parametrize('attributes', [{}, {'tenant_id': 't1'}, {'idempotency_key': 'k1'},
                                        {'tenant_id': '', 'idempotency_key': 'k1'}])
def test_a_dead_letter_without_key_or_tenant_stays_in_the_queue(attributes, truth):
    broker = InMemoryBroker(visibility_seconds=0)
    consumer = Consumer(broker, InMemoryIdempotencyStore(), source='q', truth=truth)
    broker.publish('q', {'amount': 20}, attributes)
    assert consumer.consume()['dead_lettered'] == 1
    for _ in range(2):                                            # reported on every run, never handled
        report = consumer.reconcile()
        assert consumer.handled == [] and report['replayed'] == 0 and report['failed_keys'] == []
        assert len(report['unresolved']) == 1
    assert {outcome for _, outcome in consumer.settlements} == {'UNRESOLVED'}
    assert len(broker.receive_dead_letters('q')) == 1


def test_a_complete_dead_letter_beside_it_is_still_replayed_once():
    broker = InMemoryBroker(visibility_seconds=0)
    consumer = Consumer(broker, InMemoryIdempotencyStore(), source='q')
    for attributes in ({}, {'tenant_id': 't1', 'idempotency_key': 'k1'}):
        broker.dead_letter('q', _received(broker, attributes), 'test')
    assert consumer.reconcile()['replayed'] == 1 and consumer.reconcile()['replayed'] == 0
    assert consumer.handled == [('t1', 'k1')]


def _received(broker, attributes):
    broker.publish('q', {'amount': 20}, attributes)
    return broker.receive('q')[0]


class Service(BaseReconciliationService):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.replays = []

    def _fetch_dlq_entries(self, config=None, **kwargs):
        return [{'id': 1, 'idempotency_key': None, 'tenant_id': 't1'}]

    def _replay_dlq_entry(self, entry, config=None, **kwargs):
        self.replays.append(entry['id'])
        return True


def test_any_reconciliation_service_with_a_store_leaves_it_unresolved():
    service = Service(idempotency_store=InMemoryIdempotencyStore())
    assert service.reconcile()['unresolved'] == [1] and service.replays == []


def test_a_service_without_a_store_replays_as_before():
    service = Service()
    assert service.reconcile()['replayed'] == 1 and service.replays == [1]
