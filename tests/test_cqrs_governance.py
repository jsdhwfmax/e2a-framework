"""The CQRS orchestrator with a governance engine attached: the gate runs, and commands and queries go through."""
import pytest
from pydantic import BaseModel

import e2a_cqrs_base as cqrs


class SettlementIn(BaseModel):
    sid: str


class SettlementOut(BaseModel):
    sid: str = ''
    status: str = 'ok'
    reason: str = ''


class Command(cqrs.BaseCommandService):
    input_dto_model, output_dto_model = SettlementIn, SettlementOut

    def __init__(self, commits):
        super().__init__()
        self.commits = commits

    def _execute_business_logic(self, dto, config, **kwargs):
        return SettlementOut(sid=dto.sid)

    def _execute_outbox_commit(self, dto, config, **kwargs):
        self.commits.append(dto.sid)

    def _synchronize_cache(self, dto, config, **kwargs):
        pass


class Query(cqrs.BaseQueryService):
    output_dto_model = SettlementOut

    def _generate_cache_key(self, query_params, tenant_id):
        return f"{tenant_id}:{query_params['sid']}"

    def _read_from_cache(self, cache_key, io_config):
        return None

    def _execute_db_read(self, query_params, config, **kwargs):
        return {'sid': query_params['sid'], 'status': 'found'}

    def _write_to_cache(self, cache_key, data, io_config):
        pass


class Orchestrator(cqrs.BaseOrchestrator):
    def __init__(self):
        super().__init__()
        self.commits = []

    def _is_read_scenario(self, state, config):
        return state.get('action') == 'read'

    def _get_query_service(self, resource, config):
        return Query()

    def _get_command_service(self, action, config):
        return Command(self.commits)

    def _generate_idempotency_key(self, state, config, **kwargs):
        return state['sid']

    def _handle_error(self, error, state, config, **kwargs):
        state['error'] = repr(error)


def governance(calls):
    """An engine whose hooks pass the state through and record the io_config the gate received."""
    class Recording(cqrs.BaseGovernanceFramework):
        def enforce_governance_gate(self, state, io_config=None, config=None, **kwargs):
            calls.append(io_config)
            return super().enforce_governance_gate(state, io_config, config, **kwargs)
    hooks = {name: (lambda self, state=None, *args, **kwargs: state)
             for name in cqrs.BaseGovernanceFramework.__abstractmethods__}
    return type('Engine', (Recording,), hooks)()


@pytest.mark.parametrize('action', ['post', 'read'])
def test_a_request_passes_the_governance_gate_and_runs(action):
    calls, orchestrator = [], Orchestrator()
    state = orchestrator.execute({'tenant_id': 't1', 'sid': 'S1', 'action': action},
                                 {'governance_engine': governance(calls), 'io_config': {'region': 'eu'}})
    assert 'error' not in state
    assert len(calls) == 1
    assert state['status'] == ('found' if action == 'read' else 'ok')
    assert orchestrator.commits == ([] if action == 'read' else ['S1'])


def test_a_refusal_by_the_gate_stops_the_command():
    class Refusing(cqrs.BaseGovernanceFramework):
        def _execute_semantic_firewall(self, state, config, **kwargs):
            raise PermissionError('refused by policy')
    hooks = {name: (lambda self, state=None, *args, **kwargs: state)
             for name in Refusing.__abstractmethods__}
    engine = type('Engine', (Refusing,), hooks)()
    orchestrator = Orchestrator()
    state = orchestrator.execute({'tenant_id': 't1', 'sid': 'S1', 'action': 'post'}, {'governance_engine': engine})
    assert 'refused by policy' in state['error']
    assert orchestrator.commits == []
