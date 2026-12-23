"""Run: uvicorn backend.main:app --port 8000"""
from contextlib import asynccontextmanager
import asyncio
import json
import time
import threading
from collections import defaultdict, deque
from pathlib import Path
import os
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from . import commerce as c
from .models import *
from .mcp_server import mcp
from . import agent

mcp_app=mcp.streamable_http_app()

@asynccontextmanager
async def lifespan(app):
    c.startup()
    async with mcp.session_manager.run():
        yield

app=FastAPI(title="Twiggy Commerce API",lifespan=lifespan)
bearer=HTTPBearer(auto_error=False)
# Demo-abuse controls; use a shared gateway limiter if deploying multiple workers.
rate_lock=threading.Lock()
rate_windows=defaultdict(deque)
def rate_limit(request, group, limit, seconds=60):
    key=(group,request.client.host if request.client else "unknown")
    now=time.monotonic()
    with rate_lock:
        window=rate_windows[key]
        while window and now-window[0]>=seconds:window.popleft()
        if len(window)>=limit:raise HTTPException(status_code=429,detail="Too many requests, try again shortly")
        window.append(now)
def user(creds: HTTPAuthorizationCredentials|None=Depends(bearer)):
    record=c.authenticate(creds.credentials if creds else None)
    if not record: raise HTTPException(status_code=401,detail="Bearer token required")
    return record[0]

@app.exception_handler(c.CommerceError)
async def handle_error(request: Request, error: c.CommerceError):
    return JSONResponse(status_code=400,content={"detail":str(error)})

@app.get("/")
def home():
    return FileResponse(str(Path(__file__).parent / "web" / "index.html"))

@app.get("/health")
def health():return {"ok":True,"restaurants":len(c.RESTAURANTS),"dishes":len(c.DISHES)}

@app.post("/api/auth/signup")
def signup(data: Signup,request:Request):
    rate_limit(request,"signup",30)
    return {"token":c.create_user(data.profile,data.email,data.password)}

@app.post("/api/auth/login")
def login(data: Login,request:Request):
    rate_limit(request,"login",30)
    try:return {"token":c.login(data.email,data.password)}
    except c.CommerceError:raise HTTPException(status_code=401,detail="Invalid email or password")

@app.post("/api/auth/logout")
def logout(uid=Depends(user),creds: HTTPAuthorizationCredentials=Depends(bearer)):
    c.revoke_token(creds.credentials)
    return {"ok":True}

@app.post("/api/eval/token")
def eval_token(profile: Profile,request:Request):
    rate_limit(request,"eval",180)
    if os.getenv("ENABLE_EVAL_TOKEN","true").lower()!="true":raise HTTPException(status_code=404)
    return {"token":c.create_user(profile)}

@app.get("/api/profile",response_model=Profile)
def profile(uid=Depends(user)):return c.get_profile(uid)

@app.put("/api/profile",response_model=Profile)
def update_profile(profile: Profile, uid=Depends(user)):return c.update_profile(uid,profile)

@app.post("/api/restaurants/search",response_model=list[Restaurant])
def search(args: SearchArgs,uid=Depends(user)):return c.search(uid,args)

@app.get("/api/restaurants/{restaurant_id}/menu",response_model=Restaurant)
def menu(restaurant_id: str,uid=Depends(user)):return c.menu(uid,restaurant_id)

@app.get("/api/cart",response_model=Cart)
def cart(uid=Depends(user)):return c.cart(uid)

@app.post("/api/cart",response_model=Cart)
def change_cart(args: CartArgs,uid=Depends(user)):return c.change_cart(uid,args)

@app.post("/api/orders/preview",response_model=Preview)
def preview(uid=Depends(user)):return c.preview(uid)

@app.post("/api/orders",response_model=Order)
def place(args: PlaceArgs,uid=Depends(user)):return c.place(uid,args)

@app.get("/api/orders/{order_id}",response_model=Order)
def track(order_id: str,uid=Depends(user)):return c.track(uid,order_id)

@app.get("/api/orders/{order_id}/events")
async def order_events(order_id: str,uid=Depends(user)):
    # Check ownership before streaming, then push each status transition.
    c.track(uid,order_id)
    async def stream():
        last=None
        while True:
            order=c.track(uid,order_id)
            if order.status!=last:
                yield "data: "+json.dumps({"type":"order_status","order":order.model_dump()},ensure_ascii=False)+"\n\n"
                last=order.status
            if order.status in {"DELIVERED","CANCELLED"}:break
            await asyncio.sleep(2)
    return StreamingResponse(stream(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

@app.post("/api/orders/{order_id}/cancel",response_model=Order)
def cancel(order_id: str,uid=Depends(user)):return c.cancel(uid,order_id)

class ChatRequest(BaseModel):
    message: str = Field(min_length=1,max_length=1000)

@app.get("/api/genie/status")
def genie_status():
    return {"mode":"gemini" if os.getenv("GEMINI_API_KEY") and os.getenv("GENIE_PLANNER","auto")!="local" else "local",
            "model":os.getenv("GEMINI_MODEL","gemini-2.5-flash") if os.getenv("GEMINI_API_KEY") else None}

@app.post("/api/chat/reset")
async def reset_chat(uid=Depends(user)):
    async with agent.LOCKS.setdefault(uid,asyncio.Lock()):
        state=agent.read_state(uid)
        state.pop("pending",None)
        agent.write_state(uid,state)
    return {"ok":True}

@app.post("/api/chat")
async def chat(data: ChatRequest, uid=Depends(user), creds: HTTPAuthorizationCredentials=Depends(bearer)):
    """SSE-style event stream. Authentication precedes any tool calls."""
    events=asyncio.Queue()
    async def emit(value): await events.put(value)
    async def work():
        try:
            result=await agent.run(uid,creds.credentials,data.message,emit)
            # Stream words independently of tool events; structured result at end.
            for word in result["reply"].split(" "):
                await emit({"type":"text","delta":word+" "})
                await asyncio.sleep(.003)
            await emit({"type":"done",**result})
        except Exception:
            await emit({"type":"done","outcome":"error","reply":"The service could not finish the request."})
        finally:await events.put(None)
    async def stream():
        task=asyncio.create_task(work())
        try:
            while True:
                event=await events.get()
                if event is None:break
                yield "data: "+json.dumps(event,ensure_ascii=False)+"\n\n"
        finally:
            if not task.done():task.cancel()
    return StreamingResponse(stream(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

app.mount("/static",StaticFiles(directory=str(Path(__file__).parent / "web")),name="static")

# Mount last: all API routes take precedence; SDK's /mcp stays exactly /mcp.
app.mount("/",mcp_app)
