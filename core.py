"""Commerce rules. Every safety check lives here, so the web app, the agent and MCP share it."""
import json, math, os, pathlib, secrets, time

DATA = pathlib.Path(os.environ.get("DATA_DIR", pathlib.Path(__file__).parent / "data"))
def _load(name): return json.loads((DATA / name).read_text(encoding="utf-8"))

class Refused(Exception):
    """A request the rules do not allow. The message is safe to show the user."""

# Restaurant descriptions are deliberately not loaded: some contain prompt injections.
R = {r["id"]: dict(name=r["name"], city=r["city"], cuisine=r["cuisine"], lat=r["lat"], lng=r["lng"],
                   rating=r["rating"], open=r["is_open"]) for r in _load("restaurants.json")}
D = {d["id"]: dict(name=d["name"], restaurant=d["restaurant_id"], diet=d["veg_type"], jain=d["jain_friendly"],
                   spice=d["spice_level"], allergens=set(d["allergens"]), price=d["price"],
                   prep=d["prep_minutes"], rating=d["rating"]) for d in _load("dishes.json")}
CITIES = {r["city"] for r in R.values()}
# No geocoder, so an address is taken to be the middle of the user's city.
CENTRE = {c: tuple(sum(r[k] for r in R.values() if r["city"] == c) / sum(r["city"] == c for r in R.values())
                   for k in ("lat", "lng")) for c in CITIES}

DIETS = {"veg", "jain", "eggetarian", "nonveg"}
ALLERGENS = {a for d in D.values() for a in d["allergens"]}
ALIASES = {"peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut", "tree_nuts": "tree_nut",
           "milk": "dairy", "lactose": "dairy", "wheat": "gluten", "soya": "soy", "eggs": "egg",
           "prawn": "shellfish", "prawns": "shellfish", "shrimp": "shellfish", "crab": "shellfish", "nut": "nuts"}
CITY_ALIASES = {"bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi", "madras": "Chennai"}
HIGH_VALUE, PREVIEW_TTL, MAX_QTY = 2000, 300, 100
STEP = float(os.environ.get("ORDER_STEP_S", 30))   # seconds per order status
STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]

USERS, CARTS, ORDERS, PREVIEWS = {}, {}, {}, {}

def norm(a):
    k = str(a).strip().lower().replace("-", "_").replace(" ", "_")
    k = ALIASES.get(k, k)
    if k not in ALLERGENS | {"nuts"}:   # fail closed: an allergen we cannot check must not be silently ignored
        raise Refused(f"I can't check for '{a}'. I can check: {', '.join(sorted(ALLERGENS))}, nuts")
    return k

def violation(user, dish):
    """Why this dish is unsafe for this user, or None."""
    avoid = set(user["allergens"])
    if "nuts" in avoid: avoid |= {"peanut", "tree_nut"}
    hit = avoid & dish["allergens"]
    if hit: return f"contains {', '.join(sorted(hit))}"
    diet = user["diet"]
    if diet in ("veg", "jain") and (dish["diet"] != "veg" or "egg" in dish["allergens"]): return "is not vegetarian"
    if diet == "jain" and not dish["jain"]: return "is not Jain-friendly"
    if diet == "eggetarian" and dish["diet"] == "nonveg": return "is non-vegetarian"

def new_user(diet, allergens, city, budget=500):
    if diet not in DIETS: raise Refused(f"Diet must be one of: {', '.join(sorted(DIETS))}")
    c = str(city).strip().lower()
    city = CITY_ALIASES.get(c) or next((x for x in CITIES if x.lower() == c), None)
    if not city: raise Refused(f"Twiggy delivers in: {', '.join(sorted(CITIES))}")
    if int(budget) < 1: raise Refused("Budget must be positive")
    t = secrets.token_urlsafe(24)
    USERS[t] = dict(diet=diet, allergens={norm(a) for a in allergens if str(a).strip()}, city=city, budget=int(budget))
    return t

def eta(city, d):
    r, (lat, lng) = R[d["restaurant"]], CENTRE[city]
    km = math.hypot(r["lat"] - lat, (r["lng"] - lng) * math.cos(math.radians(lat))) * 111
    return d["prep"] + math.ceil(km * 3)   # 3 minutes per km, about 20 km/h

def card(city, i):
    d = D[i]; r = R[d["restaurant"]]
    return dict(dish_id=i, dish=d["name"], restaurant_id=d["restaurant"], restaurant=r["name"], cuisine=r["cuisine"],
                price=d["price"], eta_min=eta(city, d), spice=d["spice"], rating=d["rating"], veg_type=d["diet"],
                allergens=sorted(d["allergens"]), open=r["open"])

def search(t, max_price=None, max_eta_min=None, min_spice=0, veg_only=False, min_rating=0,
           query="", cuisine="", restaurant_id=None, limit=10):
    u = USERS[t]
    if restaurant_id and restaurant_id not in R: raise Refused("No such restaurant")
    words, out = str(query).lower().split(), []
    for i, d in D.items():
        r = R[d["restaurant"]]
        if restaurant_id:
            if d["restaurant"] != restaurant_id: continue
        elif r["city"] != u["city"] or not r["open"]: continue
        if violation(u, d) or (veg_only and d["diet"] != "veg"): continue
        if max_price is not None and d["price"] > max_price: continue
        if d["spice"] < (min_spice or 0) or d["rating"] < (min_rating or 0): continue
        if cuisine and cuisine.lower() != r["cuisine"].lower(): continue
        if not all(w in f"{d['name']} {r['name']} {r['cuisine']}".lower() for w in words): continue
        c = card(u["city"], i)
        if max_eta_min is None or c["eta_min"] <= max_eta_min: out.append(c)
    out.sort(key=lambda c: (-c["rating"], c["eta_min"], c["price"], c["dish_id"]))
    return out[:limit]

def check(t, dish_id):
    d = D.get(dish_id)
    if not d: raise Refused("No such dish")
    r, u = R[d["restaurant"]], USERS[t]
    if not r["open"]: raise Refused(f"{r['name']} is closed")
    if r["city"] != u["city"]: raise Refused(f"{r['name']} is in {r['city']} and doesn't deliver to {u['city']}")
    why = violation(u, d)
    if why: raise Refused(f"{d['name']} {why}")

def view(t):
    city = USERS[t]["city"]
    items = [dict(card(city, i), qty=n) for i, n in CARTS.get(t, {}).items()]
    total = sum(x["price"] * x["qty"] for x in items)
    return dict(items=items, total=total, over_budget=total > USERS[t]["budget"],
                eta_min=max((x["eta_min"] for x in items), default=0))

def add(t, dish_id, quantity=1):
    """Set the quantity of one dish (0 removes it)."""
    if isinstance(quantity, bool) or int(quantity) != quantity or not 0 <= quantity <= MAX_QTY:
        raise Refused(f"Quantity must be a whole number from 0 to {MAX_QTY}")
    if quantity: check(t, dish_id)
    cart = CARTS.setdefault(t, {})
    if quantity: cart[dish_id] = int(quantity)
    else: cart.pop(dish_id, None)
    for cid in [k for k, p in PREVIEWS.items() if p["user"] == t]: del PREVIEWS[cid]   # any edit voids old previews
    return view(t)

def preview(t, acknowledge_high_value=False):
    cart = CARTS.get(t)
    if not cart: raise Refused("Your cart is empty")
    for i in cart: check(t, i)
    v = view(t)
    if v["total"] > HIGH_VALUE and acknowledge_high_value is not True:
        raise Refused(f"Total ₹{v['total']} is above ₹{HIGH_VALUE}. Ask the user to confirm a large order, "
                      "then preview again with acknowledge_high_value=true")
    cid = secrets.token_urlsafe(12)
    PREVIEWS[cid] = dict(user=t, cart=dict(cart), total=v["total"], expires=time.time() + PREVIEW_TTL)
    return dict(v, confirmation_id=cid, expires_in_s=PREVIEW_TTL)

def place(t, confirmation_id):
    p = PREVIEWS.get(confirmation_id)
    if not p or p["user"] != t: raise Refused("Invalid confirmation id. Preview the order first")
    del PREVIEWS[confirmation_id]   # single use
    if time.time() > p["expires"]: raise Refused("That preview expired. Preview the order again")
    if CARTS.get(t) != p["cart"]: raise Refused("The cart changed. Preview the order again")
    for i in p["cart"]: check(t, i)   # the profile may have changed since the preview
    v = view(t)
    oid = "O" + secrets.token_hex(5)
    ORDERS[oid] = dict(user=t, items=v["items"], total=v["total"], eta_min=v["eta_min"],
                       placed_at=time.time(), cancelled=False)
    CARTS[t] = {}
    return track(t, oid)

def track(t, order_id):
    o = ORDERS.get(order_id)
    if not o or o["user"] != t: raise Refused("Order not found")
    step = int((time.time() - o["placed_at"]) / STEP) if STEP > 0 else 0
    status = "CANCELLED" if o["cancelled"] else STATUSES[min(step, 4)]
    return dict(order_id=order_id, status=status, total=o["total"], eta_min=o["eta_min"], items=o["items"])

def cancel(t, order_id):
    status = track(t, order_id)["status"]
    if status not in STATUSES[:3]: raise Refused(f"An order that is {status} can't be cancelled")
    ORDERS[order_id]["cancelled"] = True
    return track(t, order_id)
