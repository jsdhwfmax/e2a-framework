# Customer architecture case study — Finance exception resolution on managed AI infrastructure

**Recommendation.** Keep routine freight discrepancies in a deterministic queue. Add managed AI for investigators who need to reconcile ambiguous evidence across systems. Reuse the customer's finance service for approval and posting wherever it already enforces the required controls. Add a domain service only for a control that discovery shows is missing. E2A is an independent reference implementation that illustrates those controls and is optional in this design.

**Illustrative scenario.** A carrier invoice differs from the agreed freight settlement. An investigator needs the contractual rate, shipment evidence, invoice lines and ledger state. A finance approver can review an exact adjustment under policy. An operations user reconciles ambiguous outcomes. Assume the invoice, shipment, settlement and ledger systems have authorized read APIs. Confirm which service owns each fact and whether the ledger accepts a durable operation key before choosing the write design. This case is conceptual. The linked finance reference investigates payment mismatches on synthetic data and has separate Google Cloud evidence.

## Requirements and invariants

- **Investigate.** Resolve authoritative records, classify known discrepancy types deterministically, cite evidence in explanations and present a typed proposal with amount, currency, source versions and business key.
- **Decide and act.** Recheck entitlement and evidence, require independent approval where policy requires it, write conditionally, confirm through independent readback and record the decision and outcome. Replay resolves the prior state before attempting another effect.
- **Operate.** Require tenant isolation, scoped credentials and evidence minimization. Agree on latency and inference budgets, availability, failure isolation, bounded retry ownership, traceability, audit retention, evaluation, and an operations runbook for rollback or reconciliation.
- **Preserve domain invariants.** Only authorized commands may write. One business operation must not create duplicate postings. Detect inconsistent invoice, order and settlement state. Bind approval to the exact proposed action and authoritative revision. Confirm ledger success from the ledger. These are illustrative customer requirements and require validation against the customer's controls.

## Options and decision

| Option | Coverage and gaps | Trade-offs and operational owner | Decision |
|---|---|---|---|
| A. Deterministic queue and APIs | Covers known fee, rounding and quantity mismatches, approval and posting. Analysts investigate unfamiliar evidence manually. | Simplest security review and portability. Finance owns integration and operations. Cost is rules upkeep and analyst effort. | Use for known exceptions and retain as the fallback. |
| B. Managed-first agent and existing finance APIs | Managed services cover agent hosting, access to evidence and tracing. Existing finance APIs may already cover approval and posting. Authority must remain with those APIs. | Cloud operations owns agent configuration and monitoring. Adoption depends on IAM, provider contracts, region and data controls. Main costs are calls, runtime, retrieval and telemetry. | Use without E2A where existing APIs meet the invariants. |
| C. Managed services plus a domain extension | Adds only missing controls, such as binding a proposed change to a ledger revision and reconciling an ambiguous post. | Finance owns the extension and its on-call burden. Managed services retain runtime operations. Port only seams with a demonstrated migration or testing need. | Illustrative target for ambiguous investigations with a verified transaction-control gap. |
| D. Fully custom runtime | Can express bespoke isolation or execution semantics. The team would own their implementation, testing and incident response. | Highest engineering and maintenance exposure. Portability still depends on interfaces and operational discipline. | Defer until a measured requirement rules out both managed operation and a standard framework. |

**Simplest viable implementation without E2A.** Use a rules-driven exception queue, existing ERP approval and a ledger API with conditional writes and readback. Add one managed read-only investigation entry point if analysts need it. A plain command handler or an existing workflow service can close any validated posting gap.

### Decision gate between B and C

Agree with the finance and ledger owners on the recovery time objective, the maximum replay window and the authoritative status lookup before testing option B. Use synthetic records and inspect durable ledger entries and audit events alongside API responses.

| Required invariant | Acceptance test against existing finance APIs | Pass criterion |
|---|---|---|
| Approval binds to the exact action and revision | Approve an adjustment, then change its amount, currency or authoritative revision before submission. Separately, have the requester attempt to approve their own proposal. | Zero postings in each negative case. The service records the refusal, and a changed proposal requires a new approval. |
| Replay causes at most one posting | Send the same approved business operation concurrently, restart the caller and replay it after the transport deduplication window but within the agreed business replay window. | Exactly one durable ledger entry for a successful operation. All later submissions resolve to the original posting or a pending status under the same business key. |
| Recovery distinguishes confirmed from unknown | Drop the response after a known ledger commit and temporarily make status lookup unavailable. Restore lookup and reconcile by the original business key. | No success reported while proof is unavailable, no second posting, and authoritative status recovered within the agreed recovery objective measured from the ambiguous response. |

Choose **B** when the existing API contracts support these controls and every applicable check passes. Open a **C** proposal only when a missing contract or failed test is tied to a named invariant and the existing system cannot close the gap through configuration. For example, if the ledger supports conditional writes and durable lookup but approvals cannot bind to an exact revision, add a revision-bound approval step and rerun the suite. If the ledger provides neither durable duplicate prevention nor authoritative lookup, keep the posting path manual until its owner can close that gap. Record the failed check, responsible owner and evidence needed before enabling writes.

## Managed capability boundaries

**Documented capabilities.** The matrix cites official product documentation checked on **17 December 2026**. These sources establish the individual capabilities described by the providers. The combined AWS integration is **illustrative and unvalidated**. Verify availability, quotas and end-to-end controls in the target environment before presenting the architecture as validated. The evidence section links separately to offline tests and a synthetic Google Cloud run for the existing finance reference.

| Concern | Managed or standard capability | Customer-owned responsibility | E2A contribution if justified | Decision and evidence |
|---|---|---|---|---|
| Inference and model selection | [Bedrock inference](https://docs.aws.amazon.com/bedrock/latest/userguide/inference.html) | Select and evaluate models for authorized evidence and task quality. | Reuse admission and typed outcomes across proven consumer needs. | Use managed inference. Evaluate a representative dataset. |
| Agent loop | [Standard LangChain agents](https://docs.langchain.com/oss/python/langchain/agents), hosted where appropriate in [AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agents-tools-runtime.html) | Bound read-only investigation and own failure handling. | Optional governed model and read integration. | Use standard agent execution. A custom graph needs an additional execution requirement. |
| Hosting and sessions | [AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agents-tools-runtime.html) provides session isolation. | Scope records and retention to verified tenant and participant. | Conversation contracts where the app needs explicit access and versioning. | Verify isolation across the entire data path. |
| Identity and policy | [AgentCore Identity](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/identity.html) manages credentials. [Policy](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy.html) controls interactions through Gateway. | Verify request identity and enforce live business entitlements at domain APIs. | Reuse request context where several services need it. | Compose identity, gateway and domain checks. |
| Tools | [AgentCore Gateway](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway.html) exposes tools through MCP. | Grant specific read operations, validate arguments and keep write tools off the evidence loop. | Use typed capability resolution if multiple implementations share a business contract. | Use direct APIs when discovery and protocol interoperability add little. |
| Retrieval | [Bedrock Knowledge Bases](https://docs.aws.amazon.com/bedrock/latest/userguide/knowledge-base.html) supports retrieval and grounding. | Preserve record entitlements, provenance, versions and freshness. | Adapt to the retrieval port only when the consumer needs that seam. | Use managed retrieval for suitable policy documents and authoritative APIs for transaction facts. |
| Guardrails | [Bedrock Guardrails](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails.html) includes prompt-attack filtering. | Treat retrieved text as untrusted, redact and validate outputs, and enforce tool grants independently. | Reuse evaluated output and scoped reads. | Test malicious records and leakage with synthetic fixtures. |
| Observability and evaluation | [AgentCore Observability](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability.html) and [Evaluations](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/evaluations.html) provide tracing, monitoring and evaluation options. | Define grounded answer criteria and correlate traces with approvals, postings and audit retention. | Reuse correlation IDs and typed decisions where useful. | Adopt managed telemetry and domain-specific outcome evaluation. |
| Idempotency and concurrency | [DynamoDB transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html) support conditional writes and bounded request-token idempotency. | Define a durable business operation key and enforce revision checks near the ledger. | Use a port if multiple backends must preserve the claim contract. | Prefer the system of record's native constraints. Test replay beyond transport token windows. |
| Four-eyes approval | A [Step Functions callback](https://docs.aws.amazon.com/step-functions/latest/dg/connect-to-resource.html) can wait for an external decision. | Enforce different requester and approver, bind approval to the proposal and revalidate before committing. | Reuse approval checkpoint patterns if the existing finance workflow lacks them. | Use existing ERP approval when adequate. Validate callbacks and decision expiry. |
| Outbox, recovery and confirmation | Native transactions can persist a local outbox when the records share transactional storage. | Reconcile cross-system effects, preserve event identity and read back the ledger outcome. | Reuse typed committed, unknown and recovery outcomes. | Verify the ledger contract and recovery procedure. |
| Cost and runbooks | [AgentCore service quotas](https://docs.aws.amazon.com/general/latest/gr/bedrock_agentcore.html) plus managed monitoring. | Set per-turn budgets, escalation thresholds, retry ownership and outage playbooks. | Reuse bounded execution where multiple hosts require it. | Measure before choosing capacity. The example makes no cost or latency claim. |

## Illustrative architecture

```mermaid
flowchart LR
    U[Finance user] --> I[Enterprise identity]
    I --> A[Managed agent runtime]
    A --> M[Managed model]
    A --> G[Read-only tool gateway]
    G --> R[Invoice, shipment and settlement reads]
    R --> L[Authoritative finance records]
    A --> P[Display proposed adjustment]
    U --> C[Authorized finance command]
    P -. Reviewed proposal .-> C
    C --> H[Domain approval]
    H --> W[Deterministic posting service]
    W --> L
    W --> Q[Outcome readback and reconciliation]
    Q --> L
    H --> E[Domain audit]
    Q --> E
```

```mermaid
sequenceDiagram
    actor Analyst
    participant Agent as Read-only agent
    participant Evidence as Authorized reads
    participant Finance as Deterministic finance service
    actor Approver
    participant Ledger
    Analyst->>Agent: Investigate discrepancy
    Agent->>Evidence: Retrieve scoped current evidence
    Evidence-->>Agent: Records and versions
    Agent-->>Analyst: Explain and propose
    Analyst->>Finance: Submit exact proposed adjustment
    Finance->>Finance: Validate entitlement, facts and version
    opt Policy requires independent approval
        Finance->>Approver: Review revision-bound proposal
        Approver-->>Finance: Record decision
    end
    Finance->>Finance: Revalidate and claim business operation key
    alt Approved new operation
        Finance->>Ledger: Conditional commit
        Finance->>Ledger: Independent readback
        Ledger-->>Finance: Posting record or unresolved outcome
    else Existing claim or ambiguous prior result
        Finance->>Ledger: Query authoritative status by key
        Ledger-->>Finance: Prior outcome or reconciliation required
    else Unauthorized, stale or rejected
        Finance->>Finance: Audit refusal
    end
    Finance-->>Analyst: Typed outcome and audit reference
```

### Approval and posting outcomes

Approval acceptance records permission for the exact proposal. It leaves the posting at `PENDING` until authoritative evidence is available.

- `PENDING → COMMITTED` when independent ledger readback confirms the posting under the original business operation key.
- `PENDING → UNKNOWN → RECONCILED` when the response is lost or the ledger cannot be queried. For example, the ledger applies the command and the network drops the reply. Return `UNKNOWN`, retain the original key and audit trail, and query by that key as soon as the ledger is available. Keep the outcome unknown if the lookup is unavailable or inconclusive. Escalate when the recovery objective is missed. Avoid issuing a fresh posting while the prior effect is unresolved.
- `RECONCILED` records an authoritative conclusion and its evidence. It can resolve to a confirmed posting or definitive proof that no posting occurred. In the latter case, any later execution requires live revalidation and the original operation key under the ledger's replay contract.

## Decision record and evidence

**Status and consequences.** Proposed for this synthetic scenario. Prioritize existing domain ownership, auditable decision boundaries and a small operating footprint. Use A for known exceptions and evaluate B before adding C. D adds unjustified ownership given these assumptions. Exclude model-authorized writes and cross-cloud portability as a default requirement. Revisit if managed or ERP capabilities close the gap, a control becomes redundant, measured cost or throughput crosses agreed thresholds, domain requirements change, or security review rejects the access design.

- **Implemented and CI/offline tested.** The finance reference documents policy checks, approval and confirmation. Its simulated evaluation tests wiring, with separate evidence for cloud execution. [Solution overview](https://github.com/subhamviky/enterprise-finance-genai-assistant/blob/main/docs/engineering/product/solution-overview.md) · [Approval recovery](https://github.com/subhamviky/enterprise-finance-genai-assistant/blob/main/genai-assistant-service/tests/test_approval_recovery.py) · [Evaluation report](https://github.com/subhamviky/enterprise-finance-genai-assistant/blob/main/docs/EVALUATION_REPORT.md)
- **Implemented and CI/offline tested.** E2A provides workflow steps, port conformance and adaptive guidance. [Workflow tests](../../tests/test_workflow_steps.py) · [Port contracts](../../reference/e2a/port_contract.py) · [Adaptive compatibility](../adaptive-compatibility.md)
- **Emulator, offline and cloud evidence varies by binding.** The provider repository records one live Gemini profile on synthetic data and offline replay for other model profiles. Treat cloud infrastructure validation separately from model execution. [Provider design](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/README.md) · [Bedrock/Claude design](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/anthropic/CLAUDE_ON_AMAZON_BEDROCK_DESIGN.md) · [Evidence limits](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/CHALLENGES.md)
- **Cloud validated on synthetic data.** The finance evaluation includes a Google Cloud run. The AWS architecture above remains **illustrative** and its end-to-end deployment, performance and costs are **unvalidated**. The reuse inventory measures code and artifact counts. Productivity gains lack a comparison baseline. [Evaluation report](https://github.com/subhamviky/enterprise-finance-genai-assistant/blob/main/docs/EVALUATION_REPORT.md) · [Reuse inventory](https://github.com/subhamviky/enterprise-finance-genai-assistant/blob/main/docs/engineering/product/platform-leverage.md)

## Customer explanation

Start with the invoice discrepancies analysts already know how to resolve. Automate those through your existing rules and approvals. For harder cases, pilot a managed assistant that gathers permitted evidence and shows its sources. Finance still owns the decision and posting. Before enabling any adjustment, verify that approvals bind to the exact proposal, that a retry cannot duplicate its posting, and that finance can check the ledger after an interrupted request. Start read-only on synthetic cases, replay failures, then enable narrowly scoped commands after security and operations review. Your team can use its existing workflow engine and ERP controls. E2A is one source of reference patterns.

**What I would leave out.** A bespoke agent runtime, speculative cross-cloud adapters, and new workflow machinery when the existing ERP approval and posting controls cover the case.
