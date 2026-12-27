# Twiggy Genie architecture

Twiggy Genie simulates food ordering. The browser, Chat Genie and external MCP clients all use the same backend services for catalogue searches, cart changes and checkout.

```mermaid
flowchart LR
  Browser --> Web["Next.js on Vercel"]
  Web --> API["FastAPI on Railway"]
  Client["External MCP client"] --> MCP["Railway /mcp"]
  API --> Auth["Supabase Auth"]
  API --> Graph["LangGraph"]
  Graph --> Model["Groq or Gemini"]
  Graph -->|Loopback HTTP| MCP
  API --> Services["Catalogue, cart and checkout"]
  MCP --> Services
  Services --> DB[("Supabase PostgreSQL")]
  Graph --> DB
  Worker["Order simulator"] --> DB
```

## Authentication and data ownership

The [Next.js proxy](frontend/src/app/api/genie/%5B...path%5D/route.ts) keeps access and refresh tokens in HTTP-only cookies, checks the origin of mutations and forwards authenticated requests. Regular users sign in through Supabase. The [identity service](backend/app/services/identity.py) verifies the token and confirmed account. The competition endpoint `POST /api/eval/token` issues an expiring bearer token for an isolated evaluation account. Issuance is rate-limited and the database stores a digest of the token.

The backend derives the user identity from authentication. Conversations, carts, confirmations and orders are scoped to their owner. Group access requires membership. [Database models](backend/app/models/__init__.py) define the relationships, and [Alembic migrations](backend/migrations/versions/) manage schema changes.

## Chat and MCP

1. [The workspace](frontend/src/components/workspace.tsx) sends a message to `/api/genie/chat/stream`. The proxy forwards it to [FastAPI](backend/app/api/routes/chat.py), which checks conversation ownership and uses the client message ID to recognize retries.
2. [LangGraph](backend/app/agent/workflow.py) loads the conversation and active cart constraints. It handles recognized commands and pending choices directly. For other requests, the [intent provider](backend/app/agent/provider.py) extracts a structured intent. Groq is the default. Gemini is an optional provider selected through configuration. Retries use the selected provider.
3. The agent merges preferences, resolves changes and decides whether to ask a question or act. A budget increase requires an explicit amount. The async resolver saves authorized changes through the cart service before search or cart operations. A rejected quantity stays with its cheaper-option offer.
4. [Agent actions](backend/app/agent/actions.py) use the [MCP client](backend/app/agent/transport.py) to discover and validate tool schemas. The [server](backend/app/mcp_server/tools.py) exposes 14 tools over authenticated Streamable HTTP. External clients use the public `/mcp` URL. The Railway entry point connects Genie to the same endpoint over loopback.
5. The agent saves the updated conversation state and messages in PostgreSQL. The browser receives progress, tool results and the final response through server-sent events (SSE).

For example, “Add Chinese dishes” and “Chinese add kro” match a cuisine in the catalogue. Genie offers eligible dishes and leaves the cart unchanged. “First dish” selects one item from that offer. The agent checks the cart version and proposal expiry before acting.

## Voice ordering in English and Hinglish

On supported browsers, the [voice controls](frontend/src/components/voice.tsx) use built-in speech recognition. Users select **EN / Hinglish** (`en-IN`) or **Hindi** (`hi-IN`) and tap the microphone to start. The transcript appears in the chat box for review and editing. Users send it themselves and can type instead if microphone access is denied or recognition is unavailable.

Genie processes the submitted text through the same chat workflow as typed messages. For example, “Make it two” and “Isko do kar do” both request a total quantity of two for the referenced item. The same cart checks and explicit checkout approvals apply. Supported browsers can also read Genie’s responses aloud using speech synthesis.

## Catalogue and checkout

The [importer](backend/app/ingestion/) loads the official catalogue. Restaurant descriptions stay in storage and are excluded from agent-facing results. [Catalogue search](backend/app/services/catalogue.py) and [cart validation](backend/app/services/cart_rules.py) enforce availability, opening hours, diet, allergen exclusions, prices, quantity and spending limits. Missing or ambiguous allergen information fails the safety check. [Delivery estimates](backend/app/services/delivery.py) use the resolved location, travel time and preparation time. The cart uses the longest preparation time among its items.

The [checkout service](backend/app/services/checkout.py) snapshots the cart, verified prices and delivery destination. The [agent checkout controller](backend/app/agent/checkout.py) encrypts the confirmation ID in conversation state and keeps it out of model input and public traces. Placement requires a separate user approval. Totals above ₹2,000 require a second acknowledgement of the exact amount.

Cart edits invalidate pending approvals. Under lock, placement checks ownership, cart version, expiry and the current snapshot. It creates the order and consumes the confirmation in one transaction. The [order simulator](backend/app/services/lifecycle.py) advances delivery states. PostgreSQL stores the history and the browser receives tracking updates over SSE.

## Group ordering

The [group API](backend/app/api/routes/groups.py) tracks each participant's items and enforces a single restaurant. The [group page](frontend/src/components/group.tsx) polls every two seconds and displays the selected restaurant, participant subtotals, group total and budget balance.

A new group starts with the host's saved profile budget. Only the host can change the group limit. Edits use a version check and leave the profile unchanged. The group shows any shortfall and lets the host update the budget or edit the basket.

Transfer requires explicit host approval, the reviewed version and total, and an empty personal cart. The transaction uses the group budget in place of the personal cart's previous spending limit and retains the host's delivery constraints. It links the cart to the group, closes the group and revokes its invitation. A failed transfer leaves both carts unchanged.

[Cart validation](backend/app/services/cart.py) reconstructs allocations from server-held membership records. Transfer, preview and placement recheck each participant's diet and allergens against their own items. The host's authorized budget applies to the combined total. The final order snapshot preserves participant attribution. Transfer still requires a separate checkout preview and approval.

## Deployment configuration

- **Railway** — The [repository-root configuration](railway.toml) uses `backend/Dockerfile` and starts `app.main`. The [backend-root configuration](backend/railway.toml) uses `Dockerfile` and starts [app.railway](backend/app/railway.py), which binds the assigned port and configures the public MCP host and loopback address. Match the configuration to the service root. Check `/api/ready` for database connectivity. The connection pool allows three persistent and five overflow connections per engine.
- **Backend settings** — Set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `FRONTEND_URL` and `CORS_ORIGINS`. Use the exact HTTPS frontend origin for the latter two. Use `MIGRATION_DATABASE_URL` for Alembic. Enable `EVAL_ENABLED` for competition testing and `ORDER_WORKER_ENABLED` for simulated delivery. Keep `DEBUG=false`.
- **Model settings** — For Groq, use `LLM_PROVIDER=groq`, `LLM_MODEL=openai/gpt-oss-120b` and `GROQ_API_KEY`. For Gemini, select `LLM_PROVIDER=gemini`, set `GEMINI_API_KEY` and choose a compatible model. Keep provider credentials on the backend.
- **Vercel** — The [root configuration](vercel.json) runs the build in `frontend`. Set `API_URL` and `NEXT_PUBLIC_API_URL` to the Railway HTTPS origin. The latter is public. Set the Vercel origin as the Supabase Auth Site URL and allow the sign-in redirect.
