# ADR 0014: Reusability no-change decisions

- **Status:** Accepted
- **Date:** 2026-12-19
- **Deciders:** repository owner

One record for the reusability work packages that stay as they are. It does not change runtime code, pins, or generated output. R03 and R02 shipped in v1.18.0. R06 shipped in e2a-managed-providers pull request 47. Checked against e2a-framework `02aa82b224266148a6b4fd6b922b690b17721d87` (tag v1.18.0).

## R01 — Context budget and tool schemas

`_estimate_tokens`, `_manage_context_budget`, and `_compile_tool_schemas` exist only in [reference/e2a/llm.py](../../../reference/e2a/llm.py) (definitions at lines 549, 552, and 592). The only production callers are the complete and stream paths in that same class (lines 327, 333, 357, 505, 509, and 701). [reference/smoke_test_llm_service.py](../../../reference/smoke_test_llm_service.py) calls the budget hook to smoke that class. A search of this owner's repositories finds no second implementation. A subclass that needs different behavior already overrides these hooks. **NO CHANGE.** No code pull request. Reconsider only when a caller outside this LLM module must run the same algorithm and cannot call or override the existing hooks.

## R04 — RAG scoring

Core leaves the score to the abstract `_evaluate_answer` hook on `BaseRAGPipeline` in [reference/e2a/rag.py](../../../reference/e2a/rag.py). Order-to-cash at `4ac698329930b0a12929f12789894aad7e2a8603` ranks with BM25 plus vector reciprocal-rank fusion and a sentence-overlap ratio (`o2c-agent-service/src/o2c_agent_service/rag/policy_rag.py`). The settlement audit at `5061e655ad3f932698a3f53f621c26e6c9bf4a2d` ranks with word-set overlap plus a policy-id bonus (`audit-ai-service/src/audit_ai_service/services/policy_rag.py`). Those are not the same semantics. **NO CHANGE.** Reconsider only if two callers are shown to share one scoring function.

## R05 — Lifecycles, ports, Java, and resiliency

Keep the Template Method lifecycles (`BaseAgent`, `BaseWorkflow`), the ports, the governance stages, and `run_sync` in [reference/e2a/resilience.py](../../../reference/e2a/resilience.py). Adapters stay at 1.13.0. Java stays at 1.11.0 under `java/e2a-core`. **NO CHANGE.** No ABC-to-Protocol conversion. Reconsider only a leaf operation that is repeated with identical behavior.

## R07 — Managed provider clients and RAG

e2a-managed-providers at `3f22c7a038c3c96f352f5284523f3957c143bf27` still builds clients inside each service (`_build_client` on `e2a_managed/managed_llm.py`, `e2a_managed/managed_rag.py`, and the cloud and provider modules). Those factories are not one shared lazy-client algorithm. **NO CHANGE.** Reconsider only construction that is independently identical.

## R08 — Orchestration

e2a-orchestration at `50fc701eee72b72281b23c727c0c4c9ebbd71bc1` is v0.4.0 and pins e2a-framework v1.17.0. Its composition is `e2a_orchestration/dispatch.py` and `e2a_orchestration/adaptive/`. The sync bridge stays `run_sync` in core. **NO CHANGE.** Do not move that pin to v1.18.0 from this note. Reconsider only in an upgrade that retests the pair.

## R09 — A2C specialists

a2c-framework at `2f70808711c0730c1a45b5e24be699aa8c172362` keeps `RequirementsAgent`, `CodeGenAgent`, `IaCAgent`, `CICDAgent`, `CodeCriticAgent`, `SDLCAgentChain`, and `LocalArtifactWriter` in `a2c_base.py`, and `GeneratorCriticAgent` in `generator_critic_agent.py`. **NO CHANGE.** Reconsider only identical prompt or artifact plumbing.

## R10 — G2C generated paths (read-only)

Checked a2c-framework `2f70808711c0730c1a45b5e24be699aa8c172362` against e2a-framework tags v1.16.0 (the pin in a2c `pyproject.toml`) and v1.18.0. No files were edited.

The Python imports written by `g2c_v12.py` (`Bindings`, `bindings_from_profile`, `resolve_config`, `BaseAgent`, `BaseWorkflow`, `Route`, `Step`, `Steps`, `BaseGovernanceFramework` and its stage classes, `BaseValidationService`, `ValidationResult`, `BaseToolService`, plus `e2a.conformance.AgentContract`, `check_paths`, and `failed`) are present on both tags. `reference/e2a_base.py` exists on both. The Java types written by `g2c_java12.py` (`com.subhamviky.e2a.agent.BaseAgent`, workflow, governance, tool, llm, `E2AConfig`, and `com.subhamviky.e2a.test.AgentContract`) still exist under `java/e2a-core` and `java/e2a-test` on both tags.

Intentional version differences, not missing paths: A2C pins core v1.16.0 while the framework tag is v1.18.0; orchestration v0.4.0 pins v1.17.0; `E2A_JAVA_VERSION` in `g2c_java12.py` is the string `1.9.1` while `java/pom.xml` is 1.11.0 on both tags; Java generation accepts only capacity, firewall, and approval, while Python generation accepts six stages. **NO CHANGE.** Do not promote pins to the latest tag from this check. Reconsider only if a generated import is absent on the tag that generator actually pins.

## R11 — P0 bootstrap

`ScaffoldRequest`, `ScaffoldResult`, `BaseProjectBootstrapper`, `PythonPoetryBootstrapper`, `JavaMavenBootstrapper`, `ProjectBootstrapperFactory`, and `BootstrapAndGenerateWorkflow` stay in a2c-framework `base_project_bootstrapper.py`. `GeneratorFactory` stays in `generator_factory.py`. **NO CHANGE.** Reconsider only scaffold fragments that are proven identical.

## R12 — Capability-oriented DSA

capability-oriented-dsa at `1036df91d1b011c3e47a85dd4ca1caff3a3f2a85` keeps direct algorithm kernels and the optional governed layer (`DSAFacade`) in `src/capability_oriented_dsa/__init__.py`. **NO CHANGE.** No algorithm edits.

## Consequences

Consumers are unchanged. There is no framework or provider release for this record. A later identical-algorithm finding is a new, separate change.
