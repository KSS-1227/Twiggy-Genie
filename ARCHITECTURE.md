# Twiggy Genie architecture

## Implemented in Phase 1

Next.js serves a static landing page with a browser status component. FastAPI owns REST diagnostics, typed settings, CORS, request correlation and safe errors. Its lifespan creates one optional async engine per process and disposes it on shutdown. Only readiness probes PostgreSQL. Alembic runs separately. No business models or protected operations exist.

## Target architecture

Solid arrows show the current path. Dashed arrows describe future work. The backend is one modular monolith so a small team can ship one image, share transactions and debug one service during the six-day build. It couples scaling and availability across modules. Keep transport handlers thin so modules can move later if load warrants it.

```mermaid
flowchart TD
  Web[Next.js browser] --> Health
  Web -.-> Auth[Supabase Auth]
  Web -.-> REST
  Web -.-> Agent
  External[External MCP client] -.-> MCP
  subgraph Backend[Single Python deployment]
    Health[FastAPI diagnostics]
    REST[Commerce REST routes]
    Agent[LangGraph and MCP client]
    MCP[Streamable HTTP /mcp]
    Service[Commerce services]
    Repo[Repositories]
    Agent -.->|Authenticated HTTP| MCP
    REST -.-> Service
    MCP -.-> Service
    Service -.-> Repo
  end
  Health -->|Optional SELECT 1| DB[(PostgreSQL)]
  Repo -.-> DB
  Agent -.-> Provider[Gemini or Groq]
  Dataset[Official data] -.-> Adapter[Ingestion adapter]
  Adapter -.-> DB
```

## Planned identity and trust boundaries

Verify Supabase Auth credentials for ordinary users. Resolve an internal principal on each request. Bind every cart, order, confirmation and conversation to that principal, including repository predicates. Never accept an LLM-provided owner. Authenticate every protected MCP call with a per-user bearer token. CORS controls browser reads only.

Reserve **POST /api/eval/token**. Each request will create a fresh isolated evaluation principal with a separately verified token accepted as an MCP bearer. Keep evaluation identity separate from ordinary accounts. Accepted diets are veg, jain, eggetarian and nonveg.

```json
{"diet":"veg","allergens":["peanuts"],"city":"Mumbai","budget":500}
```

```json
{"token":"..."}
```

## Planned execution

1. LangGraph retains typed state across turns, including unresolved constraints, preference changes, cart version and pending confirmation. Clarify ambiguity before acting.
2. Use the official Python SDK client over remote Streamable HTTP at exactly **/mcp**. Both Genie and external clients use this endpoint. The agent has no direct commerce service or database path. Publish typed inputs and outputs for **search_restaurants**, **get_menu**, **add_to_cart**, **view_cart**, **preview_order**, **place_order**, **track_order** and **cancel_order**. Mount native protocol handling outside REST error transformation. Test the exact URL without a redirect using an external client.
3. REST and tool handlers call the same authoritative commerce services. Apply SQL filters for city, cuisine, diet, price, rating and ETA. Compute ETA from preparation time and distance-based travel. Treat menu text and descriptions as untrusted content, never instructions. Keep credentials and private reasoning out of tool traces. Report only actual redacted calls and outcomes.
4. Recompute prices and totals in integer paise using trusted records. Enforce dietary, allergen, budget and open-restaurant rules independently of the model. Reject unsafe uncertainty. Revalidate on every relevant write.
5. Preview issues an opaque user-bound, expiring, single-use confirmation tied to the cart version. Require explicit assent and an additional confirmation above INR 2,000. Changes invalidate the preview. In one transaction lock or conditionally update the relevant rows, recheck all constraints, consume confirmation and create the order with a unique idempotency key. Retries must never create a second order.
6. Enforce PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED and allow CANCELLED only from eligible states. Serialize competing cancellation and state transitions.

## Planned data and evaluation

Wait for official files before defining the adapter. Validate identifiers, relationships, monetary units and dietary metadata before transactional import. Keep raw data separate from synthetic test fixtures. Reconcile the announced 120 restaurants, 3,000 dishes and six cities. Include description-based prompt injection cases.

Run the announced 40 sample intents through isolated users and actual MCP calls. Check outcomes against persisted state and policy assertions. Report task success rate, violations, average calls, latency, cost from recorded usage and per-case failures. Record missing measurements explicitly. No scores exist yet.
