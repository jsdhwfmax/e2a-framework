# Architecture journey: enterprise invariants across runtimes

E2A did not start as a technology survey. It started from a question: **which architectural responsibilities of a well-run enterprise system survive a change of runtime, and which ones change fundamentally?** Three runtimes are compared here: a managed enterprise application server (a model-driven business-object framework, from publicly documented concepts), independently deployed cloud services (Spring Boot, FastAPI) and an LLM-driven agent.

## Why I wrote this

I spent years applying one set of principles to enterprise transaction processing: one owner for each fact, rules that refuse a bad change before it is saved, one effect per request, and a trail that explains what happened. My question was never "how do I translate one framework into another". It was whether those principles were still *useful* when the runtime, the infrastructure, the language and the consumer all changed, and the consumer became a model that chooses its own actions.

Most of what I built to find out are spikes and small projects, on synthetic data. I used AI assistants heavily to explore unfamiliar ground, and I checked what they produced against the principles above rather than the other way round. That question is why E2A exists, and these documents are my attempt to answer it with reasoning, code and evidence, including where the answer is "not established".

This series is the reasoning behind the framework. The code, tests and cloud drills are the evidence; start with the [E2A README](../../README.md) if you want those first.

| # | Document | What it answers |
|---|---|---|
| 1 | [Invariants across runtimes](01-invariants-across-runtimes.md) | What stays the same, what changes, and where the correspondence stops. The technical centrepiece. |
| 2 | [From deterministic to probabilistic](02-deterministic-to-probabilistic.md) | What an LLM-driven consumer changes, and what must stay deterministic. |
| 3 | [The journey: spikes, frameworks, completed projects](03-journey.md) | How the framework emerged, what was rebuilt on it, and what is and is not validated. |
| 4 | [Production engineering transferability](04-production-engineering-transferability.md) | The operational side: background jobs, asynchronous decoupling, scheduling, capacity, concurrency, recovery. Where each carries over, where it stops, and whether it is implemented here. |
| 5 | [Managed-service finance case study](05-managed-service-composition-case-study.md) | Compare managed and custom options while keeping material authority in finance. |
| 6 | [Abstraction restraint](06-abstraction-restraint-and-design-tradeoffs.md) | Identify when shared contracts pay for their cost and when to simplify. |

## Scope and honesty

Four kinds of evidence are kept apart throughout: professional production experience (stated at profile level), transferable architectural reasoning, independent implementation validation (code, tests, a real cloud deployment, live-model evaluations on synthetic data) and unvalidated production characteristics, which are not claimed. See [document 4](04-production-engineering-transferability.md).

- **Public concepts only.** The managed stack is described through generic, publicly documented concepts (declarative data models, behavior definitions, actions, determinations, validations, managed business objects, the update-task and commit model). Nothing here describes any employer's internal systems, code or practices.
- **Architectural validation, not production experience.** Everything built on E2A runs on synthetic data, on non-production workloads. Where a repository states a result (a recovery time, a pass rate), the document links to it.
- **Correspondence, not identity.** A determination is not an event handler, and a business object is not a microservice boundary. Each mapping says where it breaks.

## The names used

Frameworks: [E2A](https://github.com/subhamviky/e2a-framework) (runtime), [A2C/G2C/P0](https://github.com/subhamviky/a2c-framework) (generation), [e2a-managed-providers](https://github.com/subhamviky/e2a-managed-providers) (model providers), [capability-oriented-dsa](https://github.com/subhamviky/capability-oriented-dsa) (deterministic algorithms). Projects: [financial-settlement-platform](https://github.com/subhamviky/financial-settlement-platform), [payment-reconciliation-engine](https://github.com/subhamviky/payment-reconciliation-engine), [order-to-cash-agentic-ai](https://github.com/subhamviky/order-to-cash-agentic-ai), [enterprise-finance-genai-assistant](https://github.com/subhamviky/enterprise-finance-genai-assistant).
