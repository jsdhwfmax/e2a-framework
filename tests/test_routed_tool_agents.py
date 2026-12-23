"""The routed tool agents of the multimodal orchestrator send the request's key, send once, and report a
transport error as UNKNOWN (E2A-007): a request that is repeated is reconciled, never sent again."""
import sys
import types
from pathlib import Path

import pytest

import e2a_base
from e2a import BaseRAGPipeline
from e2a.core import CircuitOpenError
from e2a.tools import _TOOL_SERVICE_CACHE, MCPToolService, RestToolService
from e2a_inmemory_adapters import InMemoryIdempotencyStore


class Rag(BaseRAGPipeline):
    def _evaluate_answer(self, answer, config=None, **kwargs):
        return 1.0


def service(base, *answers):
    class Tool(base):
        def __init__(self):
            super().__init__()
            self.calls = []

        async def _send_request(self, endpoint, body, **kwargs):
            self.calls.append((kwargs.get('idempotency_key'), endpoint, body))
            answer = answers[min(len(self.calls), len(answers)) - 1]
            if isinstance(answer, Exception):
                raise answer
            return dict(answer)
    return Tool()


ROUTES = [('API_TOOL_CALL', 'http', RestToolService), ('MCP_TOOL_CALL', 'mcp', MCPToolService)]


@pytest.fixture(params=ROUTES, ids=['api', 'mcp'])
def route(request, monkeypatch):
    package = types.ModuleType('src')
    package.e2a_base = e2a_base
    monkeypatch.setitem(sys.modules, 'src', package)
    monkeypatch.setitem(sys.modules, 'src.e2a_base', e2a_base)
    # the orchestrator is a reference template, not part of the installed package
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent.parent / 'reference'))
    monkeypatch.delitem(sys.modules, 'multimodal_orchestrator', raising=False)
    import multimodal_orchestrator as orchestrator
    monkeypatch.delitem(sys.modules, 'multimodal_orchestrator')
    intent, transport, base = request.param
    store = InMemoryIdempotencyStore()

    def start(*answers, **settings):
        tool = service(base, *answers)
        monkeypatch.setitem(_TOOL_SERVICE_CACHE, (transport, 'issue_007'), tool)
        flow = orchestrator.MultiAgentOrchestratorWorkflow(Rag(), None)

        def send():
            return flow.execute({'tenant_id': 't1', 'query': 'post', 'intent': intent, 'tool_name': 'issue_007',
                                 'tool_payload': {'amount': 20}},
                                {'idempotency_store': store, **settings}, idempotency_key='K1', intent_score=1.0)
        return tool, send
    return start


def test_e2a_007_a_broken_connection_is_unknown_and_not_sent_again(route):
    tool, send = route(ConnectionError('reset by peer'))
    first, second = send(), send()
    assert [key for key, *_ in tool.calls] == ['K1']
    assert first['outcome'] == 'UNKNOWN' and second['status'] == 'RECOVERY_REQUIRED'


def test_an_answer_the_tool_cannot_read_is_not_sent_again(route):
    tool, send = route(KeyError('posting_id'))              # raised after the posting, while reading the answer
    first, second = send(), send()
    assert first['outcome'] == 'UNKNOWN' and second['status'] == 'RECOVERY_REQUIRED' and len(tool.calls) == 1


def test_the_key_does_not_switch_on_tool_retries(route):
    tool, send = route(ConnectionError('reset by peer'), retries=3)
    assert send()['outcome'] == 'UNKNOWN' and len(tool.calls) == 1


def test_a_posting_carries_the_key_and_is_replayed(route):
    tool, send = route({'status': 200, 'physical_success': True})
    first, second = send(), send()
    assert first['outcome'] == 'COMMITTED' and second['status'] == 'REPLAYED'
    assert [key for key, *_ in tool.calls] == ['K1']


def test_a_call_that_was_never_sent_may_be_tried_again(route):
    tool, send = route(CircuitOpenError('circuit open'), {'status': 200, 'physical_success': True})
    first, second = send(), send()
    assert first.get('outcome') != 'UNKNOWN' and first['failed_keys']
    assert second['outcome'] == 'COMMITTED' and len(tool.calls) == 2
