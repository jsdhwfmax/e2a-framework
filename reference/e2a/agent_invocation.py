"""Bounded in-process invocation of trusted read-only BaseAgent specialists."""
import asyncio
import json
import math
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar, copy_context
from dataclasses import dataclass
from threading import BoundedSemaphore, Event
from types import MappingProxyType
from uuid import uuid4

from .adaptive import BudgetExceeded, TurnBudget
from .agents import BaseAgent
from .capabilities import capabilities_of
from .config import scoped_config
from .context import RequestContext, ToolDenied
from .core import BulkheadFullError, DeadlineExceeded
from .delegated import DelegatedRuntime
from .identity import Identity

active_delegation = ContextVar("e2a_active_delegation", default=None)


@dataclass(frozen=True, slots=True)
class SpecialistModelBudget:
    output_tokens: int
    micros_per_token: int
    framing_tokens: int = 128

    def __post_init__(self):
        if type(self.output_tokens) is not int or self.output_tokens < 1:
            raise ValueError("expected a positive output token limit")
        if any(type(n) is not int or n < 0 for n in (self.micros_per_token, self.framing_tokens)):
            raise ValueError("expected explicit nonnegative model bounds")


class LocalAgentExecutor:
    """Application-owned worker pool with immediate admission and no work queue."""

    def __init__(self, max_workers: int):
        if type(max_workers) is not int or max_workers < 1:
            raise ValueError("expected a positive worker limit")
        self._slots = BoundedSemaphore(max_workers)
        self._workers = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="e2a-specialist")

    async def submit(self, run, cancelled):
        """Run admitted work and signal abandonment if the waiter is cancelled."""
        if not self._slots.acquire(blocking=False):
            raise BulkheadFullError("specialist worker pool saturated")
        try:
            worker = self._workers.submit(copy_context().run, run)
        except BaseException:
            self._slots.release()
            raise
        worker.add_done_callback(lambda _: self._slots.release())
        wrapped = asyncio.wrap_future(worker)
        try:
            return await asyncio.shield(wrapped)
        except asyncio.CancelledError:
            cancelled.set()
            worker.cancel()
            # A running worker cannot be stopped by Future.cancel(). Consume any
            # late exception and retain the worker slot until its callback fires.
            wrapped.add_done_callback(_consume_late_result)
            raise

    def close(self):
        """Drain and shut down from the application owner thread."""
        self._workers.shutdown(wait=True, cancel_futures=True)


def _consume_late_result(future):
    if not future.cancelled():
        future.exception()


@dataclass(frozen=True, slots=True)
class _DelegationScope:
    identity: Identity
    context: RequestContext
    budget: TurnBudget
    path: tuple
    tools: Mapping[str, object]
    cancellations: tuple[Event, ...]
    model: SpecialistModelBudget | None
    depth: int

    def check(self):
        if any(event.is_set() for event in self.cancellations):
            raise DeadlineExceeded("the requesting delegation was cancelled")
        self.context.deadline.check("delegated operation")
        self.budget.deadline.check("delegated operation")

    async def infer(self, service, messages, config, kwargs):
        self.check()
        if self.model is None:
            raise ToolDenied("inference is not allowed for this specialist")
        if isinstance(service, DelegatedRuntime) or "refusal_fallback_server" in capabilities_of(service, config):
            raise ToolDenied("an opaque model runtime cannot supply bounded local inference")
        limit = self.model
        bound = len(json.dumps(messages, ensure_ascii=False).encode()) + limit.framing_tokens + limit.output_tokens
        with self.budget.reserve("model", depth=self.depth, tokens=bound,
                                 cost_micros=bound * limit.micros_per_token):
            self.check()
            result = await service.process_inference(messages, config, **(kwargs | {
                "max_output_tokens": limit.output_tokens, "llm_max_retries": 0, "model_routes": [],
                "enable_context_caching": False, "bypass_cache": True, "dlp_enabled": True,
            }))
            self.check()
            if result.get("status") == "SUCCESS":
                usage = result.get("usage") or {}
                counts = [usage.get(key) for key in ("input_tokens", "output_tokens")]
                if (any(type(n) is not int or n < 0 for n in counts)
                        or not 0 < sum(counts) <= bound
                        or counts[1] > limit.output_tokens):
                    raise BudgetExceeded("missing or excessive specialist model usage")
                cost = (result.get("metadata") or {}).get("cost_usd")
                if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost)
                                         or cost < 0 or cost * 1_000_000 > bound * limit.micros_per_token):
                    raise BudgetExceeded("specialist exceeded price bound")
                if result.get("tool_calls") or result.get("truncated") or result.get("physical_success") is not True:
                    raise ToolDenied("invalid specialist model output")
            return result


@dataclass(frozen=True, slots=True)
class _LocalInvocation:
    identity: Identity
    budget: TurnBudget | None
    binding_key: tuple[str, str]
    cost_micros: int | None
    depth: int


class LocalAgentDelegate:
    """A trusted, request-scoped specialist binding with its own narrow config."""

    def __init__(self, executor: LocalAgentExecutor, factory, project, *,
                 config=None, granted_tools=(), model: SpecialistModelBudget | None = None):
        if not isinstance(executor, LocalAgentExecutor) or not callable(factory) or not callable(project):
            raise ValueError("a bounded executor, agent factory and projection are required")
        if model is not None and not isinstance(model, SpecialistModelBudget):
            raise ValueError("invalid specialist model budget")
        config = dict(config or {})
        self._tools = MappingProxyType(dict(config.pop("tools", {})))
        config.pop("resources", None)
        if config.get("scopes"):
            raise ValueError("resolve trusted specialist configuration before binding")
        self._config = MappingProxyType(config)
        self._executor, self._factory, self._project = executor, factory, project
        self._grants, self._model = frozenset(granted_tools), model

    async def __call__(self, args, ctx, *, invocation=None):
        if not isinstance(invocation, _LocalInvocation):
            raise ToolDenied("invoke a local specialist through governed capability access")
        identity, budget = invocation.identity, invocation.budget
        binding_key, cost_micros, depth = invocation.binding_key, invocation.cost_micros, invocation.depth
        parent = active_delegation.get()
        if parent is not None:
            parent.check()
            if identity != parent.identity or budget is not parent.budget:
                raise ToolDenied("delegation cannot change identity or budget")
        if budget is None or cost_micros is None:
            raise ToolDenied("delegation requires an explicit shared budget and cost bound")
        path = parent.path if parent is not None else ()
        if binding_key in path:
            raise ToolDenied("recursive specialist delegation")
        tools = MappingProxyType({
            name: tool for name, tool in self._tools.items()
            if name in self._grants and (parent is None or parent.tools.get(name) is tool)
        })
        cancelled = Event()
        execution_id = str(uuid4())
        trace = {"execution_id": execution_id}
        if parent_id := ctx.trace.get("execution_id"):
            trace["parent_execution_id"] = parent_id
        child = ctx.child(idempotency_key=None, trace=MappingProxyType(trace),
                          settings=MappingProxyType({"timeout": ctx.setting("timeout", 5.0), "retries": 0}))

        scope = _DelegationScope(identity, child, budget, (*path, binding_key), tools,
                                 (*(parent.cancellations if parent else ()), cancelled), self._model,
                                 parent.depth + 1 if parent else depth)
        scope.check()

        def run():
            with budget.reserve("delegation", depth=scope.depth, cost_micros=cost_micros):
                token = active_delegation.set(scope)
                try:
                    return self._run(args, child, scope)
                finally:
                    cancelled.set()
                    active_delegation.reset(token)

        result = await self._executor.submit(run, cancelled)
        ctx.deadline.check("specialist result")
        return result

    def _run(self, args, ctx, scope):
        from .capability_resolution import CapabilityReadTool

        scope.check()
        ctx.deadline.check("specialist start")
        agent = self._factory()
        protected = ("run", "_act", "_confirm", "_infer", "_infer_async", "_resolve_llm_service")
        if not isinstance(agent, BaseAgent) or any(
            getattr(getattr(agent, name), "__func__", None) is not getattr(BaseAgent, name)
            for name in protected
        ):
            raise ToolDenied("specialist must use the read-only BaseAgent lifecycle")

        config = scoped_config(dict(self._config), getattr(agent, "agent_name", type(agent).__name__), ctx.tenant_id)
        config["tools"] = {
            name: tool for name, tool in scope.tools.items() if type(tool) is CapabilityReadTool
        }
        config["resources"] = {}
        declared = getattr(agent, "allowed_tools", None)
        if declared is not None:
            config["tools"] = {name: tool for name, tool in config["tools"].items() if name in declared}
            # An explicit agent allowlist otherwise replaces the governance policy in BaseAgent.
            policy = getattr(config.get("governance_engine"), "tool_policy", {}) or {}
            governed = policy.get(getattr(agent, "agent_name", type(agent).__name__))
            if governed is not None:
                config["tools"] = {name: tool for name, tool in config["tools"].items() if name in governed}
        state = agent.run({"arguments": args.model_dump(mode="json")}, config=config, ctx=ctx)
        scope.check()
        ctx.deadline.check("specialist projection")
        failure = state.get("failure")
        if failure:
            if failure.get("error") == "BudgetExceeded":
                raise BudgetExceeded("specialist budget exhausted")
            if failure.get("error") == "DeadlineExceeded":
                raise DeadlineExceeded("specialist deadline reached")
            if state.get("refusal"):
                raise ToolDenied("specialist refused")
            raise RuntimeError("specialist did not complete")
        if state.get("evaluation") == "FALLBACK":
            raise ToolDenied("specialist evaluation refused the response")
        return self._project(state.get("response"))
