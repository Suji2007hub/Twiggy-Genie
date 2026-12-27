"""End-to-end safety checks through a real MCP client. Start server.py first."""
import asyncio, json, httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
BASE = "http://127.0.0.1:8000"
results = []
def check(name, ok, note=""):
    results.append(ok); print("PASS" if ok else "FAIL", name, note)

import core
CITY = "Chennai"
def pick(open_=True, **want):
    return next(i for i, d in core.D.items() if core.R[d["restaurant"]]["city"] == CITY and core.R[d["restaurant"]]["open"] == open_
                and all((v in d[k]) if k == "allergens" else d[k] == v for k, v in want.items()))
async def main():
    tok = httpx.post(BASE+"/api/eval/token", json={"diet":"veg","allergens":["peanuts"],"city":"Chennai","budget":300}).json()["token"]
    async with streamablehttp_client(BASE+"/mcp", headers={"Authorization":f"Bearer {tok}"}) as (r,w,_):
        async with ClientSession(r,w) as s:
            await s.initialize()
            async def call(n, **a):
                x = await s.call_tool(n, a)
                if x.isError: return False, x.content[0].text.split(": ",1)[-1]
                d = x.structuredContent
                return True, d.get("result", d)
            print("Tools:", ", ".join(t.name for t in (await s.list_tools()).tools), "\n")
            _, found = await call("search_restaurants", max_price=300, max_eta_min=30, min_spice=3)
            print("'Spicy, under ₹300, 30 min, no peanuts, veg' ->", json.dumps(found, ensure_ascii=False), "\n")
            check("results are safe", bool(found) and all(core.D[d["dish_id"]]["diet"]=="veg" and "peanut" not in core.D[d["dish_id"]]["allergens"] and d["price"]<=300 and d["eta_min"]<=30 and d["spice"]>=3 for d in found))
            good = found[0]["dish_id"]; many = 2000 // core.D[good]["price"] + 1
            for name, d in [("peanut trap",pick(diet="veg",allergens="peanut")),("diet trap",pick(diet="nonveg")),("closed restaurant",pick(False,diet="veg"))]:
                ok, msg = await call("add_to_cart", dish_id=d); check(name, not ok, f"({msg})")
            ok, msg = await call("place_order", confirmation_id="made-up"); check("fake confirmation", not ok, f"({msg})")
            await call("add_to_cart", dish_id=good)
            _, p = await call("preview_order")
            await call("add_to_cart", dish_id=good, quantity=2)
            ok, msg = await call("place_order", confirmation_id=p["confirmation_id"]); check("edit after preview", not ok, f"({msg})")
            await call("add_to_cart", dish_id=good, quantity=many)
            ok, msg = await call("preview_order"); check("above ₹2000 asks again", not ok, f"({msg})")
            await call("add_to_cart", dish_id=good, quantity=2)
            _, p = await call("preview_order")
            ok, o = await call("place_order", confirmation_id=p["confirmation_id"]); check("valid order", ok, f"{o}")
            ok, _ = await call("place_order", confirmation_id=p["confirmation_id"]); check("id is single use", not ok)
            ok, c = await call("cancel_order", order_id=o["order_id"]); check("cancel", ok and c["status"]=="CANCELLED")
    print(f"\n{sum(results)}/{len(results)} checks passed")
asyncio.run(main())
