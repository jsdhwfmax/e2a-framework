# E2A Mapping Tables

## The 10-Layer Clean Architecture Mapping

> Engineering responsibilities persist across runtimes, while architectural boundaries, implementation mechanisms and operational guarantees evolve. Each row is a *correspondence of responsibility*, not an equivalence of technology; the [architecture journey](../docs/architecture-journey/README.md) says where each one stops.

| Architectural Layer | Managed enterprise framework | Spring Boot | FastAPI / Python | E2A Agent |
|---|---|---|---|---|
| **Data model** | Declarative view entity | `@Entity` JPA class | Pydantic `BaseModel` | `AgentState TypedDict` |
| **Interface contract** | Declared behavior contract | Java `interface` | `Protocol` / ABC | `BaseAgent` abstract class |
| **Business logic** | Behavior implementation | `@Service` class | Concrete service class | Agent class + LLM calls |
| **Callable operation** | Business-object action | `@Transactional` method | Route handler function | `AgentTool` / MCP Tool |
| **Auto quality gate** | Validation (refuses a change; a derivation rule derives values and is not a gate) | Spring `@Aspect` / AOP | Middleware / decorator | `CriticAgent` |
| **Exposure layer** | OData Service Binding | `@RestController` | `FastAPI APIRouter` | `/workflow` endpoint |
| **Async events** | Application events inside one system; durable delivery between systems needs asynchronous remote calls or a message broker | Spring Kafka `@KafkaListener` | SQS worker / consumer | Broker and idempotent consumer |
| **Observability** | Application log and runtime monitoring (static code checks belong with CI quality gates, not observability) | Micrometer + Actuator | structlog + OTel + CloudWatch | `observability/` module |
| **Governance** | Authorization Objects + Validations | Spring Security + `@Validated` | `policies/` YAML + OPA | CriticAgent SLO gate + policy engine |
| **Deployment** | Change transport with approval gates | Docker + Helm + kubectl | ECS Fargate + GitHub Actions | GitHub Actions → ECR → ECS deploy |

## Agent Architecture Detail

| Python Component | Enterprise OOP equivalent | Managed-framework equivalent | Role |
|---|---|---|---|
| `AgentState TypedDict` | Global data-dictionary structure | Declarative view entity | Central data model passed across all components |
| Agent interface (`Protocol`) | Interface | Declared behavior contract | Contract — declares operations all agents must implement |
| `BaseAgent` abstract class | Abstract Superclass | Abstract behavior implementation | Shared LLM setup, token tracking — not directly instantiated |
| `RouterAgent` | Inherited class — classifyIntent | Concrete behavior implementation — intent classification | Routes query to correct downstream agent |
| `KnowledgeAgent` | Inherited class — retrieveAndRespond | Concrete behavior implementation — RAG-based action | Grounded Q&A with mandatory citations |
| `OrderOpsAgent` | Inherited class — processOrder | Concrete behavior implementation — transactional action | Order creation, stock checks, idempotent writes |
| `FinanceAgent` | Inherited class — evaluateRisk | Concrete behavior implementation — approval/validation | Risk scoring, approval gates, escalation routing |
| `CriticAgent` | Validation class | Post-save derivation rule | Auto-triggered groundedness scoring; SLO >= 0.85 enforced |
| `Steps / Route` | Workflow dispatcher | Derivation rules + actions sequence | Conditional routing between agents using workflow state |
| `FastAPI APIRouter` | Service binding | Service Definition + Binding | Exposes agent workflow as OData-equivalent HTTP endpoint |

## RAG Pipeline Mapping

| Python Component | Enterprise OOP | Managed framework | Purpose |
|---|---|---|---|
| `rag/index_config.py` | Abstract Persistence Class | Declarative entity + data definition | Defines OpenSearch schema (KNN vector + BM25 text) |
| `rag/embeddings.py` | Utility class | Derivation rule for derived fields | Converts text to semantic vectors |
| `rag/chunker.py` | Data transformation class | Derivation rule for child entities | Splits documents into overlapping chunks with metadata |
| `rag/indexer.py` | Controller class | Action class — bulk ingestion | Read docs → chunk → embed → index to OpenSearch |
| `rag/retriever.py` | Search class — multi-strategy | Derivation rule for ranked results | Hybrid: BM25 + KNN → Reciprocal Rank Fusion |
| `rag/reranker.py` | Validation class | Derivation rule for precision refinement | Cross-encoder reranker improves top-k precision |
| `rag/evaluator.py` | Test class | Static check / unit test | RAGAS: faithfulness, relevancy, precision, recall |

## Tool Call Architecture Mapping

| Python Component | Enterprise OOP | Managed framework | Purpose |
|---|---|---|---|
| `tools/base_tool.py` | Abstract Class | Abstract behavior implementation | Idempotency (DynamoDB lock), structured logging, metrics |
| `tools/create_order.py` | Inherited class — write | Action: `createOrder()` | Order creation with approval threshold, DynamoDB persistence |
| `tools/check_stock.py` | Inherited class — read | Function (read-only, no side effects): `checkStock()` | Inventory read — deterministic, no side effects |
| `tools/risk_score.py` | Utility class — evaluation | Function (read-only, no side effects): `evaluateRisk()` | Risk scoring — returns recommendation, no write |
| `tools/open_case.py` | Inherited class — write | Action: `openCase()` | Case creation with SLA assignment and idempotency |
| FastAPI tool router | Facade class | Service Definition + Binding | Aggregates all tool endpoints under one API surface |

## Cloud Platform Portability

| E2A Component | AWS | GCP | Azure |
|---|---|---|---|
| Container hosting | ECS Fargate | Cloud Run | Azure Container Apps |
| Async messaging | SQS FIFO + DLQ | Cloud Pub/Sub + Dead Letter | Service Bus + DLQ |
| Vector store | OpenSearch (KNN) | Vertex AI Vector Search | Azure AI Search |
| LLM inference | Amazon Bedrock | Vertex AI (Gemini) | Azure OpenAI Service |
| Secret management | Secrets Manager | Secret Manager | Key Vault |
| Observability | CloudWatch + X-Ray | Cloud Monitoring + Cloud Trace | Azure Monitor + App Insights |
| IaC | Terraform (AWS provider) | Terraform (GCP provider) | Terraform (Azure provider) |

## Operational Engineering Mapping

> Responsibilities, not products. Left: a mechanism of a managed enterprise runtime, described generically from its public documentation. Right: how a cloud-native system takes the same responsibility. **Where it stops** is the column to read first. **Evidence here** says whether this portfolio implements the right-hand side, and is deliberately blunt about what it does not.

Evidence tags: **Implemented** (code, tests or deployed configuration in these repositories), **Designed** (documented or adapter-tested, not exercised end to end), **Concept** (no implementation here).

| Responsibility | Enterprise-runtime mechanism (generic) | Cloud-native realization | Where the correspondence stops | Evidence here |
|---|---|---|---|---|
| Background execution | A background job runs without a user session, started by a schedule or an event, in steps | A scheduled call to a service endpoint or a job runner (Cloud Scheduler to Cloud Run, a job service, a batch service) | The job runner no longer shares the application's session, authorization or transaction context: identity and idempotency must be explicit, and a scheduler delivers at least once | **Implemented**: scheduler-triggered endpoints (recovery, restock) with per-day and per-key idempotency. Job services (Cloud Run Jobs, AWS Batch): **Concept** |
| Asynchronous integration | RFC-based decoupling: a caller hands work to another system as an asynchronous remote call, sometimes transactional (executed once, after commit) | A message broker (Pub/Sub, SQS, Service Bus) with a durable queue and a dead-letter queue | The managed runtime tracked the call for you; a broker redelivers, so consumers must be idempotent, and delivery order and exactly-once are not free | **Implemented**: Pub/Sub and SQS consumers with durable claims and dead-letter handling. Service Bus: **Designed** (adapter-tested) |
| Ordered processing | A named queue serializes the calls that share it | Broker ordering keys or FIFO queues, or ordering enforced by the application | A broker orders only within a key, only when enabled on the subscription, and a retry can reorder; ordering across keys does not exist | Application-level ordering **Implemented** (matching oldest first, per-line claims). Broker ordering keys: **Concept** |
| Workload partitioning | A large run is split into work packages with a tuned batch size | Message batches, paged feeds, partial-batch responses | Package size trades throughput against failure blast radius and redelivery cost; there is no central package manager | **Implemented**: batch consumer that settles each message separately, paged event feed |
| Parallel execution | A job spawns parallel asynchronous calls across the server's workers | Worker pools, concurrent requests per instance, more instances | Parallelism is now concurrency across processes and machines, so shared state needs optimistic or pessimistic control and results need a join | **Implemented**: concurrent decisions and adjustments tested (one effect). Worker pools: **Concept** |
| Execution capacity | The server has a fixed number of workers of each type | Container replicas, instance concurrency, minimum and maximum instances | Capacity is elastic and billed, cold starts exist, and instance concurrency, replicas and batch size control different things | **Implemented**: minimum and maximum instances set in Terraform. Concurrency tuning and load testing: **Concept** |
| Job scheduling | A scheduler starts jobs at times or on events | A managed scheduler (Cloud Scheduler, EventBridge Scheduler) | A schedule is an external caller with its own identity and its own retries | **Implemented** (Cloud Scheduler jobs in the Terraform of three services) |
| Concurrency protection | A logical lock service serializes access to a business object | Database row locks with version checks, optimistic concurrency, claims, leases, distributed locks | A lock service held by the runtime becomes your own protocol: locks expire, owners crash, and a stale writer must be refused | **Implemented**: row lock with a forced version increment (one concurrent adjustment gets a 409), version-checked writes, leases |
| Transaction integrity | A unit of work with deferred update: one commit or none | A local database transaction, a transactional outbox, a saga with compensation or reconciliation | One commit stops at the service boundary; across services the result can be unknown and is recovered by replay or reconciliation | **Implemented** (see document 1, section 2) |
| Application integration | Service interfaces and remote calls with typed contracts | REST, messages and versioned event contracts, JSON Schema | Independent deployment means versioned, compatible contracts and tolerant readers | **Implemented**: schema-checked contracts, versioned event contract |
| Authorization | Roles and authorization checks inside the runtime | Cloud IAM, service identity, application policy, per-tenant rules | Every hop authenticates again, and an agent acts on behalf of a person | **Implemented**: identity at ingress, service identity, per-tenant policy |
| Production diagnostics | Application logs and runtime monitoring | Structured logs, metrics, distributed traces, correlation ids, SLOs | Evidence is spread across services and must be joined by an id you carry | **Implemented**: correlation id, log-based metrics, SLOs, trace checks |
| Performance work | Runtime analysis and workload monitoring | APM, profiling, load testing | Performance includes the network, the provider and cold starts | Latency measurement per scenario **Implemented**; profiling and load testing: **Concept** |
| Quality assurance | Unit tests, static code checks, regression suites | Automated tests, static analysis, contract tests, CI gates | Quality gates now also cover contracts between services and, for models, evaluations | **Implemented**: test suites, conformance checks, generated contract tests, release gate |
| Controlled delivery | A controlled transport of changes between systems | CI/CD, infrastructure as code, canary and rollback | Rollback is per service and revision, and data changes do not roll back with code | **Implemented**: promotion workflow with canary, gate and automatic rollback |

**Worked examples** with the reasoning behind a few of these rows are in [document 4](../docs/architecture-journey/04-production-engineering-transferability.md).

---

→ Back to [README](../README.md)
