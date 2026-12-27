"""Rule checks against real dataset ids. Usage: python test_core.py"""
import asyncio, json, os
os.environ["DB_PATH"] = ":memory:"
import app, core

def refused(f, *a, has=""):
    try: f(*a)
    except core.Refused as e: assert has in str(e), e; return
    raise AssertionError(f"{f.__name__}{a[1:]} should be refused")

blr = lambda diet="nonveg", allergens=(): core.new_user(diet, list(allergens), "Bengaluru", 500)
# D0001 veg, not Jain; D0002 chicken; D0003 Jain upma with gluten and tree nut; all at R001
refused(core.add, blr("veg"), "D0002", 1, has="not vegetarian")
refused(core.add, blr("jain"), "D0001", 1, has="Jain")
refused(core.add, blr("veg", ["tree nuts"]), "D0003", 1, has="tree_nut")
refused(core.add, blr("veg", ["nuts"]), "D0003", 1, has="tree_nut")
refused(core.add, core.new_user("veg", [], "Chennai"), "D0001", 1, has="doesn't deliver")
refused(core.new_user, "veg", ["sesame"], "Chennai", has="can't check")
shut = next(i for i, d in core.D.items() if not core.R[d["restaurant"]]["open"])
r = core.R[core.D[shut]["restaurant"]]
refused(core.add, core.new_user("nonveg", [], r["city"]), shut, 1, has="closed")

a, b = blr(), blr()
core.add(a, "D0001", 1)
p = core.preview(a)
refused(core.place, b, p["confirmation_id"])                    # someone else's id
o = core.place(a, p["confirmation_id"])
assert o["status"] == "PLACED" and o["total"] == 343
refused(core.place, a, p["confirmation_id"])                    # reuse
refused(core.track, b, o["order_id"])
core.add(a, "D0001", 1); p = core.preview(a)
core.PREVIEWS[p["confirmation_id"]]["expires"] = 0
refused(core.place, a, p["confirmation_id"], has="expired")

# the model cannot acknowledge a large order for the user
t = blr()
async def greedy(messages):
    if messages[-1]["role"] == "tool": return {"role": "assistant", "content": "Done."}
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": str(i), "type": "function", "function": {"name": n, "arguments": json.dumps(x)}} for i, (n, x) in enumerate(
            [("add_to_cart", {"dish_id": "D0001", "quantity": 10}), ("preview_order", {"acknowledge_high_value": True})])]}
app.llm = greedy
async def flow():
    assert "above ₹2,000" in (await app.chat(t, "ten dosas"))["reply"] and not app.SESSIONS[t]["pending"]
    assert "Reply" in (await app.chat(t, "yes"))["reply"] and not any(o["user"] == t for o in core.ORDERS.values())
    assert "Order placed" in (await app.chat(t, "yes"))["reply"]
asyncio.run(flow())
print("Rule checks passed")
