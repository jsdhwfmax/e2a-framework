# Design documents

Detailed HLD and LLD documents for the E2A profiles and the family as a whole. Each folder holds the document as Markdown, its diagrams (PNG images plus PlantUML and Graphviz sources) and a PDF copy.

| Folder | Document | Read it for |
|---|---|---|
| [`core/`](core/E2A_FRAMEWORK_DESIGN.md) | E2A Framework — Agentic Core | Base classes, store ports, governance, observability, the inference gateway, the concurrency model |
| [`cqrs/`](cqrs/E2A_CQRS_DESIGN.md) | E2A Deterministic CQRS Profile | The command/query profile |
| [`aidlc/`](aidlc/E2A_AIDLC_DESIGN.md) | E2A AI-DLC Profile | `AIDLCPipelineOrchestrator`, admission, phases A–C, saga compensation |
| [`system/`](system/E2A_FAMILY_SYSTEM_DESIGN.md) | E2A Family System | How E2A, P0, G2C, A2C and AI-DLC fit together; claim namespaces; shared artifacts; open system-level gaps |

The P0, G2C and A2C documents are in the `a2c-framework` repository under `docs/design/`.

### Family and consumer design documents in other repositories

| Repository | Document (Markdown · PDF) | Read it for |
|---|---|---|
| e2a-orchestration | [Orchestration design](https://github.com/subhamviky/e2a-orchestration/blob/main/docs/design/E2A_ORCHESTRATION_DESIGN.md) · [PDF](https://github.com/subhamviky/e2a-orchestration/blob/main/docs/design/E2A_Orchestration_Design.pdf) | The optional adaptive LangChain evidence loop on E2A inference, logical capability reads, conversation turns and proposal dispatch |
| a2c-framework | [P0](https://github.com/subhamviky/a2c-framework/blob/main/docs/design/p0/P0_FRAMEWORK_DESIGN.md) · [G2C](https://github.com/subhamviky/a2c-framework/blob/main/docs/design/g2c/G2C_FRAMEWORK_DESIGN.md) · [A2C](https://github.com/subhamviky/a2c-framework/blob/main/docs/design/a2c/A2C_FRAMEWORK_DESIGN.md), each with a PDF in its folder | Architecture to code: bootstrap, generation and governed engineering artifacts |
| e2a-managed-providers | [Core design](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/core/E2A_MANAGED_PROVIDERS_CORE_DESIGN.md) · [PDF](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/core/E2A_Managed_Providers_Core_Design.pdf); [all provider designs](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/README.md) | Managed AI services behind E2A contracts, chosen by profile |
| e2a-managed-providers | [Concrete agents design](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/CONCRETE_AGENTS_DESIGN.md) · [PDF](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/CONCRETE_AGENTS_DESIGN.pdf) | Application specialists consuming E2A: business case to evals |
| enterprise-finance-genai-assistant | [Assistant design](https://github.com/subhamviky/enterprise-finance-genai-assistant/blob/main/docs/design/GENAI_ASSISTANT_DESIGN.md) · [PDF](https://github.com/subhamviky/enterprise-finance-genai-assistant/blob/main/docs/design/GenAI_Assistant_Design_Document.pdf) | The consuming GenAI application |
| order-to-cash-agentic-ai | [O2C design](https://github.com/subhamviky/order-to-cash-agentic-ai/blob/main/docs/design/O2C_DESIGN.md) · [PDF](https://github.com/subhamviky/order-to-cash-agentic-ai/blob/main/docs/design/O2C_Design_Document.pdf) | Governed order workflows |
| financial-settlement-platform | [Settlement design](https://github.com/subhamviky/financial-settlement-platform/blob/main/docs/design/SETTLEMENT_PLATFORM_DESIGN.md) · [PDF](https://github.com/subhamviky/financial-settlement-platform/blob/main/docs/design/Settlement_Platform_Design_Document.pdf) | Double-entry ledger, outbox, saga compensation |
| payment-reconciliation-engine | [Reconciliation design](https://github.com/subhamviky/payment-reconciliation-engine/blob/main/docs/design/RECONCILIATION_DESIGN.md) · [PDF](https://github.com/subhamviky/payment-reconciliation-engine/blob/main/docs/design/Reconciliation_Design_Document.pdf) | Deterministic matching and replay-safe resolution |

The core and family-system PDFs here predate the concrete-agent sections added to their Markdown in December 2026; read those sections in the Markdown.

All four are aligned to E2A v1.2.0 (docs release v1.2.1); the core document's Section 15 summarises what v1.2 changed. The PlantUML diagrams share `common/style.puml`; the Graphviz diagrams carry their style inline. Render with `dot -Tpng -Gdpi=220 diagrams/<name>.dot -o images/<name>.png` and `java -jar plantuml.jar -tpng -o ../images diagrams/<name>.puml`.

The Python files in `reference/` (the `e2a` package) remain the reference for line-level detail.

**Concrete-agent implementation:** The [managed-providers Concrete Agents design](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/CONCRETE_AGENTS_DESIGN.md) is the authoritative application-level HLD/LLD, with business use cases, specialist/MCP/A2A workflows, testing and evidence gates. The [core E2A design](core/E2A_FRAMEWORK_DESIGN.md) now explains how these application responsibilities realize reusable E2A contracts. The framework and the application design have separate ownership; no live managed deployment is implied.

## Current Python extensions and design snapshots

Use the [adaptive compatibility and rollout guide](../adaptive-compatibility.md),
[capability contracts](../capability-declarations.md), [adaptive roadmap](../adaptive-orchestration-roadmap.md)
and [implementation playbook](../IMPLEMENTATION_PLAYBOOK.md) alongside the HLD
and LLD below. These maintained guides cover additions after the original design
exports. The Master Abstraction Reference and versioned HLD/LLD PDFs are
architecture snapshots. Their original design decisions and version context
remain useful. Consult current release guidance before selecting an API or pin.

### Current abstraction responsibilities

| Abstraction | Framework-owned lifecycle | Application-owned decision |
|---|---|---|
| [`BaseAgent` and `LLMOnlyAgent`](../../reference/e2a/agents.py) | Governed agent lifecycle, inference entry point and application hook ordering. | Choose a deterministic operation, governed inference or investigation. Supply prompts, scoped dependencies and acceptance criteria when needed. |
| [`BaseWorkflow`, `Steps`, `Route`](../../reference/e2a/workflows.py) | Explicit step sequencing, routing and workflow recovery boundaries. | Classify material effects, install governance stages, supply stable keys and define authoritative outcome confirmation. |
| [`CapabilityRegistry` and `CapabilityReadTool`](../../reference/e2a/capability_resolution.py) | Validate versioned typed declarations, eligibility and governed reads. | Register trusted bindings and derive live grants. The model can suggest a capability and arguments. |
| [`LocalAgentDelegate`](../../reference/e2a/agent_invocation.py) | Bound in-process read-only delegation and share trusted scope. | Select vetted specialists, limit data access and decide how unavailable or partial evidence is handled. |
| [`RequestContext`, `ReadAccess`, `ModifyAccess`](../../reference/e2a/context.py) | Carry context and provide distinct read and material access boundaries. | Resolve identity, register services, enforce operation entitlements and handle an unknown effect. |
| [`TurnBudget`](../../reference/e2a/adaptive.py) and [`ConversationStore`](../../reference/e2a/conversation.py) | Reserve bounded resources and expose versioned conversation persistence. | Choose budget and retention policy. Keep specification, approval, ledger and workflow state in their authoritative services. |

Reusable contracts serve existing use cases. Applications can call a plain
function or existing cloud SDK where it meets the business and operational
requirements. [Abstraction trade-offs](../architecture-journey/06-abstraction-restraint-and-design-tradeoffs.md)
