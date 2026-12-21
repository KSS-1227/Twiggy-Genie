# Initial decisions

The first two choices guide the foundation. The remaining decisions apply when their features are built.

| ADR | Choice and reason | Consequence |
| --- | --- | --- |
| 01 | A modular monolith keeps one deployment and shared transaction boundaries within the competition schedule. | API, agent and MCP scale together. Revisit separate services only under measured pressure. |
| 02 | PostgreSQL supports joins, foreign keys, row locks and exact monetary values across related records. | Schema changes need reviewed migrations. A document store would move more relationship checks into code. |
| 03 | Deterministic commerce checks make safety independent of model output. | Centralize policy tests and repeat checks before commit. LLM-only checks could vary on retry. |
| 04 | MCP gives Genie and independent clients the same executable contract. | Accept a network hop and test authentication and transport failures. |
| 05 | LangGraph makes clarification, preview and confirmation distinct state transitions. | Scope state to the verified user and expire stale context. |
| 06 | Structured SQL filters directly express exact catalogue constraints. | Avoid vector indexing overhead. Free-text ambiguity needs clarification. |
| 07 | Authentication proves identity. Services authorize each resource and action. | Reject cross-user access even for a valid bearer. |
| 08 | Select the model provider by backend configuration to accommodate availability and cost. | Test provider-specific tool schemas and normalize usage accounting before switching. |
