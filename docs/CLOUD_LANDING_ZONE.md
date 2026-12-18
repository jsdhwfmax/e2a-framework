# E2A / A2C / P0 / G2C — Framework-to-Cloud Landing Zone
### Translating Abstract Class Hierarchies into Cloud-Native Architecture Patterns

*Subham Gupta · Staff Architect & AI Architect · June 2026*

|                              |                           |                   |                           |
|------------------------------|---------------------------|-------------------|---------------------------|
| **E2A**                      | **A2C**                   | **P0**            | **G2C**                   |
| Abstract Agent Orchestration | NFR-First Code Generation | Project Bootstrap | Self-Generating Framework |

github.com/subhamviky · April 2026

**Table of Contents**

# 1. Executive Summary

The E2A, A2C, P0, and G2C frameworks define a four-layer abstract class hierarchy governing how enterprise-grade agentic AI systems are structured, generated, and deployed. Each framework applies the Template Method Pattern: governed public entry points (since E2A v1.2, one per genuine capability, usually one per class) orchestrate a fixed lifecycle, protected abstract methods encapsulate domain variability, and private methods enforce infrastructure invariants that subclasses never touch.

This document establishes a formal architectural thesis: the same structural discipline that governs these framework class hierarchies — governed entry points, layered abstraction, lifecycle enforcement, governance before business logic — maps directly and completely onto a cloud-native landing zone. A class IS a distributed application zone. A method IS a cloud component. Inheritance IS environment promotion. Abstract enforcement IS policy-as-code.

> **KEY INSIGHT**
>
> Core Thesis: The runtime changes; the architecture does not. The clean separation of public orchestration, protected domain logic, and private infrastructure helpers in E2A/A2C/P0/G2C maps one-to-one onto the layers of a cloud landing zone: Public API Gateway, Protected Business Logic Tier, Private Data/Infrastructure Tier. Abstract class enforcement becomes Service Control Policy. Inheritance becomes environment promotion (DEV → QA → PROD).

This is not metaphor. The structural relationships are isomorphic: every architectural constraint in the framework classes has a direct cloud-native counterpart enforced at the infrastructure level. This document makes that mapping explicit, extending it across all four frameworks and producing a complete cloud landing zone reference architecture.

# 2. The Isomorphism Thesis — Class Hierarchy as Landing Zone

## 2.1 The Three-Layer Method Contract

Every E2A framework class follows an identical three-tier method access pattern. This pattern is not stylistic convention — it is a structural governance contract that determines what is changeable, what is overridable, and what is fixed by infrastructure. The same three-tier contract defines the layers of a well-governed cloud landing zone.

![Class-to-zone isomorphism between the E2A class hierarchy and the cloud landing zone](images/isomorphism.png)

*Class-to-zone isomorphism. The inference service class (`BaseLLMAgentService`) maps to the Inference Gateway tier (Tier 2b), the only egress to the model provider.*

|               |                                                                                                                                    |                                                                                                                                |                                                                                |
|---------------|------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| **Layer**     | **Framework Contract**                                                                                                             | **Cloud Landing Zone Equivalent**                                                                                              | **Governance Rule**                                                            |
| **PUBLIC**    | Governed entry points — run() / execute() / bootstrap(), plus a second method only for a genuine capability (v1.2: resume(), serve_async()). Orchestrate the full lifecycle. Never overridden. | API Gateway / Application Load Balancer — single ingress, traffic governance, auth enforcement, rate limiting.                 | One door in. Governance enforced at the boundary.                              |
| **PROTECTED** | Abstract domain hooks — _build_messages(), _apply_policy(), _evaluate_output(). Subclass overrides for domain logic.             | Business Logic Tier — ECS/EKS microservices, Lambda functions, E2A agents. Domain-specific; replaceable per environment. | Domain changes here. Infrastructure constraints enforced by abstract contract. |
| **PRIVATE**   | Infrastructure helpers — __write_file(), __ensure_idempotency(), __track_usage(). Fixed mechanics. Never touched by subclasses. (The model call itself is delegated to BaseLLMAgentService.) | Data & Infrastructure Tier — RDS/DynamoDB, S3, SQS, Secrets Manager, VPC internals. Shared; never directly exposed.            | No direct access. Infrastructure as immutable contract.                        |

## 2.2 The Complete Class-to-Zone Mapping

The table below establishes the full structural isomorphism. Every framework concept has a named cloud-native counterpart enforced at the infrastructure level.

|                            |                                                              |                                                                                        |
|----------------------------|--------------------------------------------------------------|----------------------------------------------------------------------------------------|
| **Framework Concept**      | **Cloud-Native Equivalent**                                  | **Enforcement Mechanism**                                                              |
| **Abstract Class**         | Landing Zone Account / VPC                                   | AWS Control Tower Account Factory — every account derives from the same base blueprint |
| **Inherited Class**        | Environment-specific Deployment (DEV / QA / PROD)            | Terraform module inheritance — child modules extend root with environment overrides    |
| **Public Entry Point**     | API Gateway + ALB (single ingress per domain)                | SCP: deny direct VPC access; all traffic via Gateway                                   |
| **Protected Method**       | ECS Task / Lambda Function / EKS Pod                         | IAM Role boundary: execute domain logic, cannot access raw DB                          |
| **Private Method**         | RDS / DynamoDB / SQS / Secrets Manager                       | Security Group: no ingress from public tier; app tier only                             |
| **@abstractmethod**        | Required NFR contract (Health Check, Observability endpoint) | ECS task definition enforces /health endpoint; deploy fails without it                 |
| **_apply_policy()**       | Service Control Policy (SCP) + OPA Policy Gate               | Runs before business logic; blocks non-compliant resource creation                     |
| **BaseValidationService.validate()** | WAF + Input Schema Validation at API Gateway (Tier 1, before any agent is instantiated) | Rejects malformed requests before compute is invoked; per-agent `_validate_<agent_name>` validators live on the service, not on `BaseAgent` |
| **CriticAgent**            | RAGAS CI/CD Gate + CloudWatch SLO Alarm                      | Deployment blocked if quality score < 0.85; auto-rollback triggered                   |
| **_fallback()**           | Circuit Breaker + Dead Letter Queue (DLQ)                    | pybreaker / AWS SQS DLQ — degraded path activated on failure                           |
| **_handle_error()**       | Centralized Error Bus — EventBridge + SNS                    | Structured error events routed to ops topic; PagerDuty integration                     |
| **BaseWorkflow**           | E2A Steps and Route           | State machine enforces execution order; same as build_workflow() DAG definition        |
| **BaseRAGPipeline**        | OpenSearch Serverless + Bedrock Knowledge Base               | Chunk → Embed → Index → Search → Rerank pipeline; S3 source bucket                     |
| **BaseToolService**        | Internal Microservice Mesh (App Mesh / ALB internal)         | Private ALB; tool services not publicly addressable                                    |
| **ScaffoldRequest (P0)**   | Account Vending Machine Input Contract                       | Control Tower: project_type → account OU; platform → region config                     |
| **GeneratorRequest (G2C)** | Service Catalog Template / Platform Engineering Request      | Self-service portal input → generates governed Terraform + app scaffold                |

# 3. E2A Framework — Class-to-Zone Architecture

## 3.1 BaseAgent as a Three-Tier Cloud Application

E2A's BaseAgent defines the canonical template: one public run() method orchestrates six protected abstract hooks across four governance phases. When translated to cloud-native architecture, this maps to a complete three-tier application zone with governance enforced at each layer boundary.

### 3.1.1 The run() Method — API Gateway Pattern

BaseAgent.run() is the sole public entry point. It cannot be overridden. It enforces idempotency (via __ensure_idempotency), validates state, applies policy, builds messages, calls the LLM, evaluates output, and handles errors — in that fixed sequence. This is architecturally identical to an API Gateway: one public ingress, fixed request lifecycle, governance before compute.

|                                     |                                                  |                                                          |
|-------------------------------------|--------------------------------------------------|----------------------------------------------------------|
| **BaseAgent.run() Step**            | **API Gateway Equivalent**                       | **AWS Implementation**                                   |
| __ensure_idempotency()            | Idempotency Key validation on request header     | API GW + DynamoDB conditional write (SETNX pattern)      |
| BaseValidationService.validate() (runs before run()) | WAF + Request Schema Validation                  | API GW model validation + WAF WebACL rule group; the validation tier returns a 400 body on failure |
| _apply_policy()                    | SCP + OPA Policy Gate (pre-compute)              | Lambda Authorizer + OPA sidecar evaluated before routing |
| _build_messages() + _infer()      | Route to Compute (ECS / Lambda), then to Inference Gateway | ALB target group → ECS task; gRPC/queue call to the Inference Gateway tier |
| _evaluate_output()                 | Response Validation + SLO Check                  | CloudWatch metric → SLO alarm → auto-rollback on breach  |
| _fallback() / _handle_error()     | Circuit Breaker + Error Response standardization | pybreaker / ALB fixed response + SNS error topic         |

### 3.1.2 Protected Abstract Methods — The Protected Business Logic Tier

The six protected abstract methods in BaseAgent define the contract for domain variability. Each subclass (RefundAgent, SettlementWorkflow, etc.) implements these methods with domain-specific logic. In cloud-native terms, these map to the compute tier — ECS tasks or Lambda functions that can be swapped per domain without altering the surrounding infrastructure.

> Architecture Rule: Protected methods run inside the compute tier. They can read from the data tier (DynamoDB, S3) and call internal services (BaseToolService microservices), but they cannot directly access Secrets Manager, VPC internals, or other infrastructure primitives — those are private infrastructure methods enforced by IAM Role boundaries.

### 3.1.3 Private Methods — The Private Data and Infrastructure Tier

Private methods (__ensure_idempotency, __write_file, __track_usage) encapsulate infrastructure mechanics. They are never overridden. In cloud-native terms, this tier contains RDS/DynamoDB, S3, SQS and Secrets Manager — shared infrastructure resources with no direct public access, governed by Security Groups and VPC subnet rules. Model access is no longer a private method of the agent: it is delegated through config['llm_service'] to BaseLLMAgentService, deployed as its own Inference Gateway tier (Section 8.1.1), so agent pods hold no provider credentials and have no direct route to a model endpoint.

### 3.1.4 Four Peer Paths — RAG, MCP Tool Call, API Tool Call, LLM-Only, and Fallback

The orchestrator resolves every request to one of four peer agents, each exercising a different subset of tiers. RAGAgent and the two tool-call agents (MCPToolAgent, APIToolAgent) follow the path already described in 3.1.1-3.1.3 — Protected tier out to the Knowledge Tier or the Integration Tier and back. The fourth, GenericLLMOnlyAgent, is a concrete subclass of LLMOnlyAgent — an abstract class that ships in the framework scaffold as a peer to BaseAgent, not a subclass of it — for intents that resolve entirely inside the Protected Business Logic Tier: summarization, classification, drafting, and reasoning over content already in the request. Only the API Gateway to Protected-tier hop is exercised. No Integration Tier egress and no Knowledge Tier round-trip means lower latency and a smaller network-policy footprint for this intent class.

A fifth path, the fallback agent, requires no tier of its own: when the Semantic Router matches none of the four registered intents, or scores the match below the confidence threshold, the request never leaves the Protected tier at all — it resolves in-process, in whichever compute the workflow was already running in.

The LLM-only path also extends to multimodal input — speech, documents, images — which introduces one infrastructure concern: a Modality Ingestion boundary ahead of this tier (Section 8.3).

## 3.2 E2A Class Hierarchy → Environment Promotion Pipeline

E2A uses an abstract base class (BaseAgent) extended by concrete domain classes (RefundAgent, SettlementWorkflow). This inheritance hierarchy maps directly to environment promotion in a landing zone: the abstract class is the DEV environment blueprint; each inherited concrete class is an environment-specific deployment with domain overrides.

|                             |                              |                                                                 |                                                  |
|-----------------------------|------------------------------|-----------------------------------------------------------------|--------------------------------------------------|
| **E2A Class Hierarchy**     | **Landing Zone Environment** | **Terraform Module Pattern**                                    | **What Changes**                                 |
| **BaseAgent (Abstract)**    | Root Account / Baseline VPC  | Root Terraform module — shared SG, IAM, VPC layout              | Nothing — fixed contract                         |
| **Domain Class (Concrete)** | DEV Environment Account      | Child module: extends root, relaxed SLOs, debug logging enabled | Log verbosity, SLO thresholds, model routing     |
| Same class, QA config       | QA Environment Account       | Child module: RAGAS gate enforced, integration test fixtures    | Quality gates stricter, test data isolation      |
| Same class, PROD config     | PROD Environment Account     | Child module: full SCP, WAF on, FinOps routing active           | Full governance, production model, cost controls |

![CI/CD and deployment topology](images/cicd_topology.png)

*CI/CD and deployment topology. A push or PR merge runs the pipeline (build, unit tests, RAGAS eval gate, image build); versioned images land in the artifact registry and roll out to the multi-region compute clusters. Region A serves primary traffic (Tier 2 / Tier 4 compute, Tier 3 state as source of truth); Region B is the failover target with a cross-region Tier 3 replica.*

## 3.3 E2A Multi-Class Architecture — The Full Landing Zone Topology

E2A defines five core abstract classes: BaseAgent, BaseWorkflow, BaseRAGPipeline, BaseToolService and BaseLLMAgentService (plus the foundation classes). Together they form a complete distributed system architecture. Each class maps to a distinct zone tier with defined network boundaries.

|                                |                              |                                                     |                                                               |
|--------------------------------|------------------------------|-----------------------------------------------------|---------------------------------------------------------------|
| **E2A Class**                  | **Cloud Zone / Tier**        | **AWS Services**                                    | **Network Boundary**                                          |
| **BaseWorkflow**               | Orchestration Tier           | E2A workflow on ECS                   | Private subnet; receives from API GW, routes to agents        |
| **BaseAgent**                  | Compute Tier (Agent Layer)   | ECS Fargate tasks / Lambda                          | Private subnet; calls Bedrock (VPC endpoint), tool services   |
| **BaseLLMAgentService**        | Inference Gateway Tier (Tier 2b) | ECS Fargate / EKS pods, autoscaled; private endpoint to model provider | Private subnet; the only tier with a route to model endpoints |
| **BaseRAGPipeline**            | Knowledge Tier               | OpenSearch Serverless, S3, Bedrock Titan Embeddings | Isolated VPC endpoint; no public ingress                      |
| **BaseToolService**            | Integration Tier             | Internal ALB + ECS microservices                    | Private ALB; accessible only from Compute Tier SG             |
| **CriticAgent (quality gate)** | Governance / Evaluation Tier | Lambda + RAGAS + CloudWatch                         | Invoked by Workflow post-agent; blocks delivery on SLO breach |

# 4. A2C Framework — NFR-First as Landing Zone Contract

## 4.1 A2C's _apply_policy() as Service Control Policy

A2C's central architectural innovation is the _apply_policy() hook: it runs before the LLM call and programmatically injects mandatory NFRs (Idempotency, CircuitBreaker, Observability, RetryWithBackoff, HealthCheck, GracefulShutdown) into the generation contract. The developer cannot produce a service without these patterns — not because they remembered to ask, but because the abstract contract enforces it.

This mechanism is structurally identical to AWS Service Control Policy (SCP): a governance control that runs before any resource creation action, injects mandatory compliance requirements, and blocks non-compliant requests regardless of what the consuming team requested. The sequence is identical:

>
>
> A2C: DevRequest → BaseValidationService.validate() (Tier 1) → _apply_policy() [inject NFRs] → LLM call → generated code
>
> SCP: API call → IAM eval → SCP eval [inject deny conditions] → resource provisioned
>
> Both: governance runs BEFORE the action. Neither can be bypassed by the consumer.

## 4.2 SDLCWorkflow — The Multi-Agent Pipeline as Cloud Pipeline

A2C's SDLCWorkflow chains five specialist agents through SDLCAgentChain: RequirementsAgent → CodeGenAgent → IaCAgent → CICDAgent → CodeCriticAgent. This is architecturally a CI/CD pipeline enforced at the agent level — each stage is a governed compute unit, each handoff is a typed state transition, and the final CodeCriticAgent is the deployment gate.

|                       |                                    |                                                     |                                                         |
|-----------------------|------------------------------------|-----------------------------------------------------|---------------------------------------------------------|
| **SDLC Agent**        | **Cloud Pipeline Stage**           | **Cloud Equivalent**                                | **Gate / Output**                                       |
| **RequirementsAgent** | Requirements Validation            | ADR (Architecture Decision Record) lint check in CI | Validated DevRequest — mandatory fields confirmed       |
| CodeGenAgent          | Code Generation / Build            | GitHub Actions: compile + unit test + coverage gate | Generated microservice code (Clean Architecture layers) |
| IaCAgent              | Infrastructure Provisioning        | Terraform plan + tfsec security scan                | Generated Terraform modules for ECS/RDS/SQS             |
| CICDAgent             | Pipeline Generation                | GitHub Actions YAML with OIDC, Trivy scan, rollback | Generated CI/CD workflow with RAGAS gate enforced       |
| **CodeCriticAgent**   | Quality Gate / Deployment Decision | RAGAS eval → CloudWatch SLO check → deploy or block | Score ≥ 0.85: deploy. Score < 0.75: regenerate.        |

## 4.3 A2C NFR Injection → Cloud NFR Landing Zone Enforcement

A2C injects six mandatory NFRs into every generated service. Each NFR maps to a cloud-native infrastructure control that enforces the same invariant at the infrastructure layer. NFR enforcement is therefore bidirectional: at code generation time (A2C) and at runtime infrastructure level (cloud controls).

|                       |                                                  |                                                            |                                                     |
|-----------------------|--------------------------------------------------|------------------------------------------------------------|-----------------------------------------------------|
| **A2C Mandatory NFR** | **Generated Code Pattern**                       | **Cloud Infrastructure Equivalent**                        | **Landing Zone Control**                            |
| **Idempotency**       | DynamoDB conditional write + X-Idempotency-Key   | SQS FIFO deduplication (time-bounded window; delivery stays at-least-once) + API GW idempotency header enforcement   | SCP: deny SQS queues without redrive policy         |
| Observability         | structlog JSON + OTel + CloudWatch PutMetricData | CloudWatch Log Group + X-Ray tracing + Dashboards          | SCP: deny ECS task defs without log configuration   |
| CircuitBreaker        | pybreaker per downstream service                 | ALB target group health checks + connection draining       | ECS: required health check in task definition       |
| RetryWithBackoff      | tenacity decorator with jitter                   | SQS message visibility timeout + exponential backoff retry | DLQ required on all SQS queues (SCP enforced)       |
| HealthCheck           | /health endpoint (FastAPI/Spring Boot)           | ECS readiness probe → ALB health check path                | ALB: /health target group required for all services |
| GracefulShutdown      | SIGTERM handler — drain in-flight requests       | ECS: stopTimeout + ALB deregistration delay                | ECS task def: stopTimeout ≥ 30s enforced via SCP    |

# 5. P0 Framework — Project Bootstrap as Account Vending Machine

## 5.1 BaseProjectBootstrapper as Cloud Account Factory

P0's BaseProjectBootstrapper accepts a ScaffoldRequest and produces a complete project structure in a single bootstrap() call. The ScaffoldRequest carries project_name, runtime, platform, build_tool, project_type, group_id, and artifact_id — exactly the fields required to provision a cloud account in a landing zone: account name, runtime region, target platform, compute type, service category, organizational unit, and cost allocation tag.

> **ARCHITECTURAL EQUIVALENCE**
>
> P0 is an Account Vending Machine in abstract class form. ScaffoldRequest = account provisioning contract. bootstrap() = Account Factory workflow. The 16-step bootstrap sequence maps to the AWS Control Tower Account Vending Machine lifecycle: validate → resolve config → plan scaffold → create structure → generate manifests → generate env files → validate output.

## 5.2 P0 16-Step Bootstrap → Control Tower Account Lifecycle

|        |                              |                                       |                                                                     |
|--------|------------------------------|---------------------------------------|---------------------------------------------------------------------|
| **#** | **P0 Bootstrap Step**        | **Cloud AVM Equivalent**              | **Cloud-Native Implementation**                                     |
| 1      | _check_idempotency()        | Account existence check               | Control Tower: skip if account already exists in OU                 |
| 2      | _resolve_config()           | Account config template load          | Service Catalog: load account blueprint YAML                        |
| 3      | _validate_request()         | SCP pre-flight check                  | Validate runtime ∈ APPROVED_RUNTIMES; platform ∈ APPROVED_PLATFORMS |
| 4      | _plan_scaffold()            | Account provisioning plan             | Terraform plan — list of resources to create                        |
| 5      | _scaffold_structure()       | VPC + Subnet creation                 | terraform apply: VPC, public/private subnets, IGW, NAT GW           |
| 6      | _generate_build_manifest()  | IaC manifest (pom.xml/pyproject.toml) | Terraform root module: variables.tf, main.tf, outputs.tf            |
| 7      | _generate_git_config()      | SCM baseline + branch policies        | GitHub repo + branch protection rules + CODEOWNERS                  |
| 8      | _generate_env_templates()   | Environment config injection          | .env.dev / .env.qa / .env.prod with Secrets Manager refs; keys come from the central E2A_CONFIG registry (env_example()) |
| 9      | _generate_docker_config()   | Container baseline                    | Dockerfile (non-root user, HEALTHCHECK), .dockerignore, ECR repo    |
| 10     | _generate_makefile()        | Runbook / Operations baseline         | Makefile: build / test / deploy / destroy targets                   |
| 11     | _generate_readme_scaffold() | Service catalog entry                 | README.md: architecture, NFRs, runbook, SLO table                   |
| 12     | _generate_license()         | IP governance tagging                 | LICENSE file + SBOM generation                                      |
| 13-15  | __write_file() loop        | Resource tagging + Cost allocation    | AWS tags: Project, Team, Environment, CostCenter on all resources   |
| 16     | _validate_output()          | Post-provisioning smoke test          | Smoke test: ALB health check, ECR push test, Secrets Manager read   |

## 5.3 P0 Runtime Subclasses → Cloud Platform Templates

P0's six concrete bootstrapper subclasses (PythonPoetryBootstrapper, JavaMavenBootstrapper, NodeNpmBootstrapper, etc.) each override the protected abstract methods with runtime-specific implementations. In cloud-native terms, these are platform engineering templates: pre-validated, opinionated scaffolds for each supported runtime that encode the organisation's approved patterns.

|                          |                                   |                               |                            |
|--------------------------|-----------------------------------|-------------------------------|----------------------------|
| **P0 Concrete Subclass** | **Cloud Platform Template**       | **Container Base Image**      | **Default Compute Target** |
| PythonPoetryBootstrapper | FastAPI / E2A template      | python:3.12-slim (non-root)   | ECS Fargate / Lambda       |
| JavaMavenBootstrapper    | Spring Boot microservice template | eclipse-temurin:21-jre-alpine | ECS Fargate / EKS          |
| JavaGradleBootstrapper   | Spring Boot + Gradle template     | eclipse-temurin:21-jre-alpine | ECS Fargate / EKS          |
| NodeNpmBootstrapper      | Express / Next.js template        | node:20-alpine (non-root)     | Lambda / ECS Fargate       |
| GoModulesBootstrapper    | Go microservice template          | scratch / distroless          | Lambda / ECS Fargate       |

# 6. G2C Framework — Self-Generating Platform as Internal Developer Platform

## 6.1 G2C as an Internal Developer Platform (IDP)

G2C is the top layer of the framework stack. It accepts a GeneratorRequest and produces a complete, governed, deployable project: E2A abstract classes + inherited domain classes + P0 project scaffold + A2C code/IaC/CI/CD — all in one call. This is precisely what an Internal Developer Platform (IDP) does: a developer provides a specification; the platform generates a governed, production-ready project.

|                                             |                                                                    |                                                                       |
|---------------------------------------------|--------------------------------------------------------------------|-----------------------------------------------------------------------|
| **G2C Concept**                             | **IDP / Platform Engineering Equivalent**                          | **AWS / Cloud Implementation**                                        |
| **GeneratorRequest**                        | Service onboarding form / golden path template                     | Service Catalog product + Parameter Store defaults                    |
| GeneratorFactory (routes by generator_type) | Platform routing layer — routes request to correct vending machine | Step Functions choice state → correct account factory path            |
| E2AAbstractClassGenerator                   | Shared framework library publishing pipeline                       | CodeArtifact publishing + pip/Maven package release                   |
| E2AInheritedClassGenerator                  | New microservice onboarding (full stack)                           | Account + VPC + ECS cluster + app scaffold + CI/CD pipeline           |
| A2CInheritedClassGenerator                  | SDLC developer platform instance                                   | Code generation environment: Bedrock + S3 artifacts + CodeCriticAgent |
| **GeneratorCriticAgent (quality gate)**     | Platform quality gate — blocks non-compliant generated output      | RAGAS eval Lambda → score < 0.75 → regenerate with stricter prompt   |
| BootstrapAndGenerateWorkflow                | End-to-end platform vending workflow                               | Step Functions: P0 scaffold → A2C generate → G2C critic → deliver     |

## 6.2 G2C Runtime Agnosticism → Multi-Region / Multi-Cloud Platform

G2C's generator classes are always written in Python, but the generated output is runtime-agnostic: Python, Java, Node, or Go — determined by request['runtime']. The generator never executes the code it produces; it writes the LLM response string with the runtime-correct file extension. This maps precisely to a multi-cloud platform engineering pattern: the platform layer (AWS Control Tower, Service Catalog) operates in one cloud/region; the generated workloads can target any approved runtime or cloud.

>
>
> # G2C runtime agnosticism → Cloud platform engineering pattern
>
> request['runtime'] = 'python' → generates e2a_base.py → targets ECS Fargate / Lambda
>
> request['runtime'] = 'java' → generates E2ABase.java → targets ECS Fargate / EKS
>
> request['runtime'] = 'node' → generates e2aBase.ts → targets Lambda / ECS
>
> request['runtime'] = 'go' → generates e2a_base.go → targets Lambda (scratch image)
>
> # Generator layer: always Python, always AWS (Control Tower account)
>
> # Generated workload: any approved runtime, any approved platform
>
> # Equivalent to: Platform team operates in us-east-1 Control Tower account.
>
> # Generated services deploy to any approved region / account OU.

## 6.3 The Self-Referential Design — Framework Generates Itself

G2C's self-referential design principle — the framework stack is self-generating; all G2C generators are themselves E2A-governed agents — has a direct cloud-native equivalent: the platform engineering account uses the same IaC modules and CI/CD patterns to provision itself as it uses to provision customer workloads. The pipeline that generates pipelines must itself be governed by the same pipeline.

> **SELF-REFERENTIAL GOVERNANCE PRINCIPLE**
>
> Cloud Landing Zone equivalent: The platform account (Control Tower management account) must itself be provisioned by Terraform managed in the same CodePipeline it uses to provision workload accounts. The SCP that governs all accounts must itself be version-controlled, peer-reviewed, and deployed through the same CI/CD gate it enforces on others. Governance applies recursively — to the governance layer itself.

# 7. The 7-Phase G2C End-to-End Flow as Landing Zone Provisioning

The seven-phase E2A/G2C/A2C/P0 pipeline (from the End-to-End Flow reference document) maps directly to a complete cloud landing zone provisioning sequence. Each phase has a named cloud-native equivalent.

|           |                                                                   |                                                |                                                      |                                                                                  |
|-----------|-------------------------------------------------------------------|------------------------------------------------|------------------------------------------------------|----------------------------------------------------------------------------------|
| **Phase** | **Framework Activity**                                            | **Cloud Zone Activity**                        | **AWS Services**                                     | **Governance Gate**                                                              |
| **1**     | E2A Abstract (G2C generates BaseAgent, BaseWorkflow, etc.)        | Root Module / Shared VPC Blueprint             | Control Tower, VPC, SG, IAM baseline                 | SCP applied: no public S3, no root account use, enforce CloudTrail               |
| **2**     | A2C Abstract (G2C generates SDLCAssistantAgent, DevRequest)       | Platform Engineering Account + Service Catalog | CodeArtifact, Service Catalog, Step Functions        | NFR injection contract validated before platform deployed                        |
| **3**     | P0 Scaffold (P0 creates project structure + manifests)            | Account Vending + Baseline Infra               | Account Factory, VPC, Route53, ECR, Secrets Manager  | ScaffoldRequest validated: runtime ∈ approved list, platform ∈ approved list     |
| **4**     | E2A Inherited (domain agents: RefundAgent, SettlementWorkflow)    | Workload Deployment — Business Logic Tier      | ECS Fargate, ALB, CloudWatch, X-Ray                  | IAM Role boundary: compute tier cannot access raw data tier                      |
| **5**     | A2C Inherited (SDLC agents: IaCAgent, CICDAgent, CodeCriticAgent) | CI/CD Pipeline + IaC + Quality Gate            | GitHub Actions, Terraform Cloud, RAGAS Lambda, Trivy | CodeCriticAgent score ≥ 0.85; Trivy scan: 0 critical CVEs                        |
| **6**     | A2C Complete (full SDLC agents: execute(), deploy(), validate())  | Production Deployment + SLO Enforcement        | ECS deployment, ALB routing, CloudWatch alarms       | SLO: p95 latency < 2.5s; groundedness ≥ 0.85; tool reliability ≥ 99%            |
| **7**     | Orchestration (BootstrapAndGenerateWorkflow: all phases)          | End-to-End Platform Vending Workflow           | Step Functions Express Workflow, EventBridge         | Full idempotency: re-run safe; observability: full X-Ray trace across all phases |

# 8. The Complete Cloud Landing Zone Architecture

## 8.1 Landing Zone Network Topology

Combining all four frameworks, the complete cloud-native landing zone implements the following network topology. Each tier corresponds directly to a framework layer.

![E2A Cloud Landing Zone high-level design flow](images/hld_flow.png)

*High-level design flow. `BaseLLMAgentService` runs as Tier 2b (Inference Gateway) in the Private VPC, between Orchestration Compute (Tier 2) and the model provider, with dual ingress (gRPC from Tier 2, queue from Tier 3). Model traffic leaves the VPC only from Tier 2b.*

|                         |                                                                  |                                          |                                                                                                                                          |
|-------------------------|------------------------------------------------------------------|------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------|
| **Zone Tier**           | **Framework Layer**                                              | **Subnet Type**                          | **Resources + Security Controls**                                                                                                        |
| **Public Ingress**      | Public method (run/execute/bootstrap)                            | Public subnet                            | API Gateway + ALB. WAF WebACL. Route53. SSL termination. Rate limiting. No direct EC2/ECS access.                                        |
| **Orchestration**       | BaseWorkflow / BootstrapAndGenerateWorkflow                      | Private subnet                           | E2A workflow in an ECS task. Receives from Public tier ALB only. Orchestrates agents.                                            |
| **Compute (Agent)**     | Protected methods (_validate, _apply_policy, _build_messages) | Private subnet                           | ECS Fargate tasks / Lambda. IAM Role: read DynamoDB, call Bedrock via VPC endpoint, call Tool tier via internal ALB. No public ingress.  |
| **Knowledge (RAG)**     | BaseRAGPipeline                                                  | Private subnet (isolated)                | OpenSearch Serverless. S3 document store. Bedrock Titan Embeddings (VPC endpoint). Accessible from Compute tier SG only.                 |
| **Integration (Tools)** | BaseToolService                                                  | Private subnet                           | Internal ALB + ECS microservices (create_order, check_stock, risk_score). Accessible from Compute tier SG only. No public ALB.           |
| **Inference Gateway**   | BaseLLMAgentService (process_inference / process_inference_stream) | Private subnet                | Dual-ingress pods (gRPC + queue worker). In-memory pod semaphore and RPM/TPM token bucket. Event-driven autoscaler. Egress only via private endpoint to model endpoints; the only tier holding provider credentials. |
| **Data**                | Private methods (__ensure_idempotency, __track_usage); CDC-fed index writes | Isolated subnet (data)                   | DynamoDB (locks; no public endpoint). RDS/Aurora PostgreSQL (OLTP, SG: app tier only). CDC engine (AWS DMS / Datastream) → event broker → ingestion worker → vector index. SQS (VPC endpoint). Secrets Manager (VPC endpoint). Redis-compatible cache (keyspaces A/B/C below). |
| **Governance**          | _apply_policy / CriticAgent / BaseValidationService                  | Cross-cutting (no subnet — SCP + Lambda) | SCP (org-level). OPA policy sidecar. RAGAS eval Lambda. CloudWatch SLO alarms. Auto-rollback on SLO breach. X-Ray trace correlation.     |

### 8.1.1 Inference Gateway Tier (Tier 2b) — Dual Ingress

BaseLLMAgentService is deployed as its own tier between Agent Compute and the model provider. It is vendor-neutral: only the two `_dispatch_upstream_*` hooks in the binding subclass know the provider; the tier's network, scaling and governance shape is identical for any vendor.

```
 Interactive request (chat, ReAct)           Batch workload (bulk RAG, CI evals)
              │                                         │
              ▼                                         ▼
   [ Internal service mesh, mTLS ]            [ Queue / topic (DLQ active) ]
              │ gRPC                                    │ pull subscription
              ▼                                         ▼
 ┌──────────────────────────────────────────────────────────────────────┐
 │               BaseLLMAgentService pod (binding subclass)              │
 │  • process_inference() / process_inference_stream()                   │
 │  • Pod semaphore (Little's Law) · RPM/TPM token bucket (in-memory)    │
 │  • Semantic cache → context budget → KV cache handle → wire call      │
 └───────────────────────────────┬──────────────────────────────────────┘
                                 │ private endpoint / NAT allow-list
                                 ▼
                      [ Upstream foundation model ]
```

Rate limits are held in memory per pod (fleet limit ÷ replica count, unused tokens refunded). A Redis-compatible shared quota (keyspace C) is an optional hook for fleets that need a fleet-wide hard cap.

Admission at this tier has a fixed order, and every wait in it is bounded. A request first takes a tenant-and-pod permit (`permit_timeout`); then, inside the permit, it waits for token quota (`quota_timeout`); only then does the upstream call run, limited to the lesser of `llm_max_latency` and the request's remaining deadline. A wait that expires is a typed rejection, never an unbounded queue. Quota is an estimate taken before the call and refunded to actual usage on completion, failure and cancellation. The provider's own quota is a separate, outer limit: the framework's per-pod share (fleet limit ÷ replicas) must sit below it, and `validate_capacity()` checks that fleet model concurrency, including the retry budget, fits the model's limit.

### 8.1.2 Saga Orchestration Edge (Tier 5) — Commit or Compensate

![Distributed Saga Engine — decision flow](images/saga_flow.png)

*Saga decision flow. Tier 5 evaluates `failed_keys` and either commits the batch or splits it into three parallel tracks.*

Tier 5 is fed from the Task Queue in Tier 3 and sits in the Private VPC. It evaluates the `failed_keys` list accumulated during the request and chooses one of two paths:

- **`failed_keys` empty:** a standard database commit, then the webhook returns HTTP 200.
- **`failed_keys` populated:** the batch is isolated and split into three parallel tracks. Track 1 commits the successful items, Track 2 runs the compensating rollback, and Track 3 routes the failed items to the DLQ. The webhook then returns HTTP 270 Partial Content.

Inference failures reach this edge as data, not exceptions. When Tier 2b cannot complete a call it returns a `FAILED` payload and appends the item's key to `failed_keys`; only `DehydrationInterrupt` propagates. A failed model call therefore takes the same commit-or-compensate path as any other failed item. The vendor-neutral edge maps to AWS Step Functions, GCP Workflows or Azure Logic Apps; the Implementation Playbook holds the state-machine skeleton.

### 8.1.3 Autoscaling

The tier scales on load that is actually visible to it, not CPU: in-flight gRPC requests per pod and queue backlog.

```yaml
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata: {name: e2a-llm-agent-service, namespace: e2a-platform}
spec:
  scaleTargetRef: {name: e2a-llm-agent-service}
  minReplicaCount: 3
  maxReplicaCount: 60
  cooldownPeriod: 120
  pollingInterval: 15
  triggers:
    - type: prometheus          # synchronous in-flight load
      metadata:
        serverAddress: http://prometheus-server.monitoring.svc:9090
        query: sum(grpc_server_in_flight_requests{service="LLMAgentService"}) / count(kube_pod_container_status_ready{container="llm-agent-service"})
        threshold: '25'         # scale out before the pod semaphore ceiling
    - type: aws-sqs-queue       # or gcp-pubsub / azure-servicebus
      metadata:
        queueURL: <batch-task-queue>
        queueLength: '100'      # backlog per replica
```

### 8.1.4 Polyglot Persistence, CDC and the Cache Layer

```
 Agent application ──writes──▶ System of record (Aurora/Cloud SQL PostgreSQL)
                                        │ WAL → CDC engine (AWS DMS / Datastream)
                                        ▼
                               Event stream (SNS/SQS · Pub/Sub · Kafka)
                                        ▼
                    BaseIndexingPipeline.ingest(): chunk → embed → write index
                                        ▼
                               Knowledge-tier vector index (hybrid BM25 + vector)

 Redis-compatible cache:  A session state (TTL 24h) · B semantic cache (τ ≥ 0.95, TTL 7d) · C optional shared quota
```

The write side is fed by CDC, never by agents; the read side (`BaseRAGPipeline.retrieve()`) passes both `query_text` and `query_vector` so the index can run hybrid search. Cache keys in A and B are tenant-scoped. A cache fill is single-flight per key (`BaseCacheStore.get_or_load`): concurrent misses share one load, so a cold hot key costs one database or index read instead of one per caller. Cache correctness never depends on key presence or provider TTL, because TTL deletion can lag the stated expiry on AWS and GCP; freshness is decided by an explicit expiry carried with the value.

### 8.1.5 Capacity and Backpressure at Tier Boundaries

Every boundary between tiers is either a **synchronous bounded wait** — the caller holds a request open, the wait has a timeout and the deadline caps it, and a timeout is a typed rejection — or a **durable asynchronous backlog** — the work is accepted into a queue that survives a restart, redelivers on failure and dead-letters after a maximum number of attempts. Mixing the two is what turns a slow dependency into an outage: a synchronous wait with no bound becomes a thread pile-up, and a backlog with no dead-letter policy becomes a poison-message stall. The figure marks each boundary; the table gives its bound and what happens at saturation.

![E2A capacity and backpressure at tier boundaries](images/capacity_backpressure.png)

*Capacity and backpressure at tier boundaries. Solid arrows are synchronous waits that are bounded and rejected on timeout; dashed arrows are durable backlogs with redelivery and a dead-letter queue. A flag marks a domain that saturates independently behind its own bulkhead. Tier numbering and zones are unchanged from the high-level design flow above.*

| Boundary | Wait type | Bound (config key) | When saturated |
|---|---|---|---|
| Tier 0 → Tier 1 | Synchronous | Per-tenant rate limit at the gateway | HTTP 429 at the edge; nothing reaches Tier 2 |
| Tier 1 → Intake Topic | Durable backlog | Topic retention; consumer concurrency | Request is accepted (202); latency moves to the backlog, not the caller |
| Intake Topic → Tier 2 | Durable backlog | `worker_concurrency` (≤ `db_pool_size`), `worker_prefetch` | In-flight stays bounded; excess waits in the topic; poison goes to the DLQ |
| Tier 2 → Tier 3 state and cache | Synchronous | `db_pool_size`, request `deadline` | Pool wait is bounded by the deadline; claim and commit conflicts are typed outcomes |
| Tier 2 → Tier 2b | Synchronous | `permit_timeout`, then `quota_timeout`; `tenant_concurrency` ≤ `pod_concurrency` | `AdmissionTimeout` rejects early; one tenant cannot hold every permit |
| Tier 2b → model provider | Synchronous | `min(llm_max_latency, deadline)`; circuit breaker; quota refunded | Typed failure; no retry storm (retries come from a shared budget) |
| Tier 2 → Tier 4 tool and RAG services | Synchronous | Per-dependency bulkhead (`bulkhead_max_concurrent`, `bulkhead_acquire_timeout`), circuit, retry budget | `BulkheadFullError` or open circuit fails fast; a timed-out write is `UNKNOWN`, not retried |
| Task Queue → Tier 4 | Durable backlog | Autoscale on queue depth; `worker_concurrency` | Backlog grows and scales out; consumers stay within pool limits |
| Tier 4 → Tier 5 | Durable backlog | Saga edge concurrency | `failed_keys` wait durably; commit, compensate and DLQ run once per item |

An autoscaler raises capacity only up to what the next tier can absorb: `maxReplicaCount × per-pod cap` must not exceed the downstream pool, quota or database connection limit, and `validate_capacity()` is the scaffold-compliance check for exactly that. Scaling out a tier whose dependency is already saturated moves the failure, it does not fix it.

### 8.1.6 Concurrency Primitives — Neutral Label First, Provider Example Second

The framework asks each store, queue and scheduler for an invariant, not for a product. The first column is the neutral label the code and the Playbooks use; the provider columns are examples of a service that can carry it. The last column states where the semantics differ, because naming a service does not make two services equivalent.

| Neutral label (framework contract) | AWS example | GCP example | Azure example | Where semantics differ |
|---|---|---|---|---|
| Atomic claim store (`BaseIdempotencyStore.claim`) — one winner per key | DynamoDB conditional put | Firestore create-if-absent / transaction | Cosmos DB create item (conflict on duplicate) | Scope is one item or one partition. Expiry must be an explicit field checked on read: TTL deletion is delayed on AWS and GCP, while Cosmos DB hides expired items immediately. TTL is garbage collection only. |
| Conditional commit (`BaseTransactionalStore.put_if_version`) | DynamoDB condition expression on a version attribute | Firestore update-time precondition / transaction | Cosmos DB ETag with `If-Match` | DynamoDB conditional writes are single-item; an invariant across items needs a transaction or must be confined to one item. Cosmos DB transactional batches are limited to one logical partition. |
| Lease with fencing token (`BaseDistributedLock` → `LeaseHandle`) | Versioned lease item with expiry attribute | Versioned document, or object generation precondition | Blob lease (fixed 15–60 s or infinite), or versioned item | No provider offers a native monotonic fencing token. The adapter supplies it from its own counter or version, and the store receiving the write must reject an older token. |
| Durable work queue with redelivery and DLQ | SQS (visibility timeout, redrive policy) | Pub/Sub (ack deadline, dead-letter topic) | Service Bus (peek-lock, max delivery count) | Delivery is at-least-once on all three; duplicate-suppression windows differ and are not relied on. |
| Ordered partition | SQS FIFO message group | Pub/Sub ordering key | Service Bus session | A poison message blocks its group on SQS FIFO until it moves to the DLQ; on Pub/Sub the ordering key's tail is redelivered; Service Bus dead-letters it and moves on. |
| Model quota | Per-model, per-region RPM/TPM limits | Per-model quota or provisioned throughput | Per-deployment TPM/RPM | The framework's quota is an estimate refunded to actual usage. How Azure OpenAI counts `max_tokens` against TPM (reserved up front or actual) is not settled here; no vendor-specific rule is assumed. |
| Bounded compute and scale-out | ECS service auto scaling | Cloud Run concurrency and max instances | Container Apps replicas with KEDA | Scale signals differ; the in-flight and backlog signals are the portable ones. |
| Queue depth and age metric | SQS oldest-message age | Pub/Sub oldest unacked message age | Service Bus has no native oldest-message-age metric; derive it from the enqueue time of a peeked message | Alarm on age where it exists, on depth and derived age where it does not. |
| Termination grace (drain bound) | ECS 30 s default, configurable up to 120 s | Cloud Run about 10 s | Container Apps 30 s | `drain_timeout_seconds` must be shorter than the platform's grace; set the grace per platform. |

### 8.1.7 Failure and Blast-Radius Annotations

| What saturates | Protected by | What is not affected |
|---|---|---|
| One tenant's burst | Per-tenant rate limit, `tenant_concurrency` permit, per-tenant quota | Other tenants' requests; their permits remain available |
| Model provider throttling | Tier 2b circuit, bounded permit and quota waits, refund on failure | Work that does not call the model (deterministic tool calls, cache hits) |
| One tool or MCP dependency | That dependency's bulkhead, circuit and retry budget | Other tool dependencies, RAG and LLM-only paths |
| Vector index or RAG pool | Pool bound and single-flight on identical retrievals | Tool and LLM-only paths |
| System-of-record database | Not isolated — shared by design. Protected by caps: `worker_concurrency ≤ db_pool_size`, fleet connections ≤ the database's connection limit | Nothing is independent here; this is the one saturation point to size explicitly |
| Preprocessing burst (audio, documents) | Separate preprocessing capacity and input size limits | Text requests, which hold no preprocessing slot and no inference permit while a transcription runs |
| One poison message in an ordered partition | Max delivery count, DLQ, immediate `FAILED_FINAL` for deterministic errors | Other partitions; ordering within the stalled partition is the cost |
| Scheduled repair (sweeper, reconciler) | Single leader by lease; repair pauses if the leader is lost | Live request traffic; only stuck outbox entries and parked outcomes wait |

### 8.1.8 Graceful Shutdown

Scale-in and deploys send a termination signal, and the platform kills the process after a fixed grace period. A tier drains in that window: it stops accepting work, lets in-flight work finish for at most `drain_timeout_seconds`, flips readiness so the load balancer stops routing, and returns unfinished queue messages. The in-flight work at kill time is what lease expiry and reconciliation recover, so the drain bound must be shorter than the grace period on each platform (table in 8.1.6).

## 8.2 Governance Matrix — SCP Rules Derived from Abstract Contracts

The abstract contracts in E2A/A2C/P0 generate specific SCP (Service Control Policy) rules. Every @abstractmethod requirement in the framework has a corresponding infrastructure enforcement at the landing zone level.

|                                                     |                                                                               |                                                                              |
|-----------------------------------------------------|-------------------------------------------------------------------------------|------------------------------------------------------------------------------|
| **Abstract Contract**                               | **SCP Rule Derived**                                                          | **Effect on Non-Compliant Resource**                                         |
| _validate_<agent_name>() — registered per agent on BaseValidationService | Deny ECS task creation without /health endpoint defined in task definition    | ECS task definition rejected at registration time                            |
| _apply_policy() — governance before business logic | Deny Lambda creation without resource-based policy tagging owner + costcenter | Lambda function creation blocked; deploy pipeline fails                      |
| __ensure_idempotency() — fixed private            | Deny SQS queue creation without redrive policy (DLQ required)                 | SQS queue creation rejected in all workload accounts                         |
| _evaluate_output() — quality gate                  | Deny ECS service update if CloudWatch SLO alarm is in ALARM state             | Blue/green deployment blocked until SLO recovers                             |
| _fallback() — degraded path required               | Deny ALB creation without a fixed-response action on 5xx                      | ALB listener rule must include fallback response; creation blocked otherwise |
| P0: APPROVED_RUNTIMES list                          | Deny ECR image pull if image is not in approved base image list               | CodePipeline: Trivy base image scan blocks non-approved base images          |
| G2C: GeneratorCriticAgent score ≥ 0.75              | Deny CodePipeline approval stage bypass; critic score must be in artifact     | Manual approval stage requires critic_report.json with score ≥ 0.75          |
| BaseLLMAgentService pod semaphore + autoscaler | Deny deployment of inference pods lacking an autoscaler definition and semaphore setting | Admission controller (OPA Gatekeeper / Kyverno) |
| __sanitize_prompts / DLP — network isolation | Deny direct egress from compute pods to public model APIs; all model traffic via private endpoints | SCP / VPC Service Controls / Private Link + egress allow-list |
| _apply_kv_caching — tenant-scoped handle | Require cache and KV handles to be tagged and keyed by tenant_id | KMS key policy + IAM condition keys on cache handles |
| __admit_quota — rate limiting | Deny model-provider credentials to any role other than the Inference Gateway task role | IAM role boundary + security-group egress lockdown |
| Semantic cache keyspace B | Deny cache clusters without encryption in transit/at rest and tenant-scoped keyspaces | SCP + parameter-group policy |
| validate_capacity() — scaffold-compliance gate | Deny promotion of a deployment whose pool, concurrency, lease or drain settings violate the capacity equations | CI/CD gate on the scaffold-compliance stage; the pipeline fails before deploy |

## 8.3 Multimodal Ingestion Tier — Speech, Document, and Vision Model Routing

The LLM-only path (3.1.4) accepts audio, document, and image input in addition to text. Inference over raw tenant content belongs in the Private VPC, never the public edge or a data-only perimeter — the same rule that already places the Semantic Router and Semantic Firewall in Tier 2 (Private Methods = Private Subnets, 9.1) — so modality detection, transcription, and extraction run as Tier 2 compute, in the same private subnet as BaseAgent, not as a public-facing service.

### 8.3.1 Ingestion Path

- Client uploads audio/document/image via a presigned URL directly to an isolated intake bucket (S3 / Cloud Storage) — the object never transits the agent tier as a raw payload.

- A Tier 2 preprocessing step picks up the object reference, not the bytes, and runs speech-to-text (Amazon Transcribe / Google Speech-to-Text) or document extraction (Textract / Document AI) as an async job — the same queue-and-DLQ pattern already used for tool calls, not a new delivery mechanism.

- Vision-capable models take the image reference directly — no separate image-description hop unless the selected model is text-only.

- Duration and page limits are enforced before the preprocessing job starts, the same NFR-violation pattern already used for latency — reject at the edge of Tier 2, not after paying for a transcription or extraction call.

### 8.3.2 Placement in the Landing Zone

The intake bucket sits in the Data & Messaging Perimeter (Tier 3), matching how tool payloads are already isolated (3.1.3). The preprocessing step and model routing both run in the Private VPC (Tier 2) — the same subnet as BaseAgent, BaseRAGPipeline, and the Semantic Router/Firewall. No new network zone, IAM boundary, or SCP rule is required — this is a new compute role inside an existing tier, provisioned the same way the Knowledge Tier already is (3.1.3). The fallback path (3.1.4) needs nothing here — it never leaves Tier 2. Preprocessing has its own capacity: it runs on a worker pool sized apart from the Inference Gateway's permits, bounded by the duration and page limits above, so a burst of large audio or documents saturates preprocessing first and never consumes the permits that text requests need.

# 9. Architectural Principles — The Mapping Codified

## 9.1 Seven Principles of the Framework-to-Landing-Zone Mapping

> Principle 1 — Governed Entry Points = Governed Ingress (E2A v1.2; was "Single Entry Point = Single Ingress"). A framework class exposes a public method per genuine capability — its own caller or trigger, its own guarantees — and every one runs the same governed lifecycle; usually that is one method. A cloud zone exposes routes only through its governed ingress (gateway, load balancer, WAF), every route behind the same authentication and policy. A public method that is a shortcut to a hook is an ungoverned back door, exactly like a route that bypasses the gateway: an architecture violation in both contexts. `e2a.conformance` (rules R1–R3) checks the code side as policy-as-code, as SCPs check the cloud side.

> Principle 2 — Abstract Contract = Service Control Policy Every @abstractmethod in the framework is a required NFR. Every required NFR has a corresponding SCP rule that blocks non-compliant resource creation. Framework enforcement at code time + SCP enforcement at infrastructure time = double-lock governance.

> Principle 3 — Inheritance = Environment Promotion Abstract base class → DEV. First concrete override → QA (adds quality gates). Second override → PROD (adds full SCPs, FinOps routing, production model). Environment differences are expressed as protected method overrides, not as environment-specific infrastructure forks.

> Principle 4 — Private Methods = Private Subnets Private framework methods are inaccessible from outside the class. Private cloud subnets are inaccessible from outside the VPC/tier. Both encode the same invariant: infrastructure primitives (file I/O, LLM calls, DB writes) are never directly accessible from the public interface.

> Principle 5 — CriticAgent = Deployment Gate The CriticAgent runs after every agent/workflow execution and blocks delivery if score < threshold. This is architecturally identical to the CloudWatch SLO alarm blocking ECS deployments, the RAGAS gate blocking CI/CD pipeline progression, and the tfsec scan blocking Terraform apply.

> Principle 6 — NFR-First = Infrastructure-First A2C's NFR-First methodology mandates: scaffold → IaC → observability → CI/CD → NFRs → business logic. Cloud landing zone provisioning follows the same sequence: account → network → monitoring → pipeline → security → workload. Business logic is built last in both paradigms, on a production-ready foundation.

> Principle 7 — G2C Self-Reference = Platform Eats Itself G2C generators are E2A-governed agents. The platform account is provisioned by the same Terraform modules it uses to provision workload accounts. The governance layer must itself be governed. The meta-level principle is identical across both dimensions: recursive self-governance.

## 9.2 What E2A v1.2 adds to the mapping

| v1.2 contract | Landing-zone equivalent |
|---|---|
| Governance **stages** in order (capacity, token budget, sandbox, firewall; approval after the facts are read; redaction on egress), each refusal typed | The ingress filter chain: rate limiting and quotas, WAF and guard models before any backend is touched; a human-approval step in the orchestration service; DLP on egress. A typed refusal is the 429 / 403 with a reason code. |
| `io_read` / `io_modify` accessors; tools marked `material` | Separate read-only and write IAM roles per service; a write role reachable only from the step that commits, always with an idempotency key. |
| `RequestContext` created once (tenant, correlation, deadline, settings) | Request-scoped headers set at the edge (tenant claim, `traceparent`, deadline) and configuration resolved from the parameter store once per request. |
| Declared workflow **steps** with one claim; `resume()` from a checkpoint | A durable orchestration (Step Functions / Workflows / Durable Functions) with a wait-for-callback task; the checkpoint is its persisted execution state, decided once. |
| `e2a.conformance` in CI | Policy-as-code in the pipeline (OPA, tfsec, SCPs), applied to the code tier. |

## 9.2 What This Architecture Enables

- A developer submits a GeneratorRequest. G2C generates the abstract class, scaffolds the project (P0), generates the microservice code + IaC + CI/CD (A2C), and validates output quality (GeneratorCriticAgent). Total time: minutes. Manual equivalent: days to weeks.

- Every generated project is production-ready by construction: /health endpoint, structured logging, idempotency, circuit breaker, Dockerfile (non-root), Makefile — all enforced by the abstract contract, not by developer memory.

- Every cloud resource is SCP-governed from day one: no public S3, no root account access, DLQ required on SQS, /health required on ECS tasks — enforced at the AWS Organizations level, derived directly from abstract class contracts.

- Environment promotion is expressed as a configuration change on the same abstract class, not as a fork of infrastructure code. DEV → QA → PROD differences are captured in protected method overrides and config files, not in duplicate Terraform stacks.

- The complete platform is auditable from a single source of truth: GeneratorRequest → ScaffoldResult → DevRequest → GeneratorResult → cloud resources. Every step has a trace_id and structured log entries. CloudTrail captures the cloud resource creation. The full lineage from specification to deployed infrastructure is traceable.

## 9.3 Document and Repository Map

![E2A document and repository relationships across the three execution profiles](images/related_docs.png)

*Document and repository relationships across the three E2A execution profiles: Agentic, Deterministic CQRS and AI-DLC.*

# 10. Portfolio Application — Three Projects on This Architecture

The three active portfolio projects directly instantiate this cloud landing zone architecture. Each project maps the framework class hierarchy to a specific cloud topology, demonstrating the thesis across different domain contexts.

|                                   |                                            |                                                           |                                                                                                                                                                                                                             |
|-----------------------------------|--------------------------------------------|-----------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Project**                       | **Framework Stack Applied**                | **Landing Zone Pattern**                                  | **Key Architectural Demonstration**                                                                                                                                                                                         |
| **payment-reconciliation-engine** | Deterministic matching and E2A exception triage | AWS or GCP | Conditional transactions and ledger idempotency govern adjustments. |
| **order-to-cash-agentic-ai** | Governed specialist workflow | GCP | O2CWorkflow uses E2A Steps and Route with one claim. |
| **financial-settlement-platform** | G2C → E2A → A2C → P0 + Java 21 Spring Boot | EKS + RDS + ElastiCache + Python G2C generators           | Java abstract class (BaseSettlementAgent) as landing zone blueprint; REF_ELEM_KEY idempotency as private method pattern; SAP TM financial integrity controls mapped to DynamoDB conditional write + UNIQUE INDEX invariant. |

> **PORTFOLIO EFFICIENCY CLAIM**
>
> Efficiency Narrative: Each project is rebuilt on main using the G2C framework stack (G2C → E2A → A2C → P0), with the original implementation preserved in a legacy branch. This enables concrete before/after efficiency measurement: manual hours vs. framework-accelerated hours per project. The legacy branch IS the counterfactual for the framework thesis.

Subham Gupta · Staff Architect & AI Architect · github.com/subhamviky

E2A / A2C / P0 / G2C Framework Stack · June 2026

## Optional adaptive workloads

Treat AWS, Azure and GCP infrastructure mappings above as platform building
blocks. Validate the application, region, store and model combination before
claiming equivalent adaptive behavior.

| Boundary | Implementation and evidence |
|---|---|
| Agent host and native inference | An application may host the optional orchestration package alongside E2A. Use the existing native provider profiles for model calls. Provider SDK replay and emulator evidence is profile-specific. The finance project's synthetic GCP evaluation has its own release record. |
| Conversation history | The Python contract has in-memory and Firestore implementations. Firestore contract CI is emulator-backed. Existing AWS and Azure stores for claims, leases or messaging do not establish conversation adapters. |
| Identity and access | Resolve workload and actor identity at ingress. Tenant and participant authorization, scoped reads, tool grants and redaction apply at application boundaries. Keep credentials in configured secret stores. Keep transport allowlists and service entitlements in the deployment configuration. |
| Budgets and concurrency | Configure model admission, quotas, deadlines and per-turn budgets separately. A local admission namespace coordinates only one process. Separate workers can both infer before a stale conversation append is refused. |
| Authoritative state | Persist claims, approvals and checkpoints independently. Durable outbox and broker behavior follow their own contracts. Keep original effect keys and correlate request, approval, execution and readback evidence across services. |
| Recovery, cost and rollback | Exercise throttling, retries and ambiguous outcomes with offline and emulator fixtures first. Keep release pins aligned within each consumer. Disable adaptive entry points to roll back while preserving claims and audit evidence. Measure token and operating costs before extending budgets. |

[Compatibility and rollback](adaptive-compatibility.md) ·
[Provider evidence and limitations](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/CHALLENGES.md)
