"""A slow command is reported, not raised: it is already saved when its time is measured (E2A-005, O-1)."""
from pydantic import BaseModel

import e2a_cqrs_base as cqrs
from e2a_inmemory_adapters import InMemoryIdempotencyStore


class In(BaseModel):
    sid: str


class Out(BaseModel):
    sid: str = ''
    status: str = 'ok'


class Command(cqrs.BaseCommandService):
    input_dto_model, output_dto_model = In, Out

    def __init__(self, outbox):
        self.outbox = outbox

    def _execute_business_logic(self, dto, config, **kwargs): return Out(sid=dto.sid)
    def _execute_outbox_commit(self, dto, config, **kwargs): self.outbox.append(dto.sid)
    def _synchronize_cache(self, dto, config, **kwargs): pass


class Orchestrator(cqrs.BaseOrchestrator):
    def __init__(self):
        self.outbox, self.dead_letters = [], []

    def _is_read_scenario(self, state, config): return False
    def _get_query_service(self, resource, config): raise NotImplementedError
    def _get_command_service(self, action, config): return Command(self.outbox)
    def _generate_idempotency_key(self, state, config, **kwargs): return state['sid']
    def _handle_error(self, error, state, config, **kwargs): state['error'] = repr(error)
    def _send_to_dlq(self, failed_keys, config=None, **kwargs): self.dead_letters += failed_keys


def breaches(state):
    return [e for e in state['message_log'] if e['event'] == 'command_latency_slo_breached']


def test_a_slow_command_returns_its_result_and_is_replayed():
    flow, config = Orchestrator(), {'idempotency_store': InMemoryIdempotencyStore(), 'max_latency': 0.0}
    first = flow.execute({'tenant_id': 't1', 'sid': 'S1'}, config)
    assert 'error' not in first and first['status'] == 'ok' and first['failed_keys'] == []
    assert breaches(first)[0]['level'] == 'WARN' and breaches(first)[0]['max_latency'] == 0.0
    assert flow.execute({'tenant_id': 't1', 'sid': 'S1'}, config)['status'] == 'REPLAYED'
    assert flow.outbox == ['S1'] and flow.dead_letters == []


def test_a_command_within_its_limit_reports_no_breach():
    state = Orchestrator().execute({'tenant_id': 't1', 'sid': 'S1'}, {'max_latency': 60.0})
    assert state['status'] == 'ok' and breaches(state) == []


def test_a_request_whose_deadline_has_passed_still_stops_before_the_command():
    flow = Orchestrator()
    state = flow.execute({'tenant_id': 't1', 'sid': 'S1'}, {'max_latency': 0.0}, deadline=0.0)
    assert 'DeadlineExceeded' in state['error'] and flow.outbox == []
