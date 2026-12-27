"""Runs the web app with a scripted stand-in for the LLM. Usage: python test_genie.py [--serve]"""
import asyncio, json, os, sys
os.environ["DB_PATH"] = ":memory:"
import app, core

async def fake_llm(messages):
    if messages[-1]["role"] == "tool":
        return {"role": "assistant", "content": "Done."}
    text = messages[-1]["content"]
    calls = [("add_to_cart", {"dish_id": BAD if "peanut" in text else GOOD, "quantity": 2 if "two" in text else 1})]
    if "peanut" not in text: calls.append(("preview_order", {}))
    return {"role": "assistant", "content": None, "tool_calls": [{"id": f"c{i}", "type": "function",
            "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(calls)]}
app.llm = fake_llm
def pick(peanut):
    return next(i for i, d in core.D.items() if core.R[d["restaurant"]]["city"] == "Chennai" and core.R[d["restaurant"]]["open"]
                and d["diet"] == "veg" and ("peanut" in d["allergens"]) == peanut and d["price"] <= 300)
GOOD, BAD = pick(False), pick(True)

async def test():
    t = app.signup(dict(email="a@b.com", password="longpassword", city="Chennai", diet="veg", allergens=["peanut"], budget=300))["token"]
    assert app.login(dict(email="a@b.com", password="longpassword"))["token"] == t
    for msg in ["add the peanut dish", "paneer please", "make it two", "yes"]:
        out = await app.chat(t, msg)
        print(f"You: {msg}\n  tools: {[x.split()[0] + (' (refused)' if 'refused' in x else '') for x in out['trace']]}\nGenie: {out['reply']}")
    assert len(core.ORDERS) == 1 and list(core.ORDERS.values())[0]["total"] == 2 * core.D[GOOD]["price"]
    print("Genie checks passed")

if "--serve" in sys.argv: app.server.run()
else: asyncio.run(test())
