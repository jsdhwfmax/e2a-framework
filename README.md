# E2A — Enterprise-to-Agentic Architecture Framework

**Concrete agent application reference:** The [Concrete Agents design](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/CONCRETE_AGENTS_DESIGN.md) shows how finance specialists consume E2A contracts for bounded tool invocation, agent/MCP/direct routing, evidence validation and approval proposals. These examples demonstrate application responsibilities; they do not establish that every E2A governance seam is integrated in each example or that managed providers are deployed.

![E2A — Enterprise-to-Agentic Architecture Framework](docs/assets/e2a-banner.png)

> **The runtime changes. The architectural responsibilities do not disappear.**

E2A is a vendor-neutral architecture framework for applying enterprise engineering discipline to Agentic AI systems. [The challenges it handles, at a glance](#challenges-handled-at-a-glance).

It focuses on the boundary where probabilistic reasoning meets deterministic enterprise execution: identity, tenancy, policy, state, tools, systems of record, reliability, observability, cost, evaluation, and confirmed physical outcomes.

> **Core thesis:** Probabilistic intelligence may propose an action. Deterministic enterprise controls must authorize, execute, and confirm material outcomes.

---

> **In one sentence.** E2A is the runtime layer of a reusable engineering platform that turns business and architectural requirements into governed, AI-enabled applications: reusable execution contracts, cloud adapters, deterministic transaction boundaries and automated verification. Its siblings generate the projects (A2C, G2C, P0), bind the model providers (e2a-managed-providers) and supply algorithms (DSA); [the family at a glance](https://github.com/subhamviky/subhamviky#the-framework-family-at-a-glance).

For a read-only walkthrough of how applications consume E2A contracts, orchestration and A2C, see the [Agent Framework Studio](https://enterprise-agentic-showcase-cvbpnzmp8t3d5r8s8eoz7j.streamlit.app/framework-studio). It does not import or run the frameworks.

<!-- design-docs-link -->

**Design documents:** [this repository's design documents, Markdown and PDF](#design-documents) · [every design document across the portfolio](https://github.com/subhamviky/subhamviky/blob/main/DESIGN_DOCUMENTS.md)

<!-- /design-docs-link -->

## Challenges handled at a glance

**E2A is a framework for building enterprise agentic AI services.** It handles the cross-cutting challenges, so a service's own code holds only its business logic:
- the **distributed-system** ones: idempotency, consistency, concurrency, capacity, availability, identity and tenancy, observability;
- the **AI-specific, probabilistic** ones: grounding, structured output, injection, data leakage, tool authority, cost and loop limits, evaluation.

Each row names the class or method that does the work and a test that exercises it. Python throughout; e2a-java implements the idempotency claim, governance stages, identity at ingress, workflow steps, `Deadline` and `PhysicalOutcome`. The [core design document, Appendix D](docs/design/core/E2A_FRAMEWORK_DESIGN.md#appendix-d-challenges-handled-traceability) links each row to its specification.

**Find your concern:** reliability and SRE → A1–A3, A11–A12 · data integrity → A4–A7 · capacity → A8–A10 · security → A13–A14, B5–B7 · FinOps → B8–B10 · AI quality → B1–B4, B12 · the model-to-action boundary → C.

**A. Distributed-system challenges (deterministic)**

| # | Challenge | How E2A handles it | Proof |
|---|---|---|---|
| A1 | A retried or duplicated request acts twice | `BaseIdempotencyStore.claim / complete / fail`; the workflow derives the key | [port contract](tests/test_port_contract.py) |
| A2 | Retry storms, blind retries | One retry rule (`is_retryable`, `classify_error`); model retries honour `Retry-After` within the `Deadline` | [test_v151](tests/test_v151.py), [test_v190](tests/test_v190.py) |
| A3 | A failing dependency takes the service down | `CircuitBreaker` (an outage opens it, throttling does not), `Bulkhead`, `ResiliencePolicy` | [test_v151](tests/test_v151.py), [smoke](reference/smoke_test_concurrency.py) |
| A4 | Lost updates | Versioned writes: `get_versioned` / `put_if_version`, else `ConcurrencyConflict` | [port contract](tests/test_port_contract.py), [smoke](reference/smoke_test_cqrs_concurrency.py) |
| A5 | A state change and its event diverge | `put_if_version(..., outbox=[…])` in one commit; `BrokerOutboxSweeper` publishes each record once | [test_v173](tests/test_v173.py) |
| A6 | At-least-once delivery | `IdempotentConsumer.consume / settle`: exactly-once effects, dead letter after too many deliveries | [test_v170](tests/test_v170.py) |
| A7 | Two workers on one job | Leases with fencing tokens (`BaseDistributedLock`); an expired claim is taken over | [port contract](tests/test_port_contract.py), [test_v170](tests/test_v170.py) |
| A8 | Overload, one tenant starving the others | `InflightLimiter` / `CapacityStage`, per-tenant permits, `validate_capacity`; a bounded wait, then a typed `AdmissionTimeout` or `BulkheadFullError` | [test_governance_stages](tests/test_governance_stages.py), [smoke](reference/smoke_test_concurrency.py) |
| A9 | Cache stampede | `BaseCacheStore.get_or_load` (single flight) | [smoke](reference/smoke_test_concurrency.py) |
| A10 | Slow paths | A `Deadline` per request; `max_latency` raises `NFRViolationError` | [test_governance_stages](tests/test_governance_stages.py) |
| A11 | A crash in the middle of a workflow | `BaseCheckpointStore`; `BaseWorkflow.resume` (refuses a changed definition) | [port contract](tests/test_port_contract.py), [test_workflow_steps](tests/test_workflow_steps.py) |
| A12 | A timeout after a possible commit | `PhysicalOutcome.UNKNOWN` parks the key; `BaseReconciliationService.reconcile` asks the system of record; never a blind retry | [smoke](reference/smoke_test_concurrency.py) |
| A13 | A spoofed tenant or caller | `ClaimMapIdentityResolver` takes the tenant from verified claims, not the body; `require_roles` per action | [test_v170](tests/test_v170.py), [test_v180](tests/test_v180.py) |
| A14 | Secrets in code or configuration | The literal-secret rule; `BaseCredentialProvider`; the release gate's `scan_secrets` | [test_v170](tests/test_v170.py), [test_release_gate](tests/test_release_gate.py) |
| A15 | Not knowing what happened, or what it cost | `BaseObservability.record_telemetry / record_inference`; every model result carries its cost | [test_v161](tests/test_v161.py) |
| A16 | Code that bypasses the governed path | One public entry point per class (`run`, `execute`); the `e2a.conformance` kit | [test_conformance](tests/test_conformance.py) |
| A17 | Vendor lock-in | Ports and profiles (`e2a.bindings`); every adapter passes the same contract; no vendor import in the core | [test_neutrality](tests/test_neutrality.py) |

**B. AI-specific challenges (probabilistic)**

| # | Challenge | How E2A handles it | Proof |
|---|---|---|---|
| B1 | An answer its sources do not support | `BaseRAGPipeline.evaluate_answer`; the `grounded` scorer | [test_entry_points](tests/test_entry_points.py) |
| B2 | Malformed structured output | `schema_errors` on every structured result; strict mode raises `StructuredOutputInvalid` | [test_v161](tests/test_v161.py) |
| B3 | A low-confidence answer | `BaseAgent._evaluate_output` against the minimum confidence, then `_fallback` | [test_adaptive_contracts](tests/test_adaptive_contracts.py), [test_v160](tests/test_v160.py) |
| B4 | The model refuses | A typed `ModelRefusal`: not failed, not retried, routed to the fallback | [test_v160](tests/test_v160.py) |
| B5 | Prompt injection | `FirewallStage` before any model call; classifier guardrails (`ManagedGuardrailStage`) fail closed | [test_governance_stages](tests/test_governance_stages.py), [test_v161](tests/test_v161.py) |
| B6 | Sensitive data reaching the model or the user | `_redact_sensitive` before the model (card and IBAN numbers checksum-validated); `RedactionStage` on responses | [test_governance_stages](tests/test_governance_stages.py), [test_v175](tests/test_v175.py) |
| B7 | The model reaches a tool it should not | `ReadAccess` / `ModifyAccess`, the engine's tool policy (`ToolDenied`); delegated runtimes are read-only (`MaterialToolRefused`) | [test_governance_stages](tests/test_governance_stages.py), [test_v161](tests/test_v161.py) |
| B8 | Runaway loops and cost | `TurnBudget` (`BudgetExceeded`), `TokenBudgetStage`, `SpecialistModelBudget`, a delegated turn limit | [test_adaptive_contracts](tests/test_adaptive_contracts.py), [test_agent_invocation](tests/test_agent_invocation.py) |
| B9 | The context window and repeated questions | `_manage_context_budget`; a semantic cache (`_check_semantic_cache`) | [smoke](reference/smoke_test_llm_service.py) |
| B10 | One tenant exhausting the provider's quota | Per-tenant permits; a throttle lowers the pod's share, which then recovers | [test_v161](tests/test_v161.py), [smoke](reference/smoke_test_concurrency.py) |
| B11 | Providers that behave differently | Canonical `Message` / `ModelResult`; declared capabilities (`capabilities_of`); `check_llm_service` on every adapter; failure routes | [test_v160](tests/test_v160.py), [test_v161](tests/test_v161.py) |
| B12 | Quality regressions | `e2a.evals` scorers and online evaluators; `ProjectReleaseGate` blocks the release | [test_v190](tests/test_v190.py), [test_release_gate](tests/test_release_gate.py) |

**C. Where they meet: the model proposes, deterministic code decides and confirms**

| # | Challenge | How E2A handles it | Proof |
|---|---|---|---|
| C1 | The model chooses an action | `IntentRouter`: rules suggest a route, only trusted bindings dispatch it; low confidence asks to clarify | [test_adaptive_contracts](tests/test_adaptive_contracts.py) |
| C2 | A material action without consent | `ApprovalStage` raises `ApprovalRequired` and the workflow pauses | [test_governance_stages](tests/test_governance_stages.py) |
| C3 | A stale or altered approval | `verify_approval` compares the `operation_digest` with current facts | [test_adaptive_contracts](tests/test_adaptive_contracts.py) |
| C4 | Success claimed, not proven | `BaseAgent._confirm` returns a `PhysicalOutcome` from the system of record; the model's word is not evidence | [test_async_access](tests/test_async_access.py), [smoke](reference/smoke_test_concurrency.py) |

These are tested contracts in a reference implementation with synthetic data, not a claim of production readiness; the [claim classification](#18-claim-classification) explains each evidence level.


## Install

**Install the current tag, `v1.20.0`.** The [compatibility table](#compatibility) below lists what each tag added, and every older tag stays installable if a project needs to stay on it.


    pip install "e2a-framework @ git+https://github.com/subhamviky/e2a-framework.git@v1.20.0"

Poetry: `e2a-framework = { git = "https://github.com/subhamviky/e2a-framework.git", tag = "v1.20.0" }`.
The framework is the `e2a` package (`from e2a import BaseAgent, BaseWorkflow, Steps, Step`); the release
gate is `from e2a.release import ProjectReleaseGate`; the `e2a_base` module re-exports the same names. Since v1.3 hooks use the v1.2 signature (`state, ctx, …`).

**Production adapters (e2a-adapters, since v1.4.0):** DynamoDB (v1.4.0), Firestore and Cosmos DB (v1.5.0)
implementations of the idempotency, transactional, lease and checkpoint ports; since v1.7.0 also the brokers
(SQS/SNS, Pub/Sub, Service Bus), the secret stores and the cloud profiles `aws`, `gcp`, `azure`, in [`adapters/`](adapters/README.md),
a separate distribution. Install it from the same Git tag. Its Python package version at `v1.20.0` remains `1.13.0` (`pip install "e2a-adapters[aws,gcp,azure] @ git+https://github.com/subhamviky/e2a-framework.git@v1.20.0#subdirectory=adapters"`;
pick the extras you need).
Every adapter passes the port contract kit, `e2a.port_contract`.

**Managed AI services (a separate repository):** models, embeddings, vector search, rerankers,
guardrails and agent runtimes from Anthropic, OpenAI, Google and Meta, on AWS, Azure and Google
Cloud, live in [e2a-managed-providers](https://github.com/subhamviky/e2a-managed-providers). Its
profiles extend the cloud profiles above and pass E2A's model contract (`check_llm_service`).
They are kept apart from E2A because they change at the providers' pace, while E2A stays
vendor-neutral (`tests/test_neutrality.py`).

**Java (e2a-java, since v1.2.2):** the same contracts for Java 21 in [`java/`](java/README.md) —
`e2a-core`, `e2a-cqrs`, `e2a-spring-jpa`, `e2a-test`. On the `v1.20.0` tag those Java packages remain `1.11.0`. There is no package
registry: a service's CI builds it from the tag (`mvn -f java/pom.xml install -DskipTests`).

### A first agent in one call (v1.20.0, experimental)

```python
from e2a import create_governed_agent
from e2a_simulated_llm import SimulatedLLMService

agent = create_governed_agent(
    name='invoice_review',
    instructions='Explain the difference between billed and agreed. Never post.',
    prepare=lambda state, read: {'billed': 120, 'agreed': 100, 'difference': 20},
    evaluate=lambda answer, facts: str(facts['difference']) in answer)
state = agent.run({'query': 'Why is invoice 7 higher?'}, tenant_id='t1',
                  config={'llm_service': SimulatedLLMService(default_response='Billed 20 more than agreed.')})
print(state['evaluation'], state['response']['text'])     # ACCEPTED Billed 20 more than agreed.
```

It runs offline and needs no key. `evaluate` is required: an answer that fails it is replaced by a fallback text.
For a step that changes data, subclass `BaseAgent` inside a `BaseWorkflow`.

### Choosing an execution path

| Path | Use it for |
|---|---|
| Deterministic execution | Known operations, validation and calculations. Invoke the registered capability directly when its inputs are already resolved. |
| Adaptive execution | Open questions and contextual follow-ups that need bounded, authorized evidence reads. The optional orchestration package uses standard LangChain agents and the existing E2A model and tool contracts. |
| Explicit workflow execution | Defined stages with material operations, approvals, idempotency, recovery and independent outcome verification. Use E2A `BaseWorkflow` with `Steps` and `Route`. |

LangChain agents use LangGraph internally. E2A `BaseWorkflow` has no LangGraph
dependency. Consider a custom graph only when a concrete workload outgrows the
standard agent loop and existing workflow contracts. Adaptive output can propose
an operation. A registered workflow validates the operation and owns execution.

See the [adaptive compatibility guide](docs/adaptive-compatibility.md) for
released pins, scope and lifecycle requirements. See the
[business capability declarations](docs/capability-declarations.md) for the
C1 registry and typed contract boundary.

### Managed-first decisions and abstraction restraint

Use existing services and domain controls where they meet the requirements. The [finance case study](docs/architecture-journey/05-managed-service-composition-case-study.md) compares four deployment choices, and the [abstraction review](docs/architecture-journey/06-abstraction-restraint-and-design-tradeoffs.md) identifies when to simplify.


### The configuration schema (v1.19.0)

E2A's settings and its profile format are described in one machine-readable document: [`schema/e2a-config.schema.json`](schema/e2a-config.schema.json), exported by `e2a.config_schema`.

- **The keys:** every key E2A registers, with its type, default, environment variable, group, who reads it and whether it is secret or holds an object.
- **Profiles and scopes:** the profile fields, the seams a binding may name, the shipped profiles, and the scope labels and the keys a scope may not set.
- **The rules:** what E2A refuses, what it only warns about, and the type checks it leaves to a builder.
- **Presets:** ready profiles and config dicts.
- **How it is kept honest:** [`tests/test_config_schema.py`](tests/test_config_schema.py) checks that the export is current, that every preset is accepted by the code, and that every refusal rule's example is refused by the code it names.
- **To check a file:** `python -m e2a.config_schema check profile my-profile.json` (or `check config config.json`).

### Compatibility

[Adaptive contracts and migration guide](docs/adaptive-compatibility.md) covers opt-in async access, routing, versioned history, approval evidence and turn limits.

| e2a-framework | a2c-framework | capability-oriented-dsa |
|---|---|---|
| `v1.20.0` (current; `create_governed_agent`, shared CQRS error classes, seven fixes) | The A2C release that pins it is in A2C's changelog | No DSA change |
| `v1.19.0` ([the configuration schema](#the-configuration-schema-v1190)) | No new generator. A2C keeps its own pin. | No DSA change |
| `v1.18.0` (`PagedIndex`, `build_profile_llm`. v1.15.0–v1.17.0 are in the changelog) | No new generator. A2C keeps its own pin. | No DSA change |
| `v1.14.0` (evaluated prepared responses) | `v1.8.1` | No DSA change |
| `v1.13.0` ([Firestore conversations](adapters/README.md#firestore-conversation-history)) | No new generator required | No DSA change |
| `v1.12.0` (Python conversation, routing and adaptive budget contracts) | No new generator required | No DSA change |
| `v1.11.0` (Cloud Run IAM as the identity at ingress and between services: `gcp_cloud_run`, `identity_subject_roles`, preset `google_id_token`, outbound `gcp_id_token`; ran live on Google Cloud on 25 November 2026, see the changelog) | `v1.6.x` (a generated project pins its own E2A tag) | `v0.3.x` |
| `v1.10.0` (Pub/Sub push delivery for the consumer: `PubSubPushDelivery`; ran live on Google Cloud) | `v1.6.x` | `v0.3.x` |
| `v1.9.1` (one retry rule; AI-DLC failures say whether they can be resent) | `v1.6.x` | `v0.3.x` |
| `v1.9.0` (evaluation across the framework, hub design note EV-01) | `v1.6.x` | `v0.3.x` |
| `v1.8.0` (service-to-service identity, hub design note SI-01: service callers granted tenants as roles, `require_roles`; e2a-adapters outbound workload identity for Google Cloud, AWS and Azure, exchanged for Entra; e2a-java `e2a-identity`; a `BaseException` in a workflow step no longer completes its claim) | `v1.4.0` | `v0.2.x`, `v0.3.x` |
| `v1.7.5` (egress DLP: the card-number pattern no longer matches the all-digit tail of a UUID or digits joined to a word) | `v1.4.0` | `v0.2.x`, `v0.3.x` |
| `v1.7.4` (identity at ingress: `e2a_adapters.ingress` reads the claims each cloud's platform verified — API Gateway's JWT authorizer, Google API Gateway's userinfo header, Container Apps authentication — and each cloud profile names its `identity_source`) | `v1.4.0` | `v0.2.x`, `v0.3.x` |
| `v1.7.3` (a row and its outbox records in one commit: `put_if_version(..., outbox=[records])` on DynamoDB, Firestore and Cosmos DB, with the `check_transactional_outbox` contract) | `v1.4.0` | `v0.2.x`, `v0.3.x` |
| `v1.7.2` (consumers for pushed deliveries: `IdempotentConsumer.settle()` per message, resumable handlers, `SQSLambdaBatch` for Lambda) | `v1.4.0` | `v0.2.x`, `v0.3.x` |
| `v1.7.1` (durable outbox stores on DynamoDB, Firestore and Cosmos DB, with an outbox contract; Pub/Sub SDK imported on first use; the default temperature no longer warns) | `v1.4.0` | `v0.2.x`, `v0.3.x` |
| `v1.7.0` (messaging with exactly-once effects, identity at ingress, the literal-secret rule; e2a-adapters `1.7.0`: brokers, secret stores, cloud profiles; e2a-java `1.7.0`) | `v1.4.0` | `v0.2.x`, `v0.3.x` |
| `v1.6.1` (vendor-neutral handling for managed providers: model routes, structured-output checks, scopes, telemetry and cost, adaptive admission, delegated runtimes, reranker port, classifier guardrails, pipeline and MCP checks; the neutrality test) | `v1.3.0` | `v0.2.x`, `v0.3.x` |
| `v1.6.0` (contracts for managed providers: canonical types, typed refusals, bindings and profiles, capabilities, credentials, `check_llm_service`) | `v1.3.0` | `v0.2.x`, `v0.3.x` |
| `v1.5.1` (model-call retries, provider metadata kept, rerank query; e2a-adapters and e2a-java `1.5.1`) | `v1.3.0` | `v0.2.x`, `v0.3.x` |
| `v1.5.0` (e2a-adapters `1.5.0`: Firestore and Cosmos DB; e2a-java `1.5.0`) | `v1.3.0` (runs on `v1.5.0` unchanged) | `v0.2.x`, `v0.3.x` |
| `v1.4.0` (port contract kit; e2a-adapters `1.4.0` with DynamoDB; e2a-java `1.4.0`) | `v1.3.0` (it pins E2A `v1.3.0` and runs on `v1.4.0` unchanged) | `v0.2.x`, `v0.3.x` |
| `v1.3.0` (v1.1 agent hooks and `get_endpoint` removed; e2a-java `1.3.0`) | `v1.3.0` | `v0.2.x`, `v0.3.x` |
| `v1.2.3` (v1.3 preparation; e2a-java `1.2.3`) | `v1.2.2` | `v0.2.x`, `v0.3.x` |
| `v1.2.2` (Python + e2a-java `1.2.2`) | `v1.2.1`, `v1.2.2` | `v0.2.x`, `v0.3.x` |
| `v1.2.0`, `v1.2.1` (docs) | `v1.2.0` | `v0.2.x`, `v0.3.x` |
| `v1.1.2` | `v1.1.2` | `v0.2.x` |
| `v1.1.1` | `v1.1.1` | `v0.2.0` |
| `v1.1.0` | `v1.1.0` | `v0.2.0` |

## 1. Origin — From Architectural Spikes to E2A

> **The reasoning behind this origin** is written up in the [architecture journey](docs/architecture-journey/README.md): why I asked which enterprise responsibilities survive a change of runtime, a worked example of one operation in three runtimes, and what is and is not validated.

E2A did not start as a top-down attempt to invent an Agentic AI framework.

It emerged from architectural spike work used to test whether enterprise-grade reliability and transaction-integrity patterns could survive the transition into cloud-native distributed systems and Agentic AI runtimes.

The spikes repeatedly surfaced the same responsibilities:

- Explicit contracts
- Deterministic state boundaries
- Identity and authorization
- Idempotency and concurrency control
- Failure isolation and recovery
- Reconciliation and compensation
- Observability and auditability
- Governed integration boundaries
- Explicit execution context

The implementation technologies changed substantially, but the architectural responsibilities remained recognizable.

That observation became the initial E2A hypothesis:

> **The runtime changes. Enterprise engineering invariants must be re-expressed for the new runtime rather than discarded.**

### Evolution of the framework family

```text
Enterprise Engineering Experience
             |
             v
    Architectural Spikes
             |
             v
 Cross-runtime invariant discovery
             |
             v
            E2A
             |
      +------+------+
      |             |
      v             v
     A2C           P0
      |             |
      +------+------+
             |
             v
            G2C
             |
             v
     E2A extensions/profiles
        /             \
       v               v
Deterministic CQRS    AI-DLC
        \             /
         v           v
   Completed projects: the spikes rebuilt
   by consuming the framework family
```

The spikes therefore have three roles in the history of the work:

- **Discovery spikes** helped reveal and challenge the structural continuity that led to E2A.
- **Reference runtimes** exercise and refine formal framework patterns after those patterns are defined.
- **Completed projects** close the loop: each spike was rebuilt on the released frameworks (scaffolded by the AI-DLC pipeline, domain code on the E2A contracts) and the three now run together as one Order-to-Cash landscape. Each project keeps its spike on the branch `spike/v1-original`, so the path from spike to framework to project stays visible (Section 17).

This repository uses careful evidence language throughout. Architectural feasibility, reference-runtime validation, and actual production evidence are not treated as interchangeable.

### Concurrency evolution

E2A owns concurrency by invariant rather than through a global manager: atomic idempotency claims for duplicates, conditional commits for competing writers, leases with fencing for scheduled repair, bounded admission and quota for capacity, and deadlines for cancellation. The guarantee is effectively-once material effects under at-least-once delivery, not exactly-once. These mechanisms are implemented in the reference scaffold (`reference/`) and covered by smoke tests against in-memory test doubles; they have not been validated against live provider services or production load. See [`docs/IMPLEMENTATION_PLAYBOOK.md`](docs/IMPLEMENTATION_PLAYBOOK.md) §2.19 and the reference tests for detail.

---

## 2. The Enterprise-to-Agentic Problem

Traditional systems of record operate primarily under deterministic correctness expectations:

- Explicit authorization
- Known state transitions
- Idempotency
- Concurrency control
- Transactional persistence
- Reliable event publication
- Auditability
- Recovery and reconciliation

Agentic systems introduce another correctness model:

- Probabilistic reasoning
- Retrieved context
- Model and prompt variability
- Tool selection
- Confidence and groundedness
- Iterative execution
- Token and model cost

The objective is not to force probabilistic components to become deterministic transaction processors.

The objective is to establish an explicit boundary between the two correctness models.

```text
DETERMINISTIC ENTERPRISE WORLD
identity | policy | data | transactions | audit
                    |
                    v
          +--------------------+
          |    E2A CONTROL     |
          | context            |
          | orchestration      |
          | governance         |
          | evaluation         |
          | observability      |
          +--------------------+
                    |
                    v
PROBABILISTIC AI WORLD
agents | LLMs | RAG | planning | tool selection
                    |
             proposed action
                    |
                    v
       deterministic authorization
        + execution + confirmation
                    |
                    v
            SYSTEM OF RECORD
```

**A model response or tool invocation is not automatically a successful business transaction.**

A material effect should be declared successful only after the evidence required by the business contract has been confirmed.

---

## 3. Position in the Framework Family

E2A is the runtime and governance core of a broader architecture R&D family.

| Framework / profile | Primary responsibility |
|---|---|
| **P0** | Project, platform, configuration, and engineering scaffolding |
| **G2C** | Governed contract synthesis; Generate-to-Class is the initial concrete realization |
| **E2A** | Runtime orchestration, agents, RAG, tools, policy, enterprise integration, and execution context |
| **A2C** | Policy-aware generation of code, tests, configuration, IaC, and delivery artifacts |
| **AI-DLC** | Static and runtime evaluation and assurance across the lifecycle |
| **Deterministic CQRS Profile** | Transactional commands, scalable queries, outbox, idempotency, concurrency, and compensation |

### Architectural composition

```text
BUSINESS / ARCHITECTURE INTENT
             |
             v
            P0
             |
             v
            G2C
             |
       +-----+-----+
       |           |
       v           v
      A2C         E2A
       |           |
       +-----+-----+
             |
             v
           AI-DLC

CQRS is applied where deterministic transactional
semantics require stronger guarantees.
```

Historical evolution and runtime composition are intentionally different views. E2A appeared first historically; P0 and G2C can execute earlier in a solution lifecycle.

---

## 4. Architectural Principles

### 4.1 Correct by Design

Important controls should be encoded into architecture contracts rather than repeatedly rediscovered inside individual application implementations.

Examples include:

- Lifecycle ordering
- Required execution context
- Authorization boundaries
- Idempotency
- Evaluation gates
- Tool contracts
- Observability
- Failure classification
- Deterministic confirmation of material effects

### 4.2 NFR First

Availability, latency, security, reliability, auditability, cost, AI quality, and recovery should be treated as architecture inputs with explicit enforcement points and measurable evidence.

### 4.3 One Governed Public Lifecycle Entry Point

Core framework capabilities expose a stable public lifecycle entry point that owns cross-cutting behavior and sequencing.

Domain-specific implementations specialize through bounded extension hooks instead of taking ownership of the entire lifecycle.

### 4.4 Explicit, Request-Scoped Execution Context

Execution state is propagated explicitly rather than stored implicitly on long-lived agent instances.

Representative dimensions include:

- Correlation / trace identity
- Tenant
- User or workload identity
- Idempotency context
- Policy context
- Runtime configuration
- Business context
- Failure and compensation metadata

### 4.5 Vendor-Neutral Ports, Provider Adapters

Domain and execution contracts should avoid unnecessary exposure to provider SDK semantics.

Portability therefore means **stable contracts with replaceable provider realizations**, not an assumption that AWS, Google Cloud, and Microsoft Azure services are identical.

### 4.6 Deterministic Confirmation of Physical Side Effects

Reasoning, tool selection, and transport-level success are not sufficient evidence that a material business outcome occurred.

For high-impact actions, E2A expects deterministic confirmation appropriate to the system of record and business contract.

---

## 5. Structural Isomorphism — Corresponding Responsibilities, Not Identical Technologies

One of the ideas behind E2A is **structural isomorphism**: recurring architectural responsibilities can remain aligned across code contracts, runtime control flow, and deployment topology even when technologies change.

This does **not** claim literal equivalence between technology constructs.

A declared behavior contract in a managed enterprise application framework is not literally a Python `BaseAgent`; an OData service is not literally FastAPI. The useful observation is that they can occupy comparable responsibilities in their respective runtime architectures.

| Code / architecture concept | Runtime responsibility | Typical realization |
|---|---|---|
| Public template method | Controlled lifecycle entry | API/service/workflow endpoint |
| Protected extension hook | Domain specialization | Private application/agent logic |
| Private framework mechanism | Governed platform behavior | Adapter / platform capability |
| Explicit execution context | Causality, identity, and tenancy | Trace / identity / state propagation |
| Evaluation gate | Quality / release decision | Evaluator / critic / pipeline gate |
| Compensator | Scoped recovery | Saga / workflow / reconciliation tier |

---

## 6. The 10-Layer Enterprise Mapping

The cross-runtime comparison that contributed to the framework remains useful when read as **architectural correspondence rather than technology identity**.

| Architectural Layer | Managed enterprise application framework | Spring Boot | FastAPI/Python | Agentic Runtime |
|---|---|---|---|---|
| Data model | Declarative view entity | `@Entity` / DTO | Pydantic model | Agent / workflow state |
| Interface contract | Declared behavior contract | Java interface | Protocol / ABC | Base agent/workflow contract |
| Business logic | Behavior implementation | `@Service` | Concrete service | Agent + deterministic services |
| Callable operation | Business-object action | Transactional method | Route / service operation | Tool / command |
| Quality gate | Validation (derivation rules derive values) | Aspect / validator | Middleware / decorator | Evaluator / critic gate |
| Exposure | Service Binding / OData | Controller | FastAPI route | Workflow endpoint |
| Async integration | Event framework | Kafka listener | Queue worker | Async workflow / conditional edge |
| Observability | Platform/runtime telemetry | Micrometer / Actuator | OTel / structured logging | Agent/tool/evaluation telemetry |
| Governance | Authorization / business rules | Security / policy | Policy layer | Model/tool/policy gate |
| Deployment | Platform transport | Container / Kubernetes | Cloud/container deployment | Governed cloud runtime |

→ Full reference: [`reference/mapping-tables.md`](reference/mapping-tables.md)

> The point of the mapping is architectural continuity, not literal equivalence.

**Go deeper:** the [architecture journey](docs/architecture-journey/README.md) explains which responsibilities stay invariant across runtimes and which change fundamentally ([invariants](docs/architecture-journey/01-invariants-across-runtimes.md)), what changes when the consumer is an LLM ([deterministic to probabilistic](docs/architecture-journey/02-deterministic-to-probabilistic.md)), and how the framework emerged from the spikes ([the journey](docs/architecture-journey/03-journey.md)). It uses public concepts only and makes no production claim; the [operational mapping](reference/mapping-tables.md#operational-engineering-mapping) covers background jobs, asynchronous decoupling, scheduling, capacity and recovery, with an evidence tag on every row.

---

## 7. NFR-First Development Sequence

A representative production-oriented E2A engineering sequence is:

| Phase | What gets established | Why it comes early |
|---|---|---|
| **1. Scaffold** | Repository structure, dependencies, hooks, conventions | Forces foundational decisions before feature code expands |
| **2. Infrastructure** | Reproducible compute, networking, data, messaging, secrets | Makes the execution substrate explicit |
| **3. Observability** | Structured logs, traces, metrics, SLO instrumentation | Makes behavior measurable before complexity grows |
| **4. CI/CD** | Build, test, security, and evaluation gates | Makes quality enforceable rather than review-only |
| **5. NFR controls** | Reliability, policy, security, cost, recovery | Makes production controls architectural |
| **6. Business logic** | Agents, RAG, tools, and domain flows | Builds capability on the governed foundation |

→ Full methodology: [`reference/nfr-first-sequence.md`](reference/nfr-first-sequence.md)

This is a reference methodology, not a requirement for every system. Simpler systems should remain simple.

---

## 8. Core Runtime Contracts

A normalized E2A runtime centers on a small number of controlled abstractions.

### `BaseAgent`

Representative lifecycle:

```text
run(...)
  |
  +-> validate state
  +-> enforce policy
  +-> build model/context input
  +-> invoke model through governed routing
  +-> evaluate output
  +-> execute authorized action when appropriate
  +-> confirm material side effects
  +-> record telemetry
```

The public lifecycle remains stable. Domain-specific behavior is introduced through controlled extension points.

### `BaseWorkflow`

Coordinates stateful or multi-agent execution while maintaining explicit context, workflow ownership, terminal evaluation, and failure boundaries.

### `BaseRAGPipeline`

Separates ingestion, indexing, retrieval, generation, and evaluation responsibilities while preserving authorization, tenant scope, source lineage, and freshness.

### `BaseToolService`

Provides a transport-neutral contract for governed actions. REST and MCP are transports; neither replaces authorization, schema validation, reliability controls, idempotency, or physical confirmation.

### `BaseObservability`

Standardizes traces, metrics, structured logs, SLO evidence, and AI/runtime telemetry.

### `BaseGovernanceFramework`

Provides policy enforcement across model, tool, security, cost, and execution constraints.

---

## 9. Deterministic vs Probabilistic Responsibilities

| Activity | Default character | Required control |
|---|---|---|
| Intent classification | Probabilistic | Confidence, schema, fallback |
| RAG retrieval | Mixed | Authorization, tenant scope, lineage, freshness |
| Plan generation | Probabilistic | Policy and contract validation |
| Tool recommendation | Probabilistic | Allowlist and authorization |
| System-of-record mutation | Deterministic | Idempotency, concurrency, transaction control |
| Material success declaration | Deterministic | Verified physical outcome |
| Natural-language explanation | Probabilistic | Evidence and policy constraints |

This separation is central to E2A.

---

## 10. Deterministic CQRS Profile

Agentic systems still depend on conventional distributed-systems patterns for the portions of a workflow that change material business state.

### Command path

Optimizes for correctness and controlled mutation:

- Validation and authorization
- Atomic idempotency claim
- Optimistic concurrency where appropriate
- Atomic state mutation
- Transactional outbox
- Reliable event publication
- Compensation / reconciliation

### Query path

Optimizes for scalable reads:

- Read models / replicas
- Tenant-scoped cache-aside
- Per-key single-flight where cache-stampede protection is justified
- Explicit staleness policy

### Event path

Uses durable publication and consumer-side idempotency instead of assuming exactly-once network delivery.

### Compensation path

Tracks failure scope and executes bounded compensating actions rather than globally rolling back unrelated work.

---

## 11. Financial Integrity — Correct by Design

The E2A calibration principle remains:

> **Financial-integrity controls belong at the business logic layer when domain complexity justifies them.**

Three questions help choose the correct control layer:

1. **Input mutability** — can amounts or quantities legitimately change during the process?
2. **Output ambiguity** — can the same apparent value represent different business meaning?
3. **Audit exposure** — what is the consequence of an incorrect posting?

Higher ambiguity and exposure justify stronger domain controls such as sagas, explicit idempotency, reconciliation, and ledger invariants.

Lower-risk flows may be adequately protected through simpler platform-level deduplication and infrastructure controls.

→ Decision reference: [`reference/calibration-principle.md`](reference/calibration-principle.md)

---

## 12. RAG and Knowledge Boundaries

E2A treats RAG as a controlled subsystem rather than merely a vector-search operation.

A complete knowledge lifecycle considers:

1. Source authority and classification
2. Chunk lineage
3. Tenant-scoped indexing
4. Retrieval authorization
5. Metadata and freshness
6. Grounded generation
7. Evaluation
8. Release, fallback, or escalation

The architecture should preserve enough evidence to determine what knowledge influenced an answer or action.

---

## 13. Tool Execution and MCP

Tools are enterprise integration boundaries.

Material tool paths should consider:

- Input schema validation
- Identity and authorization
- Tenant context
- Endpoint/tool allowlisting
- Credential isolation
- Timeout and retry policy
- Circuit breaking
- Idempotency where relevant
- Structured result contracts
- Physical-outcome confirmation
- Trace and audit evidence

MCP can standardize tool discovery and invocation. It does not replace these enterprise controls.

---

## 14. Failure and Recovery Model

E2A distinguishes failure classes instead of applying retries indiscriminately.

| Failure class | Representative treatment |
|---|---|
| Invalid input | Fail fast |
| Policy violation | Fail closed |
| Transient model/tool failure | Bounded retry with backoff |
| Repeated dependency failure | Circuit break |
| Low-quality model output | Repair, fallback, or escalation |
| Retrieval insufficiency | Clarify, fallback, or human review |
| Partial physical effect | Compensate or reconcile |
| Overload or saturation | Bounded wait, then typed rejection; no unbounded queue |
| Uncertain side effect (timeout after a possible commit) | Park as UNKNOWN; reconcile against the system of record; never blind retry |
| Poison asynchronous work | DLQ + operational investigation |
| Cost-budget violation | Stop, downgrade, or route |

Failure handling should preserve causal evidence and remain policy-driven.

---

## 15. Evaluation, Observability, and Cost

Agentic production systems require conventional telemetry plus AI-native evidence.

### Operational

- Request / workflow latency
- Tool latency and success
- Retry / circuit-breaker activity
- Queue depth
- Error rate
- Availability

### AI quality

- Groundedness / faithfulness
- Relevance
- Structured-output validity
- Policy compliance
- Task success

### Cost

- Input/output tokens
- Model selection
- Cost per request/workflow
- Cache hit rate
- Loop / delegation count

### Business

- Completed business outcome
- Escalation / exception rate
- Human approval or override
- Adoption and workflow completion

Exact targets should be derived from the use case rather than copied mechanically between systems.

---

## 16. Multi-Cloud Architecture

E2A separates stable architecture contracts from provider-specific realizations.

| Capability | Google Cloud | Microsoft Azure | AWS |
|---|---|---|---|
| Compute | Cloud Run / GKE | Container Apps / AKS | ECS / EKS / Lambda |
| Foundation models | Vertex AI | Azure AI Foundry / Azure OpenAI | Amazon Bedrock |
| Vector retrieval | Vertex AI Vector Search | Azure AI Search | OpenSearch Service |
| Relational state | AlloyDB / Cloud SQL | Azure Database for PostgreSQL | Aurora / RDS |
| Messaging | Pub/Sub | Service Bus / Event Grid | SQS / SNS / EventBridge |
| Cache | Memorystore | Azure Managed Redis | ElastiCache |
| Secrets | Secret Manager | Key Vault | Secrets Manager |
| Observability | Cloud Operations | Azure Monitor / Application Insights | CloudWatch / X-Ray |
| Durable workflow | Workflows | Durable Functions / Logic Apps | Step Functions |

These are **reference mappings**, not claims of semantic equivalence between provider services.

Which model family runs on which cloud, through which hosting pattern, and what each cloud adds around the model (guardrails, retrieval, runtimes, gateways) is mapped in the [models × clouds matrix](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/matrix/MODEL_CLOUD_MATRIX.md) of e2a-managed-providers. The concurrency primitives per cloud are in [Cloud Landing Zone §8.1.6](docs/CLOUD_LANDING_ZONE.md).

### Portability claim

Agent implementations that depend exclusively on supported E2A contracts can remain largely unchanged across provider adapters. Deployment configuration, infrastructure, provider capabilities, and adapter implementations can still differ.

---

## 17. From Architectural Spikes to Completed Projects

Each project started as a discovery spike and was later rebuilt by consuming the framework family. `main` is the completed project; the branch `spike/v1-original` (tag `spike-v1`) preserves the spike that informed the frameworks.

| Project | The spike explored (`spike/v1-original`) | The completed project (`main`) |
|---|---|---|
| [Financial Settlement Platform](https://github.com/subhamviky/financial-settlement-platform) | Saga, idempotency, double entry and messaging across three Java services (Spring Boot, Kafka, Redis, PostgreSQL) | One Java 21 service on the **Deterministic CQRS profile** (ledger, saga with compensation, transactional outbox, versioned event contract, ledger adjustments) and a Python **E2A agent** that audits outcomes with policy retrieval · Azure Terraform |
| [Payment Reconciliation Engine](https://github.com/subhamviky/payment-reconciliation-engine) | Serverless idempotency, asynchronous processing and DLQ on AWS, with agent routing planned | Matching on governed **DSA** operations, one DynamoDB transaction per match, an **E2A agent** that proposes and rules that decide, write-offs posted to the settlement ledger · AWS Terraform applied to a moto server in CI |
| [Order-to-Cash Agentic AI](https://github.com/subhamviky/order-to-cash-agentic-ai) | A multi-agent design using Steps and Route with policy-as-code | Five **E2A agents** in one `BaseWorkflow`, governed tools with typed outcomes against the two other projects, hybrid RAG, MCP, human approval, an **AI-DLC release gate** · GCP Terraform · the `landscape-demo` that runs all three together |
| [Enterprise Finance GenAI Assistant](https://github.com/subhamviky/enterprise-finance-genai-assistant) | No spike: built on the frameworks from the start | Scaffolded by `aidlc-build`, then a governed assistant over the other three: intent by rules, tools with typed outcomes, per-tenant policy, human approval that survives a restart, a release gate; deployed with the three services to a real Google Cloud project and evaluated with live models |

The first three were scaffolded by the AI-DLC pipeline (P0 + G2C + A2C) from one request file per service; the untouched scaffolds are kept on their `aidlc/*` branches. Building them, and the assistant, fed fixes back into the generators; A2C's README lists [each service, its scaffold branch and the changelog entries that name it](https://github.com/subhamviky/a2c-framework#used-to-build-the-finance-portfolio-and-what-each-build-changed). Changes made after the build, by a person, `aidlc-change` or a managed coding agent such as Claude Code, Codex or the Copilot coding agent, pass A2C's `aidlc-verify` gate (A2C v1.10.0; [AI-DLC design, Section 5.8](docs/design/aidlc/E2A_AIDLC_DESIGN.md); [playbook](docs/AIDLC_IMPLEMENTATION_PLAYBOOK.md#changes-after-the-build-the-aidlc-verify-gate)).

| Library | Stack | Patterns |
|---|---|---|
| [Capability-Oriented DSA](https://github.com/subhamviky/capability-oriented-dsa) | Python (no runtime dependencies) | Single governed entry point, declared operations, ordered configuration, request-scoped identifiers at small scale; replay protection for sequential retries only. Used by the reconciliation engine (matching) and the O2C assistant (re-ranking). |

> **Evidence discipline:** These projects are architecture R&D and reference implementations on synthetic data. Their CI verifies tests, contracts, Terraform plans (and, for the reconciliation engine, an apply against a local AWS emulator) and a cross-project demo, on a simulated model. The Google Cloud landscape (settlement, reconciliation, order-to-cash and the finance assistant built on E2A) was also deployed to a real Google Cloud project and exercised with a live Gemini model, recovery drills and multi-trial model evaluations on 25 November 2026 and after; that is architectural validation on non-production workloads. None of it is commercial production experience, real customer adoption or sustained AI operations, and none of it should be described as production validation.

---

## 18. Claim Classification

Repository documentation uses the following vocabulary deliberately:

| Classification | Meaning |
|---|---|
| **Framework invariant** | Architectural rule E2A intends to enforce |
| **Implemented capability** | Present in concrete code |
| **Architectural spike** | Experiment used to discover or challenge a hypothesis |
| **Reference runtime** | Implementation used to exercise formal framework patterns |
| **Completed project** | A spike rebuilt by consuming the released frameworks, verified in CI |
| **Recommended production pattern** | Guidance requiring contextual validation |
| **Directional design** | Extension or hypothesis under architectural exploration |

This keeps architectural intent, implementation evidence, and future direction separate.

### Evidence categories

Separately from the classifications above, the architecture journey documents distinguish four kinds of evidence, and no claim should be stronger than its category:

| Evidence | Meaning |
|---|---|
| Professional production experience | Engineering responsibilities actually handled in commercial enterprise environments (stated at profile level, not documented here) |
| Transferable architectural reasoning | First-principles correspondence between established and newer mechanisms |
| Independent implementation validation | Code, automated tests, synthetic workloads, cloud deployment and live-model evaluation in these repositories |
| Unvalidated production characteristics | Commercial cloud scale, real customer adoption and sustained AI production operation: not claimed |

---

## 19. Why Not Simpler?

E2A is intentionally not the answer to every AI problem.

Before introducing framework machinery, ask:

1. Does the use case actually require probabilistic reasoning?
2. Does the workflow interact with enterprise data, tools, or systems of record?
3. Is the action material, regulated, or difficult to reverse?
4. Will multiple domains reuse the same controls?
5. Can a managed cloud capability satisfy the requirement directly?

If those answers do not justify additional infrastructure or abstractions, prefer the simpler system.

---

## 20. Full Framework Document & Reference Material

- 📄 [Design documents](docs/design/README.md) — HLD and LLD for the core, CQRS, AI-DLC and the family system, each as Markdown and PDF ([core design PDF](docs/design/core/E2A_Framework_Design_Document.pdf))
- [`reference/mapping-tables.md`](reference/mapping-tables.md) — cross-runtime architectural mapping
- [`docs/architecture-journey/`](docs/architecture-journey/README.md) — the reasoning behind the mappings, including [production engineering transferability](docs/architecture-journey/04-production-engineering-transferability.md)
- [`reference/nfr-first-sequence.md`](reference/nfr-first-sequence.md) — NFR-first engineering sequence
- [`reference/calibration-principle.md`](reference/calibration-principle.md) — financial-integrity calibration

---

## 21. Design Summary

```text
ONE GOVERNED ENTRY POINT
          |
          v
VALIDATE IDENTITY + STATE + POLICY
          |
          v
PROPAGATE EXPLICIT EXECUTION CONTEXT
          |
          v
REASON / RETRIEVE / PLAN
          |
          v
EVALUATE BEFORE TRUST
          |
          v
AUTHORIZE TOOL OR COMMAND
          |
          v
EXECUTE THROUGH CONTROLLED ADAPTER
          |
          v
CONFIRM PHYSICAL OUTCOME
          |
          v
TRACE + AUDIT + MEASURE BUSINESS RESULT
```

> **Same enterprise principles. Different runtime. Explicit boundaries. Measurable outcomes.**

---

## Engineering constitution

[`docs/constitution.md`](docs/constitution.md) indexes the principles every E2A-based application inherits (governed lifecycle, evidence before release, explicit request context, ports over providers, deterministic confirmation, idempotent effects, reconciliation of unknown outcomes, authorization outside the model, verified identity). Each principle points to the mechanism that enforces it and the tests that exercise it, and `tests/test_constitution.py` fails if a link goes stale. Two candidate principles are listed as not adopted because nothing enforces them yet.

## Agent skills

Eight advisory, read-only [agent skills](skills/README.md) turn the design rules in this repository into reusable procedures: governed agents, replay-safe execution, the base-class contract, config-driven behaviour, ports and adapters, enterprise-to-cloud mapping, the NFR-first sequence, and release gates and evidence. They approve nothing and call no live system. An initial activation check (two runs per prompt, one host and model) is recorded in [skills/EVALUATION.md](skills/EVALUATION.md); the quality of their advice is not validated. The rules themselves are enforced by the framework's conformance kit and tests, not by the skills.

## Author

**Subham Gupta**

Architecture R&D focused on enterprise distributed systems, cloud-native modernization, governed Agentic AI, developer platforms, and production-oriented AI engineering.

---

## Trademarks and ecosystem note

All trademarks, service marks, and logos referenced in architecture examples are the property of their respective owners. References to AWS, Google Cloud, Microsoft Azure, Meta, LangGraph, and other technologies are for educational and architectural purposes and do not imply endorsement.

<!-- design-docs:begin -->
## Design documents

Each design document is Markdown here, with a PDF copy to view or download where one exists.

| Document | Read | PDF |
|---|---|---|
| E2A framework: agentic core (HLD and LLD) | [Markdown](docs/design/core/E2A_FRAMEWORK_DESIGN.md) | [View](docs/design/core/E2A_Framework_Design_Document.pdf) · [Download](https://github.com/subhamviky/e2a-framework/raw/main/docs/design/core/E2A_Framework_Design_Document.pdf) |
| Deterministic CQRS profile | [Markdown](docs/design/cqrs/E2A_CQRS_DESIGN.md) | [View](docs/design/cqrs/E2A_CQRS_Design_Document.pdf) · [Download](https://github.com/subhamviky/e2a-framework/raw/main/docs/design/cqrs/E2A_CQRS_Design_Document.pdf) |
| AI-DLC profile (AI-assisted SDLC) | [Markdown](docs/design/aidlc/E2A_AIDLC_DESIGN.md) | [View](docs/design/aidlc/E2A_AIDLC_Design_Document.pdf) · [Download](https://github.com/subhamviky/e2a-framework/raw/main/docs/design/aidlc/E2A_AIDLC_Design_Document.pdf) |
| Framework family system design | [Markdown](docs/design/system/E2A_FAMILY_SYSTEM_DESIGN.md) | [View](docs/design/system/E2A_Family_System_Design_Document.pdf) · [Download](https://github.com/subhamviky/e2a-framework/raw/main/docs/design/system/E2A_Family_System_Design_Document.pdf) |
| **Reference:** Master abstraction reference | — | [View](docs/E2A_Master_Abstraction_Reference.pdf) · [Download](https://github.com/subhamviky/e2a-framework/raw/main/docs/E2A_Master_Abstraction_Reference.pdf) |
| **Records:** Engineering records (ADRs, security, operations) | [Folder](docs/engineering/) | [View](docs/engineering/E2A_Framework_Engineering_Records.pdf) · [Download](https://github.com/subhamviky/e2a-framework/raw/main/docs/engineering/E2A_Framework_Engineering_Records.pdf) |

Every design document across the portfolio, in one table: [design document index](https://github.com/subhamviky/subhamviky/blob/main/DESIGN_DOCUMENTS.md).
<!-- design-docs:end -->
