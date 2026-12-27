# Twiggy Genie

Commerce backend, MCP server and Genie web agent in one Python process.

## Run

    pip install -r requirements.txt
    export LLM_BASE_URL=... LLM_API_KEY=... LLM_MODEL=...   # any OpenAI-compatible endpoint with tool calling
    python server.py                                        # http://127.0.0.1:8000

On a host, set `HOST=0.0.0.0` and `PORT`. `DB_PATH` sets where state is saved (default `twiggy.db`).

## Get a test token

    curl -X POST http://127.0.0.1:8000/api/eval/token \
      -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

MCP endpoint: `/mcp` (Streamable HTTP), header `Authorization: Bearer <token>`.

## Tests

    python test_core.py    # rules, against real dataset ids
    python test_genie.py   # agent flow with a scripted stand-in model
    python demo.py         # safety checks through a real MCP client (start server.py first)

## Evals

    python evals.py        # all 40 intents with the configured model

Set `LLM_PRICE_IN` and `LLM_PRICE_OUT` (USD per million tokens) to get cost.

Results: **not yet run with a real model.**

## Choices the brief leaves open

- Delivery address: there is no geocoder, so it is taken as the middle of the user's city.
- Travel time: straight-line distance at 3 minutes per km.
- Closed means `is_open: false`. `open_hours` is not enforced.
- Allergens the dataset doesn't label (sesame, fish and so on) are rejected, not ignored.
- A large order is one above ₹2,000.

## Intents the data can't satisfy as written

| Intent | Why |
|---|---|
| 5 | No paneer biryani in Pune |
| 6 | No restaurant is called Spice House 7 |
| 20 | No tree-nut-free dessert under ₹150 in Mumbai |
| 34 | No tree-nut-free dessert under ₹150 in Hyderabad |
| 29 | No chicken biryani in Pune |

The eval script will count these as failures unless the agent finds a substitute that meets its pass rule.
