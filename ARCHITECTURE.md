# Architecture

```mermaid
flowchart LR
  Browser --> Web[Vercel Next.js]
  Web --> API[Railway FastAPI]
  Client[External MCP client] --> MCP[Railway /mcp]
  API --> Auth[Supabase Auth]
  API --> Graph[LangGraph]
  Graph --> Groq
  Graph --> MCP
  MCP --> Services[Catalogue, cart and checkout services]
  API --> Services
  Services --> DB[(Supabase PostgreSQL)]
  Worker[Order simulator] --> DB
```

The Next.js proxy keeps access and refresh tokens in HTTP-only cookies, checks the origin on mutations and forwards authorized requests to FastAPI. Regular users authenticate through Supabase. Evaluation tokens are opaque, rate-limited at issuance, stored as digests and checked for expiration. Conversations, carts, confirmations and orders are scoped to their owner. Group membership gates reads and writes. Versioned mutations and row locks protect shared carts. Explicit host transfer requires an empty personal cart and repeats participant and host validation in one transaction.

LangGraph interprets requests and tracks conversation constraints. Groq assists intent classification. The agent calls typed tools through an authenticated Streamable HTTP MCP session on the backend loopback address. Catalogue descriptions remain stored as data and are excluded from agent-facing results. Catalogue policy and cart services enforce restaurant availability, diet, declared allergens, quantity, price and spending limits using database records.

Checkout snapshots the cart, delivery destination and verified prices. Placement checks the authenticated owner, current cart version, expiry and approval state under lock. Totals above ₹2,000 require an additional acknowledgement of the amount. Successful placement consumes the confirmation transactionally. Cart changes invalidate pending approvals.

Chat and order updates use SSE through the frontend proxy. PostgreSQL holds orders and status history. A background worker advances simulated delivery states. The browser polls group carts for shared updates.

## Deployment configuration

Use backend as the Railway service root with its Dockerfile and explicit service settings. Generate a public domain before starting. The Railway entry point binds the assigned PORT, runs one application worker and restricts MCP hosts to the assigned public domain and loopback. The readiness probe uses /api/ready. Database pooling allows three persistent and five overflow connections per engine.

Configure DATABASE_URL, SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, GROQ_API_KEY, LLM_PROVIDER=groq, LLM_MODEL=openai/gpt-oss-120b, EVAL_ENABLED=true, ORDER_WORKER_ENABLED=true and DEBUG=false on Railway. Set FRONTEND_URL and CORS_ORIGINS to the exact HTTPS frontend origin. Use MIGRATION_DATABASE_URL for Alembic. Keep the worker continuously available within the authorized hosting plan.

Use frontend as the Vercel project root. Set API_URL and NEXT_PUBLIC_API_URL to the Railway HTTPS origin before building. The latter is public. Configure the Vercel origin in Supabase Auth as the Site URL and permitted redirect. The production confirmation redirect and authenticated session refresh were verified. The backend runs on Railway trial credits. Service availability through January 31, 2027 is unverified.
