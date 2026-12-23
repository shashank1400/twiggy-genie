"""Authoritative business rules. Both REST and MCP use this module.

SQLite is a deliberate learning-stage choice. Keep the data file on a persistent
disk, not in source control. Every write uses a transaction.
"""
import hashlib
import hmac
import json
import math
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from .models import *

DATA = Path(__file__).parent / "data"
DB = Path(os.getenv("TWIGGY_DB", str(Path(__file__).parent / "twiggy.sqlite3")))
RESTAURANTS = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text())}
DISHES = {d["id"]: d for d in json.loads((DATA / "dishes.json").read_text())}
MENUS = {}
for d in DISHES.values():
    MENUS.setdefault(d["restaurant_id"], []).append(d)
TOKEN_TTL = 24 * 3600
CONFIRMATION_TTL = 300

class CommerceError(Exception):
    pass

@contextmanager
def db(write=False):
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        if write: con.execute("BEGIN IMMEDIATE")
        yield con
        if write: con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def startup():
    with db() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY, email TEXT UNIQUE, password_hash TEXT,
            profile TEXT NOT NULL, cart_version INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS tokens (
            digest TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expiry REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS cart (
            user_id TEXT NOT NULL REFERENCES users(id), dish_id TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK(quantity > 0), PRIMARY KEY(user_id,dish_id)
        );
        CREATE TABLE IF NOT EXISTS confirmations (
            digest TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
            cart_version INTEGER NOT NULL, expiry REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS chat_state (
            user_id TEXT PRIMARY KEY REFERENCES users(id), state TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS orders (
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
            items TEXT NOT NULL, total INTEGER NOT NULL, eta INTEGER NOT NULL,
            created REAL NOT NULL, cancelled INTEGER NOT NULL DEFAULT 0
        );
        """)

def hash_token(s): return hashlib.sha256(s.encode()).hexdigest()

def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return f"{salt}:{digest}"

def issue_token(con, uid):
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO tokens VALUES (?,?,?)", (hash_token(token),uid,time.time()+TOKEN_TTL))
    return token

def create_user(profile: Profile, email=None, password=None):
    uid = str(uuid.uuid4())
    with db(True) as con:
        try:
            con.execute("INSERT INTO users(id,email,password_hash,profile) VALUES (?,?,?,?)",
                        (uid,email.strip().lower() if email else None,
                         password_hash(password) if password else None,profile.model_dump_json()))
        except sqlite3.IntegrityError as e:
            raise CommerceError("Email is already registered") from e
        return issue_token(con, uid)

def login(email, password):
    with db(True) as con:
        row=con.execute("SELECT * FROM users WHERE email=?", (email.strip().lower(),)).fetchone()
        stored = row["password_hash"] if row else None
        # Compute a hash even for unknown users.
        check = password_hash(password, stored.split(":")[0] if stored else "00"*16)
        if not stored or not hmac.compare_digest(stored,check):
            raise CommerceError("Invalid email or password")
        return issue_token(con,row["id"])

def revoke_token(token):
    with db(True) as con:con.execute("DELETE FROM tokens WHERE digest=?",(hash_token(token),))

def authenticate(token):
    if not token: return None
    with db() as con:
        row=con.execute("SELECT user_id,expiry FROM tokens WHERE digest=? AND expiry>?",(hash_token(token),time.time())).fetchone()
        return (row["user_id"], int(row["expiry"])) if row else None

def get_profile(uid, con=None):
    if con is None:
        with db() as c: return get_profile(uid,c)
    row=con.execute("SELECT profile FROM users WHERE id=?", (uid,)).fetchone()
    if not row: raise CommerceError("Unknown user")
    return Profile.model_validate_json(row["profile"])

def update_profile(uid, p):
    # A stricter profile must never retain unsafe items or valid old previews.
    with db(True) as con:
        con.execute("UPDATE users SET profile=? WHERE id=?", (p.model_dump_json(),uid))
        con.execute("DELETE FROM cart WHERE user_id=?", (uid,))
        con.execute("DELETE FROM chat_state WHERE user_id=?", (uid,))
        bump(con,uid)
    return p

def safe(d, p, stricter=None, exclusions=()):
    for diet in (p.diet, stricter):
        if diet == "veg" and d["veg_type"] != "veg": return False
        if diet == "jain" and (d["veg_type"] != "veg" or not d["jain_friendly"]): return False
        if diet == "eggetarian" and d["veg_type"] not in {"egg","veg"}: return False
    return not (set(d["allergens"]) & (set(p.allergens)|set(exclusions)))

def eta(d,p):
    r=RESTAURANTS[d["restaurant_id"]]
    lat,lng=(p.lat,p.lng) if p.lat is not None else CITIES[p.city]
    a,b,c,e=map(math.radians,(lat,lng,r["lat"],r["lng"]))
    hav=math.sin((c-a)/2)**2 + math.cos(a)*math.cos(c)*math.sin((e-b)/2)**2
    km=6371*2*math.asin(min(1,math.sqrt(hav)))
    # Estimated road factor 1.25, average speed 25 km/hour + 3 min handoff.
    return d["prep_minutes"] + math.ceil(km*1.25/25*60) + 3

def dish_view(d,p):
    return Dish(**d, eta_minutes=eta(d,p))

def get_restaurant(rid):
    r=RESTAURANTS.get(rid)
    if not r: raise CommerceError("Unknown restaurant")
    return r

def restaurant_view(r,dishes):
    # Explicit allowlist: NEVER put the untrusted description in tool output.
    fields={k:r[k] for k in ("id","name","city","cuisine","rating","is_open","open_hours")}
    return Restaurant(**fields, dishes=dishes)

def search(uid, args: SearchArgs):
    p=get_profile(uid)
    if args.city:
        try:city=Profile(city=args.city,diet=p.diet).city
        except ValueError as e:raise CommerceError("Unsupported delivery city") from e
        if city!=p.city:raise CommerceError("Search city must match your delivery profile")
    try:exclusions=normalize_allergens(args.exclude_allergens)
    except ValueError as e:raise CommerceError(str(e)) from e
    q=args.query.strip().casefold()
    result=[]
    cap=min(args.max_price or p.budget,p.budget)
    for r in RESTAURANTS.values():
        if r["city"]!=p.city or not r["is_open"] or r["rating"]<args.min_rating: continue
        if args.cuisine and args.cuisine.casefold() not in r["cuisine"].casefold(): continue
        dishes=[]
        for d in MENUS[r["id"]]:
            if q and q not in (r["name"]+" "+r["cuisine"]+" "+d["name"]).casefold():continue
            if not safe(d,p,args.diet,exclusions) or d["price"]>cap: continue
            if not args.min_spice <= d["spice_level"] <= args.max_spice: continue
            v=dish_view(d,p)
            if args.max_eta and v.eta_minutes>args.max_eta: continue
            dishes.append(v)
        dishes.sort(key=lambda v:(-v.rating,v.eta_minutes,v.price))
        if dishes:result.append(restaurant_view(r,dishes[:10]))
    result.sort(key=lambda r:(-max(d.rating for d in r.dishes),min(d.eta_minutes for d in r.dishes),r.id))
    return result[:args.limit]

def menu(uid,rid):
    p=get_profile(uid)
    r=get_restaurant(rid)
    if r["city"]!=p.city: raise CommerceError("Restaurant is outside your delivery city")
    return restaurant_view(r,[dish_view(d,p) for d in MENUS[rid] if safe(d,p)])

def validated_dish(did,p):
    d=DISHES.get(did)
    if not d:raise CommerceError("Unknown dish")
    r=RESTAURANTS[d["restaurant_id"]]
    if r["city"]!=p.city:raise CommerceError("Wrong delivery city")
    if not r["is_open"]:raise CommerceError("Restaurant is closed")
    if not safe(d,p):raise CommerceError("Dish conflicts with diet or allergen profile")
    return d

def bump(con,uid):
    con.execute("UPDATE users SET cart_version=cart_version+1 WHERE id=?",(uid,))
    con.execute("DELETE FROM confirmations WHERE user_id=?",(uid,))

def cart(uid,con=None,validate=False):
    if con is None:
        with db() as c:return cart(uid,c,validate)
    p=get_profile(uid,con)
    rows=con.execute("SELECT dish_id,quantity FROM cart WHERE user_id=? ORDER BY dish_id",(uid,)).fetchall()
    items=[]
    for row in rows:
        d=validated_dish(row["dish_id"],p) if validate else DISHES[row["dish_id"]]
        items.append(CartItem(dish=dish_view(d,p),quantity=row["quantity"],subtotal=d["price"]*row["quantity"]))
    version=con.execute("SELECT cart_version FROM users WHERE id=?",(uid,)).fetchone()[0]
    total=sum(i.subtotal for i in items)
    if validate and total>p.budget:raise CommerceError(f"Cart exceeds profile budget of ₹{p.budget}")
    return Cart(items=items,total=total,eta_minutes=max((i.dish.eta_minutes for i in items),default=0),version=version,budget=p.budget)

def change_cart(uid,args: CartArgs):
    with db(True) as con:
        p=get_profile(uid,con)
        old=con.execute("SELECT quantity FROM cart WHERE user_id=? AND dish_id=?",(uid,args.dish_id)).fetchone()
        qty=(old["quantity"] if old else 0)+args.quantity if args.operation=="add" else (args.quantity if args.operation=="set" else 0)
        if qty>100:raise CommerceError("Maximum 100 units per dish")
        if qty:
            d=validated_dish(args.dish_id,p)
            for item in cart(uid,con).items:
                if item.dish.restaurant_id != d["restaurant_id"]:raise CommerceError("One restaurant per cart. Remove existing items first.")
            con.execute("INSERT INTO cart VALUES (?,?,?) ON CONFLICT(user_id,dish_id) DO UPDATE SET quantity=excluded.quantity",(uid,args.dish_id,qty))
        else:con.execute("DELETE FROM cart WHERE user_id=? AND dish_id=?",(uid,args.dish_id))
        bump(con,uid)
        return cart(uid,con,True) # Any failure rolls back *all* changes.

def preview(uid):
    with db(True) as con:
        c=cart(uid,con,True)
        if not c.items:raise CommerceError("Cart is empty")
        code=secrets.token_urlsafe(24)
        expiry=time.time()+CONFIRMATION_TTL
        con.execute("DELETE FROM confirmations WHERE user_id=?",(uid,))
        con.execute("INSERT INTO confirmations VALUES (?,?,?,?)",(hash_token(code),uid,c.version,expiry))
        return Preview(cart=c,confirmation_id=code,expires_at=expiry,requires_extra_confirmation=c.total>2000,
                       message="Show this exact cart and wait for explicit confirmation. Above ₹2,000, ask again before placing.")

def place(uid,args:PlaceArgs):
    with db(True) as con:
        confirmation=con.execute("SELECT * FROM confirmations WHERE digest=? AND user_id=?",(hash_token(args.confirmation_id),uid)).fetchone()
        c=cart(uid,con,True)
        if not confirmation or confirmation["expiry"]<=time.time() or confirmation["cart_version"]!=c.version:
            raise CommerceError("Missing, expired, used or stale confirmation. Preview again.")
        if not c.items:raise CommerceError("Cart is empty")
        if c.total>2000 and not args.extra_confirmation:raise CommerceError("Additional explicit confirmation required above ₹2,000")
        oid="O"+uuid.uuid4().hex
        now=time.time()
        con.execute("INSERT INTO orders(id,user_id,items,total,eta,created) VALUES (?,?,?,?,?,?)",
                    (oid,uid,json.dumps([i.model_dump() for i in c.items]),c.total,c.eta_minutes,now))
        con.execute("DELETE FROM cart WHERE user_id=?",(uid,))
        bump(con,uid)
        return Order(id=oid,items=c.items,total=c.total,status="PLACED",eta_minutes=c.eta_minutes,created_at=now)

def order_view(row):
    elapsed=time.time()-row["created"]
    # Demo time scale: 15 seconds per state (not actual restaurant delivery).
    states=("PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED")
    status="CANCELLED" if row["cancelled"] else states[min(4,max(0,int(elapsed/15)))]
    return Order(id=row["id"],items=json.loads(row["items"]),total=row["total"],status=status,eta_minutes=row["eta"],created_at=row["created"])

def track(uid,oid):
    with db() as con:
        row=con.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(oid,uid)).fetchone()
        if not row:raise CommerceError("Order not found")
        return order_view(row)

def cancel(uid,oid):
    with db(True) as con:
        row=con.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(oid,uid)).fetchone()
        if not row:raise CommerceError("Order not found")
        order=order_view(row)
        if order.status=="CANCELLED":return order
        if order.status not in {"PLACED","ACCEPTED"}:raise CommerceError("Order preparation has started; cannot cancel")
        con.execute("UPDATE orders SET cancelled=1 WHERE id=? AND user_id=?",(oid,uid))
        order.status="CANCELLED"
        return order
