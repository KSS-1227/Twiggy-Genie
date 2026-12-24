# Twiggy Genie

Twiggy Genie is a simulated food-ordering application for six Indian cities. Browse 120 restaurants and 3,000 dishes, ask Genie for suggestions in English or Hinglish, share a group cart, and track confirmed orders. Supported browsers offer editable speech input and spoken replies. All prices are in INR.

## Service addresses

Open [Twiggy Genie](https://twiggy-genie-fawn-seven.vercel.app), check [backend readiness](https://backend-production-97372039.up.railway.app/api/ready), or connect an authenticated MCP client to [the public MCP endpoint](https://backend-production-97372039.up.railway.app/mcp). Locally, open [the frontend](http://localhost:3000). The backend listens at http://127.0.0.1:8000 and serves Streamable HTTP at the exact path /mcp.

## Run locally

Use Python 3.12, uv, Node 24, npm and PostgreSQL. Place the official dataset in twiggy_genie_v1 at the repository root. Copy backend/.env.example to backend/.env. Set DATABASE_URL, MIGRATION_DATABASE_URL, SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY for your project. Set LLM_PROVIDER=groq, LLM_MODEL=openai/gpt-oss-120b and GROQ_API_KEY. Set MCP_SERVER_URL=http://127.0.0.1:8000/mcp. Keep private credentials on the backend.

From backend:

    uv sync --locked
    uv run alembic upgrade head
    uv run python -m app.ingestion import ../twiggy_genie_v1
    uv run python -m app.main

From frontend:

    npm ci
    npm run dev

## External MCP clients

Enable EVAL_ENABLED=true on the competition service. Send the following JSON to POST /api/eval/token to create a fresh evaluation user with a simulated delivery destination.

    {"city":"Mumbai","diet":"veg","allergens":["peanuts"],"budget":500}

Select Streamable HTTP in MCP Inspector or a compatible SDK. Enter the backend URL ending in /mcp and send the returned token in the Authorization header as Bearer followed by a space and the token. Initialize the session and list tools to obtain their input and output schemas.

The MCP server exposes these tools:
- **search_restaurants** — Find restaurants and dishes by city, cuisine, diet, price, spice and delivery time
- **get_menu** — List dishes for a specific restaurant
- **add_to_cart** — Add a dish to the cart
- **view_cart** — View cart contents and totals
- **update_cart_item** — Change quantity of a cart item
- **replace_cart_item** — Swap one cart item for another
- **remove_from_cart** — Remove an item from cart
- **clear_cart** — Empty the entire cart
- **preview_order** — Verify cart and get a checkout confirmation token
- **confirm_high_value_order** — Acknowledge orders above ₹2,000 before placement
- **place_order** — Place an order using a valid confirmation token
- **track_order** — Check order status and delivery timeline
- **cancel_order** — Cancel an eligible order
- **get_order_history** — List past orders

Preview the cart and request explicit user approval before placing an order. Totals above ₹2,000 require an additional acknowledgement.

## Production verification

Public checks covered Supabase confirmation redirects, regular login and session refresh, authenticated MCP schemas and simulated ordering, replay rejection, high-value approval, group checkout, and the browser flow from streamed recommendations through simulated delivery. The browser layout passed at five viewport widths. Voice tests use simulated browser speech APIs. Physical microphone input and audible playback are unverified.

Railway reported approximately 178 MB average backend memory during the initial observation window. A public readiness probe took 0.81 seconds. The trial started December 23, 2026 with $5 in credits. Its 30-day term can end around January 22, 2027, or earlier if credits run out. Availability through January 31 requires a hosting arrangement with sufficient authorized capacity.
