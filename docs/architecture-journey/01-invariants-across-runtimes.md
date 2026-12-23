# 1. Invariants across runtimes

> **Claim.** Each runtime generation changes *who provides* an architectural responsibility and *what can go wrong* with it. It does not remove the responsibility. This document lists the responsibilities that E2A treats as invariants, how each runtime provides them, what changes fundamentally, and where the correspondence stops.

Read it with the caveat from the E2A README: this is **architectural correspondence, not technology identity**.

## 1. The mapping, with the two columns that matter

The first four columns say where a responsibility lives. The last two are the point of the document.

| Responsibility | Managed enterprise application stack (public concepts) | Cloud-native service | Agentic runtime (E2A) | What stays invariant | What changes fundamentally |
|---|---|---|---|---|---|
| Domain data and ownership | Declarative view entity; managed business object | Entity or DTO within a bounded context | Typed state and records behind a port | One owner for each fact; callers do not reach into storage | Ownership is no longer enforced by one runtime: you draw and defend the boundary yourself |
| Contract of an operation | Declared behavior contract; business-object node and action definition | Interface, OpenAPI or JSON Schema | `Base*` classes, tool contracts, port contract kit | The operation's inputs, outputs and failures are declared before they are implemented | The contract must also be machine-readable to a model, and versioned across independently deployed services |
| Callable operation | Business-object action | Command handler, transactional method | Governed tool or command | A mutation is an explicit, named, checkable operation | The caller may be a model that chose the operation; selection is no longer deterministic |
| Rules that gate a change | Validation | Domain validation, policy | Deterministic action gate, governance stages | Invalid state is refused before it is saved | The input may be adversarial text, and the check runs outside the model |
| Derived state | Determination | Domain logic, event handler | Workflow state transition | Derived values come from rules, not from the caller | Derivation can be asynchronous and eventually consistent across services |
| Transaction handling | Interaction phase and save phase, one commit (a deferred update task) | Database transaction, outbox, saga | Claim, then act, then confirm with typed outcomes | Either the state change is recorded or it is not, and a retry cannot post twice | There is no single commit across services: consistency becomes an explicit protocol |
| Authorization | Authorization objects, access control | Service identity, scopes, tenant | Identity at ingress, per-tenant policy | Every request carries who is asking and what they may do | Identity must be carried across service and model hops, and agents act on behalf of a person |
| Extension and reuse | Class interfaces, abstract classes, enhancement points | Ports and adapters, abstract services | Template-method `Base*` classes with protected hooks | A framework fixes the lifecycle; the application fills in the domain parts | The framework must be checkable (conformance) because nothing forces a subclass to behave |
| Observability and audit | Application log, change documents | Logs, metrics, traces | Correlation id, structured answer log, SLOs | After the fact, you can tell who did what and why | The trail must cross process boundaries and include model inputs and outputs |
| Deployment and change | Transport | Container image, Terraform, CI | Generated delivery workflow, canary and rollback | A change reaches production the same reviewed way every time | Rollback is now per service and per revision, and must be automatic |

## 2. One operation, three runtimes: posting a write-off

The table is abstract. Here is one operation followed through three runtimes: **post a write-off for a short-paid settlement**. The first stage is an illustrative sketch of a generic managed business-object framework, built from publicly documented concepts; it is not a description of any real product or system. The second and third stages are code in this portfolio.

### Stage A: a managed business object (illustrative)

A business object owns the settlement and its adjustments. The operation is an *action*; a *validation* refuses it if the settlement is not completed or the limit would be exceeded; a *determination* derives the debit and credit accounts. The interaction phase collects the change in a transactional buffer and the save phase writes everything in one commit. The runtime provides the lock, the commit, the rollback and the call order. Whoever invokes the action is a user or a program inside the same runtime and already authenticated by it.

### Stage B: a Spring Boot service ([`PostAdjustmentCommandService`](https://github.com/subhamviky/financial-settlement-platform/blob/main/settlement-service/src/main/java/com/subhamviky/settlement/adjustment/PostAdjustmentCommandService.java))

The same rules exist, written by hand and enforced by the service itself: only a completed settlement of the caller's tenant, write-offs summing to at most the limit, refunds to at most the settled amount. The settlement row is locked with a forced version increment, so two concurrent adjustments cannot both pass the limit check (one gets a 409). The adjustment, its two ledger entries and the outbox event commit in **one local database transaction**; a rule violation throws, the transaction rolls back and the caller gets a 422. The source says it plainly: *the rules are this service's own, whatever the caller already checked*. The caller can now be another service, a retry, or a replay, so the command also carries an `Idempotency-Key` and a repeat with the same key returns the first result instead of posting again.

### Stage C: an agent-invoked tool ([assistant](https://github.com/subhamviky/enterprise-finance-genai-assistant), [reconciliation client](https://github.com/subhamviky/payment-reconciliation-engine/blob/main/reconciliation-service/src/reconciliation_service/services/ledger_client.py))

An agent proposes the write-off. A deterministic policy checks the proposal against the tenant's limit, and a person approves it. Only then does a governed tool call the settlement service with the key. The tool does not assume success. It returns one of three typed outcomes: `POSTED` (a 201), `REFUSED` (the service said no, with its reason), or `PENDING` (a timeout or a 5xx after bounded retries, so the result is unknown). The approval is stored on shared state, so it survives a restart and a decision is final once taken; an approval nobody answers expires and posts nothing.

### What changes between the stages

| | A: managed object | B: service | C: agent tool |
|---|---|---|---|
| **State ownership** | The object and its runtime, one owner | The settlement service owns the ledger; reconciliation and the assistant hold only references | The same, plus pending approvals owned by the assistant's own store |
| **Where validation runs** | Once, inside the save | In the owner, always, even if the caller checked | Twice on purpose: the policy gate refuses early and the owner refuses again. The caller's check is a courtesy, the owner's is the guarantee |
| **Orchestration** | The runtime's call order | One command handler | A workflow with a paused step for the approval and typed steps, resumable after a restart |
| **Atomicity** | One commit | One local transaction (inside the service only) | None across services: the claim, the key and the typed outcome stand in for it |
| **Recovery** | Roll back the commit | Roll back the transaction | Replay with the same key; on `PENDING`, reconcile against the ledger before doing anything else |
| **Who is asking** | An authenticated user in the same runtime | A service identity plus a tenant header | A person on whose behalf an agent acts, carried across hops, with the model never deciding permission |

The first-principles point: the *responsibilities* in the left column (one owner, rules before the change, one effect per request, a recoverable record) are the same in all three. What moves is who enforces them and where the boundary of "one commit" now ends.

## 3. Where the correspondence stops

These are the places a naive translation goes wrong. Each is a design decision in E2A.

1. **A business object is not a service boundary.** A managed business object groups nodes that are saved together under one commit. A cloud-native service boundary is set by deployment, ownership and failure isolation. The two often differ. E2A does not derive services from objects.
2. **A determination is not an event.** A determination runs inside the same save, so it either happens with the change or not at all. An event handler runs later, can run twice, and can fail on its own. Moving derived state to events means choosing idempotency and replay rules that the original did not need. That is why E2A's consumer is an idempotent, resumable consumer (`IdempotentConsumer`) and not a listener.
3. **A validation is not a model check.** A validation refuses a state change using rules. Asking a model whether a change is safe is a different, probabilistic activity. E2A keeps the validation deterministic and lets the model only propose (see document 2).
4. **One commit becomes a protocol.** The managed stack gives one commit for a business object. Across services there is none, so atomicity is rebuilt from a durable claim (so a retry does not repeat), a transactional outbox (so the intent to publish is stored with the state change, and a relay publishes it at least once) and compensation or reconciliation (so a half-finished sequence can be undone or reconciled). These are patterns to apply with care, not features that come with the platform.
5. **The framework no longer enforces the lifecycle.** A managed runtime calls your code at fixed points. A library is called by your code, so a subclass can bypass it. E2A answers with strict conformance checks (R1 to R3) that fail a build, and with generated contract tests for the retry and idempotency behaviour (A2C ADR 0009).

## 4. The invariants, with the evidence

Each row names an invariant, the E2A piece that carries it, a test or run that exercises it, and what the evidence does not show. All of it runs on synthetic data.

| Invariant | Carried by (E2A) | Exercised by | Not shown |
|---|---|---|---|
| A replayed or concurrent request has one effect | `BaseIdempotencyStore` claims (and the generated `run_idempotent` helper) | [assistant `test_approval_recovery.py`](https://github.com/subhamviky/enterprise-finance-genai-assistant/blob/main/genai-assistant-service/tests/test_approval_recovery.py) (restart, two instances deciding at once, approvals that expire); [reconciliation `test_line_claims.py`](https://github.com/subhamviky/payment-reconciliation-engine/blob/main/reconciliation-service/tests/test_line_claims.py) (a line matched just before a crash is not matched twice); settlement's crashed-request replay test | Behaviour under a real broker's redelivery storm at scale |
| A retry never repeats non-idempotent work | `call_with_resilience(idempotent=...)` and `is_retryable` (A2C v1.7.0) | Generated `tests/test_nfr_contract.py` in every generated Python service | Java services have no generated suite yet |
| The intent to publish an event is stored atomically with the state change | Transactional outbox (the record is written in the same transaction or atomic write) | Settlement outbox tests and the adjustment flow tests (adjustment, ledger entries and outbox event commit together); the O2C order-event tests | That the event is *delivered*: see the next row |
| The stored event is eventually published, at least once | `OutboxRelay` and `BrokerOutboxSweeper`, with idempotent consumers (`IdempotentConsumer`) | Settlement `CloudRunOutboxTests`, the O2C order-event and recovery tests; the settlement relay's start-up race, found as a flaky test and fixed | Exactly-once delivery. Publication needs a running relay, retries and monitoring; a stopped relay delays events rather than losing them |
| A rule refuses a bad change before any mutation | Governance stages; deterministic policy | [assistant `test_safety.py`](https://github.com/subhamviky/enterprise-finance-genai-assistant/blob/main/genai-assistant-service/tests/test_safety.py): injected text is refused or never acts, a proposal above the limit is never offered, invented identifiers are dropped | A determined human attacker; the tests are a regression net, not a proof |
| Inside one service a failed change leaves nothing half-posted; across services a failed call leaves a recorded, recoverable state | Local transaction in the owner; claims, typed outcomes (`PENDING`), replay with the same key, and reconciliation across services | The failure matrix in CI, and the real-cloud drills (ledger VM stopped, Pub/Sub paused, a deliberately broken release) with measured recovery in the [platform-leverage document](https://github.com/subhamviky/enterprise-finance-genai-assistant/blob/main/docs/engineering/product/platform-leverage.md) | Global atomic rollback across services, which does not exist: a sequence can be left partly done until it is replayed, compensated or reconciled. Each drill is a single run, not a distribution |
| Who did what is recoverable | Correlation id; identity at ingress; change records | Trace checks and the engineering records (post-incident reviews, ADRs) | Tamper-evident audit storage |

## 5. The operational side

The table above is application-level. Background jobs, asynchronous decoupling, work partitioning, capacity, concurrency control, scheduling and delivery are compared in the [operational mapping](../../reference/mapping-tables.md#operational-engineering-mapping), with the reasoning in [document 4](04-production-engineering-transferability.md).

## 6. How to use this when reading the code

- Start from a responsibility in the table, find the `Base*` class that carries it, then open the test named in section 4.
- When a mapping surprises you, section 3 usually explains why the code is shaped the way it is.
- When a claim sounds too strong, the last column of section 4 is what the evidence does not cover.
