# Adaptive orchestration roadmap

Each phase has a gate. This diagram records the design sequence from the roadmap illustration. The release notes below describe the shipped scope.

```mermaid
flowchart TD
    P1["1. E2A core additions<br/>Async reads, routing, conversations and provenance"]
    P2["2. e2a-orchestration below the ports<br/>Original proposal for model and retrieval adapters"]
    P3["3. Read-only adaptive spike<br/>Governed model, bounded evidence loop and finance reference"]
    P4["4. Generators, examples and Java<br/>Original consumer adoption plan"]
    P5["5. Custom graph step, only on demand<br/>Explicit graph state or recovery inside one workflow step"]
    P1 --> G1{"Core regression and neutrality checks"}
    G1 --> P2
    P2 --> G2{"Port contracts and compatibility checks"}
    G2 --> P3
    P3 --> G3{"Golden, trajectory, red-team and deadlock checks"}
    G3 --> P4
    P4 --> G4{"Default scaffold has no adaptive imports"}
    G4 -. Named workload .-> P5
    P5 --> G5{"Approval and commit stay in the governed workflow"}
```

## Release status

- **Core and optional orchestration.** The current released pairing is orchestration v0.4.1 with core v1.18.0. The earlier v0.4.0/v1.17.0 and v0.3.2/v1.16.1 pairings remain available. The extension ships a governed model adapter and authorized retrieval tool integration. The generic LangChain model-service, embedding and vector-index adapters in the original proposal remain separate design ideas. [Orchestration v0.4.1](https://github.com/subhamviky/e2a-orchestration/releases/tag/v0.4.1) · [Core v1.18.0](https://github.com/subhamviky/e2a-framework/releases/tag/v1.18.0) · [Orchestration design](https://github.com/subhamviky/e2a-orchestration/blob/main/docs/design/E2A_ORCHESTRATION_DESIGN.md)
- **Adaptive consumers.** The finance reference exercises the read-only path. A2C has opt-in adaptive scaffolding and a versioned direct source read. The generator, O2C and Java items in phase 4 describe the original adoption plan. For verified combinations and release limits, see [adaptive compatibility](adaptive-compatibility.md).
- **Conditional graph step.** LangChain agents already use LangGraph internally. An application-authored graph step is deferred until a named workload needs graph state or recovery beyond the existing agent and workflow paths. Approval and commits belong to the governed workflow. [Orchestration runtime guidance](https://github.com/subhamviky/e2a-orchestration#read-only-integration)
