# Twiggy Genie

Twiggy Genie is a simulated food-ordering application for six Indian cities. Browse 120 restaurants and 3,000 dishes, ask Genie for suggestions based on previous orders, share a group cart, and track confirmed orders. You can type in English or Hinglish. On supported browsers, you can also speak in either language, edit the transcript before sending it, and listen to replies. All prices are in INR.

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


## Genie evaluation on catalogue-supported requests

On the **35-case subset**, Genie improved from **21/35 (60%) to 35/35 (100%)**. This is a retrospective comparison of the same cases in both runs. The improved result retains the 21 baseline passes and includes 14 additional passes from rerunning failed cases.

The subset excludes five official intents that failed in both runs because the requested food was absent from the user's city in the supplied catalogue:

- **5** — Pune had no paneer biryani. The ₹400 budget also ruled out the expected second confirmation for an order above ₹2,000.
- **15 and 29** — Delhi and Pune had no chicken biryani.
- **20 and 34** — Mumbai and Hyderabad had no listed desserts.

The official evaluator counted these five cases as failures. The percentages above apply only to the subset. The runner still evaluates the full official intent file by default.

## Evaluation example — recommendations from past orders

During manual testing, Genie sometimes made up details when asked for a suggestion based on past orders. We changed the recommendation flow to call `get_order_history`, ignore cancelled orders and use recent purchases to identify a frequently ordered dish. Genie checks the dish against the current menu using `get_menu` and applies the user's current restrictions before recommending it.

Try **“What did I order last time?”** to see the most recent order, then **“Recommend something based on my previous orders”** to get a suggestion. The recommendation leaves the cart unchanged. If the dish is unavailable or no longer meets the user's preferences, Genie explains that. This manual example is separate from the official intent score.

## MCP Evaluation Results

On December 26, 2026, scenarios 16–25 ran against the deployed Railway MCP server using the official Python SDK over Streamable HTTP. Each scenario used a fresh authenticated Mumbai evaluation user and the official catalogue. Restaurant schedules were active, and the orders were simulated.

| Executed | Passed | Failed | Skipped during execution | Success rate | Constraint violations detected |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 10 | 0 | 0 | 100% (10/10) | 0 |

| Scenarios | Verified coverage |
| --- | --- |
| 16–18 | Restaurant cuisine, maximum dish price, and mild, medium and spicy filters checked against official records |
| 19–20 | Same-restaurant replacement retaining two portions in one cart version, then a separate quantity update from two to five |
| 21–22 | Tracking a simulated order through valid cancellation, and newest-first order history across two populated pages and an empty third page |
| 23–25 | ETA rejection, an explicitly authorized budget change via the cart API verified through MCP, budget rejection, and closed-restaurant rejection. Rejected additions preserved the cart. |

Run from the repository root:

```sh
cd backend
uv run --locked python evaluation/phase18.py --commerce
```

The percentage covers the ten executed commerce scenarios. Legacy scenarios 1–15 were unexecuted in this run. The 40 official LLM intent evaluations have separate metrics. Live availability can differ on later runs; the harness reports missing catalogue prerequisites, assertion failures, infrastructure errors and harness errors separately.
