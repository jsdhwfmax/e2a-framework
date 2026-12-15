import asyncio
import threading

import pytest

from e2a import (Deadline, ModifyAccess, PhysicalOutcome, ReadAccess, RequestContext,
                 ToolDenied, run_sync)


class Probe:
    def __init__(self, material=False):
        self.material = material
        self.calls = []
        self.entered = threading.Event()
        self.released = threading.Event()
        self.permit = asyncio.Semaphore(1)

    async def execute(self, payload, config, *, ctx, **kwargs):
        async with self.permit:
            self.calls.append((ctx.tenant_id, payload, kwargs, asyncio.get_running_loop()))
            self.entered.set()
            try:
                if payload.get('wait'):
                    await asyncio.sleep(60)
                if payload.get('error'):
                    raise OSError('transport')
                return dict(status='OK', physical_success=True)
            finally:
                self.released.set()


def access(material=False, **kwargs):
    tool, trace = Probe(material), []
    ctx = RequestContext('tenant', 'correlation', **kwargs)
    cls = ModifyAccess if material else ReadAccess
    return cls(ctx, tools={'t': tool}, trajectory=trace), tool, trace


@pytest.mark.parametrize('material', [True, False])
def test_parity(material):
    io, tool, trace = access(material, idempotency_key='key')
    for payload in ({}, {'error': True}):
        a = io.call('t', payload)
        b = asyncio.run(io.acall('t', payload))
        assert a == b
        assert tool.calls[-2] == tool.calls[-1]
        assert trace[-1]['outcome'] == trace[-2]['outcome']
    assert tool.calls[0][2] == (dict(idempotency_key='key') if material else dict(safe_to_retry=True))
    assert b['outcome'] == (PhysicalOutcome.UNKNOWN if material else PhysicalOutcome.NOT_COMMITTED)


def test_same_loop_and_no_sync_reentry():
    io, tool, _ = access()

    async def on_bridge():
        with pytest.raises(RuntimeError):
            run_sync(asyncio.sleep(0))
        with pytest.raises(RuntimeError):
            io.call('t', {})
        result = await io.acall('t', {})
        assert result['physical_success'] and len(tool.calls) == 1

    run_sync(on_bridge(), timeout=2)


@pytest.mark.parametrize('material', [True, False])
def test_cancellation_releases_permit(material):
    io, tool, trace = access(material, idempotency_key='key')

    async def cancel():
        task = asyncio.create_task(io.acall('t', {'wait': True}))
        assert await asyncio.to_thread(tool.entered.wait, 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert await asyncio.to_thread(tool.released.wait, 2)

    asyncio.run(cancel())
    assert trace[-1]['status'] == 'CANCELLED'
    assert trace[-1]['outcome'] == ('UNKNOWN' if material else 'NOT_COMMITTED')
    assert len(tool.calls) == 1 and not tool.permit.locked()


def test_access_boundaries():
    ctx = RequestContext('a', 'c')
    tool = Probe(True)
    with pytest.raises(ToolDenied):
        asyncio.run(ReadAccess(ctx, tools={'t': tool}).acall('t', {}))
    with pytest.raises(ValueError):
        asyncio.run(ModifyAccess(ctx, tools={'t': tool}).acall('t', {}))
    with pytest.raises(ToolDenied):
        asyncio.run(ModifyAccess(ctx, tools={'t': Probe()}).acall('t', {}, 'key'))
    io, tool, _ = access(True, deadline=Deadline.after(-1), idempotency_key='key')
    assert asyncio.run(io.acall('t', {}))['status'] == 'DEADLINE'
    assert not tool.calls


def test_read_scope_only_narrows_and_checks_each_record():
    io, tool, trace = access()
    scope = io.scoped(allowed={'t'}, authorize=lambda ctx, name, args: args == {'id': 'owned'})
    nested = scope.scoped(allowed={'t'}, authorize=lambda *_: True)
    with pytest.raises(ToolDenied):
        asyncio.run(nested.acall('t', {'id': 'foreign'}))
    assert trace[-1]['status'] == 'DENIED' and not tool.calls
    assert asyncio.run(nested.acall('t', {'id': 'owned'}))['physical_success']
    with pytest.raises(ToolDenied):
        scope.scoped(allowed=set(), authorize=lambda *_: True).call('t', {})
    with pytest.raises(ToolDenied):
        ReadAccess(RequestContext('a', 'c'), tools={'t': Probe(True)}).scoped(
            allowed={'t'}, authorize=lambda *_: True)


def test_deadline_cancels_inflight_write_without_resending():
    io, tool, trace = access(True, idempotency_key='one', deadline=Deadline.after(0.15))
    result = asyncio.run(io.acall('t', {'wait': True}))
    assert result['outcome'] == PhysicalOutcome.UNKNOWN
    assert tool.released.wait(2) and len(tool.calls) == 1
    assert trace[-1]['outcome'] == 'UNKNOWN'


def test_scoped_reads_refuse_expired_context_before_transport():
    io, tool, trace = access(deadline=Deadline.after(-1))
    with pytest.raises(ToolDenied):
        asyncio.run(io.scoped(allowed={'t'}, authorize=lambda *_: True).acall('t', {}))
    assert not tool.calls and trace[0]['status'] == 'DENIED'
