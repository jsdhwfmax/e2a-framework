# src/workflows/multimodal_orchestrator.py
#
# Four peer agents — RAGAgent, MCPToolAgent, APIToolAgent, and
# GenericLLMOnlyAgent (a concrete subclass of the abstract LLMOnlyAgent
# in src/e2a_base.py) — orchestrated by an E2A Route, with
# FallbackAgent handling any intent that matches none of the four (or
# that the semantic router scores below min_confidence). Drop into
# src/workflows/. Imports everything it builds on from src/e2a_base.py
# (Playbook Section 3) — that file is never modified.
#
# github.com/subhamviky/e2a-framework

import asyncio
import os
from typing import Any, Dict, Optional, TypedDict

from e2a import Route, Steps

from src.e2a_base import (
    BulkheadFullError,
    CircuitOpenError,
    Deadline,
    PhysicalOutcome,
    _run_on_bridge_loop,
    resolve_config,
    BaseLLMAgentService,
    BaseAgent,
    BaseWorkflow,
    BaseRAGPipeline,
    LLMOnlyAgent,
    _get_tool_service,
)


class OrchestratorState(TypedDict, total=False):
    query: str
    tenant_id: str
    correlation_id: str
    intent: str
    intent_score: float
    tool_name: str
    tool_payload: Dict[str, Any]
    mcp_server_url: str
    mcp_tool_name: str
    audio_uri: str
    image_uri: str
    document_uri: str
    text: str
    response: Dict[str, Any]


def _run_tool(coro, config, kwargs):
    """Run a tool-service coroutine from the synchronous agent path on the
    shared bridge loop (never asyncio.run: a fresh loop per call cannot be
    cancelled by a parent and breaks per-loop primitives). The wait is
    bounded by the request deadline, else by timeout x (retries + 1); on
    expiry the coroutine is CANCELLED, not orphaned."""
    deadline = Deadline.coerce(kwargs.get('deadline'))
    bound = float(resolve_config('timeout', config, kwargs)) * (int(resolve_config('retries', config, kwargs)) + 1) + 1.0
    return _run_on_bridge_loop(coro, timeout=min(bound, deadline.remaining() + 0.5) if deadline else bound)


class ModalityPreprocessor:
    def transcribe(self, audio_uri: str, config: Optional[dict] = None,
                    **kwargs) -> str:
        """kwargs: stt_provider, max_audio_duration_seconds. Raises
        NFRViolationError (defined above in this file) if the object at audio_uri
        exceeds max_audio_duration_seconds before the STT provider is
        ever called — same pre-flight pattern BaseAgent.run() uses for
        max_latency (Section 2.3)."""
        raise NotImplementedError("wire to Transcribe / Speech-to-Text")

    def extract(self, document_uri: str, config: Optional[dict] = None,
                **kwargs) -> str:
        """kwargs: document_extractor, max_document_pages. Same
        pre-flight page-count check as transcribe()'s duration check."""
        raise NotImplementedError("wire to Textract / Document AI")


# ======================================================================
# Four peer agents, all BaseAgent subclasses defined above in this
# resolved through the same agent_registry lookup in _get_agent()
# below — no agent knows about the others, and none is a special case
# of any other. Each implements exactly the five abstract methods
# BaseAgent.run() calls (Section 2.3): _build_messages, _apply_policy,
# _evaluate_output, _fallback, _handle_error. Nothing here is a new
# hook — the tool-call agents reuse _get_tool_service() precisely as
# OrderOpsAgent does in Section 4.6, just with transport forced instead
# of left to config['mcp_server_registry'] auto-detection.
# ======================================================================
class RAGAgent(BaseAgent):
    """E2A v1.2 hooks: retrieval in _prepare (after the screening stages), grounding in the
    prompt, the pipeline's public evaluate_answer() as the evaluation."""
    agent_name = "RAGAgent"

    def __init__(self, rag_pipeline: BaseRAGPipeline):
        self.rag_pipeline = rag_pipeline  # composed in, not inherited —
        # same pattern as prompt_registry in Section 4.7

    def _prepare(self, state, ctx):
        results = self.rag_pipeline.retrieve(state["query"], dict(ctx.settings), ctx=ctx)
        state["grounding"] = "\n".join(r.get("text", "") for r in results)

    def _build_messages(self, state, ctx):
        return [{"role": "user", "content": f"{state.get('grounding', '')}\n\n{state['query']}"}]

    def _evaluate_output(self, response, state, ctx):
        # v1.2: scoring an answer is a public capability of the pipeline
        # (evaluate_answer); its protected hook stays inside the pipeline (rule R2).
        return self.rag_pipeline.evaluate_answer(response.get("text", ""), config=dict(ctx.settings))

    def _fallback(self, state, ctx):
        return {"text": "", "metadata": {"degraded": True, "reason": "faithfulness_threshold"}}

    def _handle_error(self, error, state, ctx, failed_keys):
        failed_keys.add(state.get("correlation_id") or ctx.correlation_id)


class _ToolAgent(BaseAgent):
    """A deterministic agent (no model step): the tool call is the agent's material act
    (_act, only after the screening and decision stages and before the deadline), and its
    typed result decides the outcome (Logical-vs-Physical rule, Section 2.6)."""
    transport = "http"

    def _build_messages(self, state, ctx):
        return None

    def _call(self, service, state, ctx, config):
        # the request's key lets the tool recognise a repeat; it must not switch on the tool's own retries
        return service.execute(state.get("tool_payload", {}), config, ctx=ctx,
                               idempotency_key=ctx.idempotency_key, retries=0)

    def _act(self, state, ctx):
        # _get_tool_service() is the same registry-resolution function _resolve_tool_call()
        # calls internally (Section 2.8), with the transport pinned, so the long-lived
        # instance per dependency (and its circuit and retry budget) is reused.
        config = dict(ctx.settings)
        service = _get_tool_service(state["tool_name"], config, transport=self.transport)
        try:
            result = _run_tool(self._call(service, state, ctx, config), config, {"deadline": ctx.deadline})
        except (PermissionError, ValueError, CircuitOpenError, BulkheadFullError):
            raise       # a refusal: final for the first two, never sent (so free to try again) for the others
        except Exception as error:      # the call may have taken effect: reconcile, never send it again
            result = {"status": "ERROR", "physical_success": False,
                      "outcome": PhysicalOutcome.UNKNOWN, "error": str(error)}
        state["tool_result"] = result
        state["response"] = ({"text": "", "tool_result": result} if result.get("physical_success") else
                             {"text": "", "metadata": {"degraded": True, "reason": f"{self.transport}_tool_call_failed"}})
        return [result]               # typed: COMMITTED / NOT_COMMITTED / UNKNOWN -> state['outcome']

    def _handle_error(self, error, state, ctx, failed_keys):
        failed_keys.add(state.get("correlation_id") or ctx.correlation_id)


class APIToolAgent(_ToolAgent):
    agent_name = "APIToolAgent"
    transport = "http"


class MCPToolAgent(_ToolAgent):
    agent_name = "MCPToolAgent"
    transport = "mcp"

    def _call(self, service, state, ctx, config):
        # mcp_server_url / mcp_tool_name follow the same kwargs MCPToolService._get_endpoint()
        # and _build_payload() read (Section 3, MCPToolService).
        return service.execute(state.get("tool_payload", {}), config, ctx=ctx,
                               idempotency_key=ctx.idempotency_key, retries=0,
                               mcp_server_url=state.get("mcp_server_url"),
                               mcp_tool_name=state.get("mcp_tool_name", state.get("tool_name")))


class GenericLLMOnlyAgent(LLMOnlyAgent):
    """Reference implementation of LLMOnlyAgent — text handled inline,
    audio/document routed through a composed ModalityPreprocessor,
    image passed straight to a vision-capable model. Generic (no
    domain fields), so it ships here rather than in src/agents/, same
    as RAGAgent/MCPToolAgent/APIToolAgent below. Subclass LLMOnlyAgent
    directly instead of this class for any agent that needs different
    per-modality handling — this is one valid implementation, not the
    only one."""

    def __init__(self, modality_preprocessor: Optional["ModalityPreprocessor"] = None):
        self.modality_preprocessor = modality_preprocessor or ModalityPreprocessor()

    def _detect_modality(self, state, config=None, **kwargs) -> str:
        for key, modality in (("audio_uri", "AUDIO"), ("image_uri", "IMAGE"),
                               ("document_uri", "DOCUMENT")):
            if state.get(key):
                return modality
        return "TEXT"

    def _handle_text(self, state, config=None, **kwargs) -> Dict[str, Any]:
        messages = [{"role": "user", "content": state.get("text", "")}]
        return self._infer(messages, config,
                           model_id=self._select_model("TEXT", config, **kwargs), **kwargs)

    def _handle_audio(self, state, config=None, **kwargs) -> Dict[str, Any]:
        transcript = self.modality_preprocessor.transcribe(
            state["audio_uri"], config, **kwargs)
        messages = [{"role": "user", "content": transcript}]
        return self._infer(messages, config,
                           model_id=self._select_model("AUDIO", config, **kwargs), **kwargs)

    def _handle_document(self, state, config=None, **kwargs) -> Dict[str, Any]:
        extracted = self.modality_preprocessor.extract(
            state["document_uri"], config, **kwargs)
        messages = [{"role": "user", "content": extracted}]
        return self._infer(messages, config,
                           model_id=self._select_model("DOCUMENT", config, **kwargs), **kwargs)

    def _handle_image(self, state, config=None, **kwargs) -> Dict[str, Any]:
        # vision-capable model takes the reference directly — no
        # transcription/extraction step
        messages = [{"role": "user", "content": state["image_uri"]}]
        return self._infer(messages, config,
                           model_id=self._select_model("IMAGE", config, **kwargs), **kwargs)

    def _evaluate_output(self, response, state, config=None, **kwargs) -> float:
        return 1.0 if response.get("text") else 0.0

    def _fallback(self, state, config=None, **kwargs):
        # Extraction Backstop pattern (Playbook Section 2.15), unchanged —
        # degrades to fallback_model; no re-transcription, no re-extraction.
        return {"text": "", "metadata": {"degraded": True}}

    def _handle_error(self, error, state, config=None, **kwargs):
        kwargs["failed_keys"].append(state.get("correlation_id"))


class FallbackAgent(BaseAgent):
    """Returned by _get_agent() when the semantic router matches no
    registered intent, or scores confidence below min_confidence.
    _evaluate_output() always returns 0.0, so BaseAgent.run()'s own
    confidence check (Section 2.3) fires _fallback() immediately —
    zero changes to run() or execute() were needed to add this path."""

    agent_name = "FallbackAgent"

    def _build_messages(self, state, ctx):
        return [{"role": "user", "content": state.get("query", "")}]

    def _evaluate_output(self, response, state, ctx):
        return 0.0  # forces _fallback() unconditionally

    def _fallback(self, state, ctx):
        return {"text": "", "metadata": {"degraded": True, "reason": "no_intent_match"}}

    def _handle_error(self, error, state, ctx, failed_keys):
        failed_keys.add(state.get("correlation_id") or ctx.correlation_id)


# ======================================================================
# Orchestrator — a concrete BaseWorkflow subclass, defined in this same
# file rather than a downstream repo, because none of the four agents
# above carry any domain-specific field (order_id, refund_limit, ...):
# they only read generic keys (query, tool_name, audio_uri) and compose
# collaborators, exactly like RestToolService/MCPToolService above —
# reusable across any tenant unmodified, so they belong beside those,
# not beside RefundAgent/OrderOpsAgent in src/agents/. _build_workflow() (abstract in BaseWorkflow,
# Section 2.4) constructs the route that _validate_workflow()
# checks before BaseWorkflow.execute() calls _get_agent() and agent.run() —
# execute() itself is inherited unchanged, never overridden here, exactly
# as Section 4.3 requires ("the public method is never overridden").
# ======================================================================
class MultiAgentOrchestratorWorkflow(BaseWorkflow):
    workflow_name = "MultiAgentOrchestratorWorkflow"

    def __init__(self, rag_pipeline: BaseRAGPipeline, semantic_router,
                 min_confidence: float = 0.85):
        self.semantic_router = semantic_router  # classify_intent() -> (intent, score)
        self.min_confidence = min_confidence
        # Note: LLM_ONLY resolves to a GenericLLMOnlyAgent, an instance
        # of the standalone LLMOnlyAgent abstract line above — not of
        # BaseAgent. Both satisfy the same run() contract, so the route
        # and _get_agent() below treat all four uniformly.
        self.agent_registry: Dict[str, Any] = {
            "RAG_GROUNDED": RAGAgent(rag_pipeline),
            "MCP_TOOL_CALL": MCPToolAgent(),
            "API_TOOL_CALL": APIToolAgent(),
            "LLM_ONLY": GenericLLMOnlyAgent(),
        }
        self.fallback_agent = FallbackAgent()

    def _build_workflow(self, config=None, **kwargs):
        # Preserve the legacy hook signature and its claim, propagation and replay semantics.
        return Steps(self._dispatch_route(**kwargs))

    def _dispatch_route(self, **kwargs):
        registry = kwargs.get("agent_registry", self.agent_registry)
        if not kwargs.get("intent_score", 1.0) >= self.min_confidence:
            registry = {}
        return Route("dispatch", by="intent", agents=registry, default=self.fallback_agent)

    def _validate_workflow(self, workflow, config=None, **kwargs) -> bool:
        supported = {"classify_intent", "rag_agent", "mcp_tool_agent", "llm_only_agent",
                     "api_tool_agent", "fallback", "__start__", "__end__"}
        return (isinstance(workflow, Steps) and isinstance(workflow.steps[0], Route)
                and kwargs.get("required_nodes", set()).issubset(supported))

    def _get_agent(self, intent, config=None, **kwargs):
        return self._dispatch_route(**kwargs).agent_for({"intent": intent})

    def _requires_idempotency_claim(self, state, config=None, **kwargs) -> bool:
        """Only tool-call intents can have a material side effect. RAG,
        LLM-only and fallback answers are generative reads and are never
        replayed from a stored answer."""
        return state.get("intent") in ("MCP_TOOL_CALL", "API_TOOL_CALL") \
            and kwargs.get("intent_score", 1.0) >= self.min_confidence

    def _generate_idempotency_key(self, state, config=None, **kwargs) -> str:
        import hashlib
        return hashlib.sha256(
            f"{state.get('tenant_id')}:{state.get('query', '')}".encode()
        ).hexdigest()

    def _handle_error(self, error, state, config=None, **kwargs):
        kwargs["failed_keys"].append(state.get("correlation_id"))

    # Explicit classification helper. execute accepts an already classified intent.
    def _classify_intent_node(self, state):
        intent, score = self.semantic_router.classify_intent(state["query"])
        state["intent"], state["intent_score"] = intent, score
        return state

if __name__ == "__main__":
    # Smoke test against the real src/e2a_base.py scaffold — builds and
    # validates the route, and drives BaseWorkflow.execute() (inherited,
    # unmodified) through all five peer paths without a live LLM, tool
    # backend, or vector store. See tests/ for wired integration tests.
    class _StubRAGPipeline(BaseRAGPipeline):
        def _search_index(self, query_text, query_vector, config=None, tenant_id=None, **kwargs):
            return [{"text": "stub-grounding"}]

        def _rerank(self, results, config=None, **kwargs):
            return results

        def _evaluate_answer(self, answer, config=None, **kwargs):
            return 1.0

    class _StubLLMService(BaseLLMAgentService):
        """Vendor-neutral stand-in: the only provider-specific code is these two hooks."""
        async def _dispatch_upstream_call(self, messages, model_id, temperature, max_tokens,
                                          tools, stop_sequences, cache_handle, config, **kwargs):
            return {"text": "stub-llm-reply", "metadata": {"tokens_used": 10}}

        async def _dispatch_upstream_stream(self, messages, model_id, temperature,
                                            max_tokens, config, **kwargs):
            yield "stub-llm-reply"

    class _StubRouter:
        def __init__(self, intent="LLM_ONLY", score=0.93):
            self.intent, self.score = intent, score

        def classify_intent(self, query):
            return self.intent, self.score

    for intent, score in [
        ("RAG_GROUNDED", 0.9), ("MCP_TOOL_CALL", 0.9), ("API_TOOL_CALL", 0.9),
        ("LLM_ONLY", 0.9), ("UNKNOWN_INTENT", 0.9), ("RAG_GROUNDED", 0.5),
    ]:
        wf = MultiAgentOrchestratorWorkflow(_StubRAGPipeline(), _StubRouter(intent, score))
        cfg = {"llm_service": _StubLLMService({"enable_semantic_cache": False})}
        state = {"tenant_id": "acme", "query": "test", "tool_name": "check_stock",
                 "tool_payload": {"sku": "SKU-1"}, "intent": intent, "text": "hello"}
        result = wf.execute(state, config=cfg, intent_score=score)
        print(f"{intent} (score={score}) -> {result['response']}")
    print("OK — four peer agents (one of them a GenericLLMOnlyAgent, not a\n"
          "BaseAgent subclass) + fallback, driven through the real,\n"
          "unmodified BaseWorkflow.execute().")
