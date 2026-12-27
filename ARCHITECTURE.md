# Architecture

    Browser ──► web routes (app.py) ──► Genie loop ──► core.py
    MCP client ──► /mcp (server.py) ───────────────► core.py ──► SQLite snapshot

- `core.py` holds every rule. No other module decides what is safe.
- Diet, allergens, city and closed restaurants are checked on add, preview and place.
- Restaurant descriptions are never loaded, so injected text cannot reach a model.
- A confirmation id is single use, lasts 5 minutes, belongs to one user and is voided by any cart edit.
- Genie has no `place_order` tool. Code places the order after the user types yes.
- Genie cannot set the large-order flag. Code sets it after the user agrees to the total.
- Order status is derived from the time since placing (`ORDER_STEP_S` seconds per stage).

## Limits

- Over MCP the outside client controls both preview and place, so the server cannot prove a human said yes.
- The Genie calls its tools in-process through the same `core.py` functions, not over the MCP transport.
- One process with in-memory state saved to SQLite. It does not scale to several instances.
- Replies are not streamed.
