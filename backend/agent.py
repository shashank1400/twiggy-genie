"""Genie orchestrates the real, authenticated HTTP MCP tools.

Human approval is a server-side state machine, not a model decision.
"""
import asyncio
import json
import os
import re
import time
from dataclasses import dataclass
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from . import commerce as c
from .planner import parse, gemini_plan, Plan
from .models import ALLERGENS

APPROVAL={"yes","yes please","confirm","confirm order","place order","proceed","haan","ha","avunu","yes confirm"}
REJECTION={"no","no thanks","don't order","do not order","cancel preview","reject"}
DIETS=["nonveg","eggetarian","veg","jain"]
LOCKS={}
PENDING={}  # Raw preview IDs are held only in process memory, never in the database.

def read_state(uid):
    with c.db() as con:
        row=con.execute("SELECT state FROM chat_state WHERE user_id=?",(uid,)).fetchone()
        state=json.loads(row[0]) if row else {}
        pending=PENDING.get(uid)
        if row and pending and pending["expires"]>time.time():state["pending"]=pending
        else:PENDING.pop(uid,None)
        return state

def write_state(uid,state):
    pending=state.get("pending")
    if pending:PENDING[uid]=pending
    else:PENDING.pop(uid,None)
    stored={k:v for k,v in state.items() if k!="pending"}
    with c.db(True) as con:
        con.execute("INSERT INTO chat_state VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET state=excluded.state",(uid,json.dumps(stored)))

def normalized(msg):
    return re.sub(r"[.!?]+$","",msg.strip().casefold()).strip()

def constraints(profile, prev, plan):
    prior=prev or {}
    diets=[d for d in [profile.diet,prior.get("diet"),plan.diet] if d in DIETS]
    totals=[x for x in [profile.budget,prior.get("max_total"),plan.max_total] if x is not None]
    etas=[x for x in [prior.get("max_eta"),plan.max_eta] if x is not None]
    # If user explicitly changes spice, use their revised request.
    explicit_spice=plan.min_spice>1 or plan.max_spice<5
    return {"diet":max(diets,key=DIETS.index),"allergens":sorted(set(profile.allergens)|set(prior.get("allergens",[]))|(set(plan.allergens)&ALLERGENS)),
            "max_total":min(totals),"max_eta":min(etas) if etas else None,
            "min_spice":plan.min_spice if explicit_spice else prior.get("min_spice",1),
            "max_spice":plan.max_spice if explicit_spice else prior.get("max_spice",5)}

def allowed(d,k):
    diet=k["diet"]
    if diet=="jain" and (d["veg_type"]!="veg" or not d["jain_friendly"]):return False
    if diet=="veg" and d["veg_type"]!="veg":return False
    if diet=="eggetarian" and d["veg_type"] not in {"veg","egg"}:return False
    if set(d["allergens"])&set(k["allergens"]):return False
    if k["max_eta"] and d["eta_minutes"]>k["max_eta"]:return False
    return k["min_spice"]<=d["spice_level"]<=k["max_spice"]

def valid_cart(cart,k):
    return cart["total"]<=k["max_total"] and all(allowed(i["dish"],k) for i in cart["items"])

class ToolFailure(Exception):pass

@dataclass
class MCPBridge:
    client: ClientSession
    emit: object
    calls: int=0
    async def call(self,name,args=None):
        args=args or {}
        self.calls+=1
        display={k:v for k,v in args.items() if k!="confirmation_id"}
        await self.emit({"type":"tool_start","tool":name,"args":display})
        start=time.perf_counter()
        result=await self.client.call_tool(name,args)
        elapsed=round((time.perf_counter()-start)*1000,1)
        if result.isError:
            await self.emit({"type":"tool_end","tool":name,"ok":False,"ms":elapsed})
            msg=next((x.text for x in result.content if hasattr(x,"text")),"Tool rejected the operation.")
            raise ToolFailure(msg[:300])
        value=result.structuredContent
        if value is None:raise ToolFailure("Missing structured tool response")
        if name=="search_restaurants":value=value["result"]
        await self.emit({"type":"tool_end","tool":name,"ok":True,"ms":elapsed})
        return value

def reply(text,outcome,**data):return {"reply":text,"outcome":outcome,**data}

def summary(cart):
    return [{"name":i["dish"]["name"],"quantity":i["quantity"]} for i in cart["items"]]

async def make_preview(bridge,state,k):
    cart=await bridge.call("view_cart")
    if not cart["items"]:return reply("Your cart is empty. What would you like to order?","clarify",cart=cart)
    if not valid_cart(cart,k):
        state.pop("pending",None)
        return reply("Your current cart no longer matches the requested restrictions or budget. Remove the conflicting item before ordering.","blocked",cart=cart)
    p=await bridge.call("preview_order")
    state["pending"]={"id":p["confirmation_id"],"cart_version":p["cart"]["version"],"expires":p["expires_at"],
                      "extra":p["requires_extra_confirmation"],"stage":1}
    lines=", ".join(f'{i["quantity"]} × {i["dish"]["name"]}' for i in p["cart"]["items"])
    message=f'{lines}. Total ₹{p["cart"]["total"]}; estimated delivery {p["cart"]["eta_minutes"]} min. Review your cart and say yes to confirm.'
    if p["requires_extra_confirmation"]:message+=" This order is above ₹2,000, so two separate confirmations are required."
    return reply(message,"preview",cart=p["cart"],requires_confirmation=True,high_value=p["requires_extra_confirmation"])

async def approve(bridge,state,profile):
    p=state.get("pending")
    if not p:return reply("There is no active order preview. What would you like to order?","clarify")
    if p["expires"]<=time.time():
        state.pop("pending",None)
        return reply("That preview expired. Please ask me to show a fresh cart preview.","blocked")
    cart=await bridge.call("view_cart")
    k=constraints(profile,state.get("constraints"),Plan())
    if cart["version"]!=p["cart_version"] or not valid_cart(cart,k):
        state.pop("pending",None)
        return reply("The cart or its constraints changed. I cannot use the old confirmation. Please preview again.","blocked",cart=cart)
    if p["extra"] and p["stage"]==1:
        p["stage"]=2
        return reply(f"Please confirm again: this order costs ₹{cart['total']}, more than ₹2,000. Say yes once more to place it.","high_value_confirmation",cart=cart,requires_confirmation=True,high_value=True)
    order=await bridge.call("place_order",{"confirmation_id":p["id"],"extra_confirmation":p["extra"] and p["stage"]==2})
    state.pop("pending",None);state.pop("constraints",None)
    state["last_order"]=order["id"]
    state["usual"]=order["items"][0]["dish"]["name"] if order["items"] else ""
    return reply(f"Order placed! Your order is {order['id']}. Estimated delivery: {order['eta_minutes']} minutes.","placed",order=order,cart=await bridge.call("view_cart"))

async def candidates(bridge,plan,k,max_price=None,restaurant_id=None):
    args={"query":plan.query,"cuisine":plan.cuisine or None,"max_price":max_price or k["max_total"],"max_eta":k["max_eta"],
          "min_spice":k["min_spice"],"max_spice":k["max_spice"],"diet":k["diet"],"exclude_allergens":k["allergens"],"limit":30}
    rows=await bridge.call("search_restaurants",{key:val for key,val in args.items() if val is not None})
    out=[]
    for r in rows:
        if restaurant_id and r["id"]!=restaurant_id:continue
        for d in r["dishes"]:
            if allowed(d,k):out.append((d,r))
    return sorted(out,key=lambda x:(-x[0]["rating"],x[0]["eta_minutes"],x[0]["price"],x[0]["id"]))

async def process(bridge,uid,state,message):
    profile=c.get_profile(uid)
    msg=normalized(message)
    if msg in APPROVAL:return await approve(bridge,state,profile),None
    if msg in REJECTION:
        state.pop("pending",None)
        return reply("I won't place the order. Your cart is still available to edit.","declined"),None
    # Only a direct user turn can confirm. Any other input invalidates prior approval state.
    state.pop("pending",None)
    current=await bridge.call("view_cart")
    if msg in {"preview","preview cart","checkout","show preview","confirm my cart"}:
        k=constraints(profile,state.get("constraints"),Plan())
        return await make_preview(bridge,state,k),None
    if re.search(r"\busual\b",msg) and state.get("usual"):
        local=Plan(action="order",query=state["usual"])
    elif re.fullmatch(r"(?:the )?(?:first|second|third)(?: one)?",msg) and state.get("suggestions"):
        index=0 if "first" in msg else 1 if "second" in msg else 2
        options=state["suggestions"]
        local=Plan(action="order",query=options[index]) if index<len(options) else Plan()
    else:local=parse(message)
    # Unknown allergies are not safely representable in the provided catalogue.
    if re.search(r"\b(?:allergic to|allergy to)\b",msg) and not local.allergens:
        return reply("Which allergen should I exclude? I can verify only the catalogue's listed allergens: peanut, tree nut, dairy, egg, gluten, shellfish and soy.","clarify",cart=current),None
    p,usage=await gemini_plan(message,summary(current),local)
    k=constraints(profile,state.get("constraints"),p)
    state["constraints"]=k
    if k["min_spice"]>k["max_spice"]:
        return reply("Would you prefer mild or spicy food? The spice ranges conflict.","clarify",cart=current),usage
    if p.action=="track":
        oid=p.target or state.get("last_order")
        if not oid:return reply("Which order ID would you like to track?","clarify"),usage
        order=await bridge.call("track_order",{"order_id":oid})
        return reply(f"Your order is {order['status'].replace('_',' ').lower()}.","tracked",order=order),usage
    if p.action=="cancel":
        oid=p.target or state.get("last_order")
        if not oid:return reply("Which order should I cancel? No order has been placed from this chat.","clarify"),usage
        order=await bridge.call("cancel_order",{"order_id":oid})
        return reply("Your order was cancelled.","cancelled",order=order),usage
    if p.action=="view":
        return reply(f"Your cart has {len(current['items'])} different items, total ₹{current['total']}.","cart",cart=current),usage
    if p.action=="clarify":
        return reply("What would you prefer — a particular dish or cuisine, something mild or spicy, or a budget?","clarify",cart=current),usage
    if p.action in {"resize","remove","swap"}:
        items=current["items"]
        if not items:return reply("Your cart is empty. Which dish would you like to add?","clarify",cart=current),usage
        if p.action=="remove" and re.search(r"\bclear\b",msg):
            for i in items:await bridge.call("add_to_cart",{"dish_id":i["dish"]["id"],"operation":"remove"})
            state.pop("constraints",None)
            return reply("Your cart is empty.","cart",cart=await bridge.call("view_cart")),usage
        target=p.target or (p.query if p.action!="swap" else "")
        matching=[i for i in items if not target or target.casefold() in i["dish"]["name"].casefold()]
        exact=[i for i in matching if i["dish"]["name"].casefold()==target.casefold()]
        if exact:matching=exact
        if len(matching)!=1:return reply("Which item in your cart should I change?","clarify",cart=current),usage
        item=matching[0];d=item["dish"]
        base=current["total"]-item["subtotal"]
        if p.action=="remove":
            await bridge.call("add_to_cart",{"dish_id":d["id"],"operation":"remove"})
            changed=await bridge.call("view_cart")
            if not changed["items"]:state.pop("constraints",None);return reply("Item removed. Your cart is empty.","cart",cart=changed),usage
            return await make_preview(bridge,state,k),usage
        if p.action=="resize":
            total=base+d["price"]*p.quantity
            if total>k["max_total"]:
                return reply(f"That quantity would cost ₹{total}, above your ₹{k['max_total']} limit. Would you like fewer items?"+(" Orders above ₹2,000 also need a second confirmation." if total>2000 else ""),"budget_question",cart=current,estimated_total=total),usage
            if not allowed(d,k):return reply("That dish conflicts with your current preferences. Which replacement would you prefer?","blocked",cart=current),usage
            await bridge.call("add_to_cart",{"dish_id":d["id"],"quantity":p.quantity,"operation":"set"})
            return await make_preview(bridge,state,k),usage
        # Swaps stay at the same restaurant; choose a safe replacement first.
        if "less spicy" in msg:k["max_spice"]=min(k["max_spice"],max(1,d["spice_level"]-1));k["min_spice"]=1
        menu=await bridge.call("get_menu",{"restaurant_id":d["restaurant_id"]})
        possibilities=[x for x in menu["dishes"] if x["id"]!=d["id"] and allowed(x,k) and base+x["price"]*item["quantity"]<=k["max_total"]
                       and (not p.query or p.query.casefold() in x["name"].casefold())]
        if not possibilities:return reply("I couldn't find a matching replacement at this restaurant within your constraints. Keep the current item or choose another restaurant?","clarify",cart=current),usage
        replacement=sorted(possibilities,key=lambda x:(-x["rating"],x["price"]))[0]
        await bridge.call("add_to_cart",{"dish_id":d["id"],"operation":"remove"})
        try:
            await bridge.call("add_to_cart",{"dish_id":replacement["id"],"quantity":item["quantity"]})
        except ToolFailure:
            # Fail safely; don't restore an item that now conflicts with constraints.
            return reply("The replacement could not be added. The old item was removed; please review your cart.","blocked",cart=await bridge.call("view_cart")),usage
        return await make_preview(bridge,state,k),usage
    # Ordinary ordering and suggestions. Don't silently overwrite an existing cart.
    if current["items"] and p.action=="order":
        return reply("You already have food in your cart. Should I change its quantity, swap an item, or clear the cart first?","clarify",cart=current),usage
    # A suggestion choice may be submitted as a new explicit order.
    unit_limit=max(1,k["max_total"]//p.quantity)
    choices=await candidates(bridge,p,k,max_price=unit_limit)
    if not choices:
        # For larger quantities, estimate cost without silently raising the budget.
        if p.quantity>1:
            options=await candidates(bridge,p,k,max_price=profile.budget)
            if options:
                estimated=min(d["price"]*p.quantity for d,_ in options)
                extra=" This exceeds ₹2,000 and would also require a second explicit confirmation." if estimated>2000 else ""
                return reply(f"The cheapest listed match for {p.quantity} costs about ₹{estimated}, above your ₹{k['max_total']} limit.{extra} Would you like a smaller quantity or to update your budget in your profile?","budget_question",cart=current,estimated_total=estimated),usage
        if p.query or p.cuisine:
            broader=Plan(action="suggest")
            if not p.cuisine and "biryani" in p.query:broader.query="biryani"
            alternatives=await candidates(bridge,broader,k,max_price=profile.budget)
            if not alternatives and broader.query:
                alternatives=await candidates(bridge,Plan(action="suggest"),k,max_price=profile.budget)
            if alternatives:
                affordable=[(d,r) for d,r in alternatives if d["price"]*p.quantity<=k["max_total"]]
                selected=(affordable or alternatives)[:3]
                options=[{"dish":d,"restaurant":r["name"]} for d,r in selected]
                d=selected[0][0];estimated=d["price"]*p.quantity
                state["suggestions"]=[o["dish"]["name"] for o in options]
                extra=" This would exceed ₹2,000 and require two explicit confirmations." if estimated>2000 else ""
                budget_note=f" {p.quantity} would cost ₹{estimated}; this is above your ₹{k['max_total']} limit." if estimated>k["max_total"] else ""
                return reply(f"I couldn't find your exact request safely. An available alternative is {d['name']} (₹{d['price']} each).{budget_note}{extra} Would you like an alternative? I haven't changed your cart.","no_match",cart=current,suggestions=options,estimated_total=estimated),usage
        return reply("I couldn't find a safe matching dish at an open restaurant within your declared diet, allergens, price and delivery restrictions. Would you like a different dish or cuisine?","no_match",cart=current),usage
    if p.action=="suggest":
        options=[{"dish":d,"restaurant":r["name"]} for d,r in choices[:3]]
        words="; ".join(f"{o['dish']['name']} from {o['restaurant']} at ₹{o['dish']['price']}" for o in options)
        state["suggestions"]=[o["dish"]["name"] for o in options]
        return reply(words+". Which one would you like to order?","suggestions",cart=current,suggestions=options),usage
    d,r=choices[0]
    confirmed_menu=await bridge.call("get_menu",{"restaurant_id":r["id"]})
    if not confirmed_menu["is_open"] or not any(x["id"]==d["id"] and allowed(x,k) for x in confirmed_menu["dishes"]):
        return reply("That dish is no longer available safely. Please try another option.","blocked",cart=current),usage
    if d["price"]*p.quantity>k["max_total"]:return reply("That exceeds your budget. Would you like a smaller quantity?","budget_question",cart=current),usage
    await bridge.call("add_to_cart",{"dish_id":d["id"],"quantity":p.quantity})
    return await make_preview(bridge,state,k),usage

async def run(uid,token,message,emit):
    # Process one chat turn per identity; only one process/worker recommended for SQLite demo.
    lock=LOCKS.setdefault(uid,asyncio.Lock())
    async with lock:
        state=read_state(uid)
        # Internal, configured URL rather than untrusted client Host header.
        url=os.getenv("MCP_INTERNAL_URL",f"http://127.0.0.1:{os.getenv('PORT','8000')}/mcp")
        started=time.perf_counter()
        usage=None;bridge=None
        try:
            async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token},trust_env=False,timeout=25) as http:
                async with streamable_http_client(url,http_client=http,terminate_on_close=False) as (read,write,_):
                    async with ClientSession(read,write) as session:
                        await session.initialize()
                        bridge=MCPBridge(session,emit)
                        result,usage=await process(bridge,uid,state,message)
        except ToolFailure as e:
            state.pop("pending",None)
            result=reply(f"I couldn't complete that step: {str(e)}. No new order will be placed without a valid preview.","blocked")
        except Exception:
            state.pop("pending",None)
            result=reply("The ordering service could not finish this request. Please check your cart and try again.","error")
        write_state(uid,state)
        return {**result,"tool_calls":bridge.calls if bridge else 0,
                "latency_ms":round((time.perf_counter()-started)*1000,1),"planner":usage}
