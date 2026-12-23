"""Smoke-test a running local or deployed service with a real MCP SDK client."""
import argparse
import asyncio
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main(url):
    base=url.rstrip("/")
    async with httpx.AsyncClient(timeout=45,trust_env=False) as h:
        r=await h.post(base+"/api/eval/token",json={"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500})
        r.raise_for_status()
        token=r.json()["token"]
    async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token},trust_env=False,timeout=45) as h:
        async with streamable_http_client(base+"/mcp",http_client=h,terminate_on_close=False) as (read,write,_):
            async with ClientSession(read,write) as session:
                await session.initialize()
                tools=(await session.list_tools()).tools
                print("Tools:",", ".join(t.name for t in tools))
                assert len(tools)==8
                result=await session.call_tool("search_restaurants",{"max_price":300,"max_eta":30,"min_spice":4})
                assert not result.isError,result.content
                matches=result.structuredContent["result"]
                assert matches,"No matching dishes"
                dish=matches[0]["dishes"][0]
                print("Safe match:",dish["name"],dish["price"],dish["eta_minutes"])
                cart=await session.call_tool("add_to_cart",{"dish_id":dish["id"]})
                assert not cart.isError
                preview=await session.call_tool("preview_order",{})
                assert not preview.isError
                rejected=await session.call_tool("place_order",{"confirmation_id":"invalid"})
                assert rejected.isError
                print("Cart preview successful. Invalid confirmation rejected. No actual order placed.")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("url");asyncio.run(main(p.parse_args().url))
