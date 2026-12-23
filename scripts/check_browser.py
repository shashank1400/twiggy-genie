"""Optional Chromium/Playwright end-to-end UI smoke check."""
import os,sys,tempfile,socket,subprocess,time
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    with socket.socket() as s:s.bind(("127.0.0.1",0));port=s.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    env={**os.environ,"TWIGGY_DB":tmp+"/browser.sqlite3","MCP_INTERNAL_URL":base+"/mcp","PUBLIC_BASE_URL":base,"GENIE_PLANNER":"local"}
    with open(tmp+"/log","w+") as log:
        server=subprocess.Popen([sys.executable,"-m","uvicorn","backend.main:app","--port",str(port)],cwd=ROOT,env=env,stdout=log,stderr=log)
        try:
            with httpx.Client(trust_env=False) as h:
                for _ in range(100):
                    try:
                        if h.get(base+"/health").status_code==200:break
                    except httpx.HTTPError:time.sleep(.1)
            with sync_playwright() as p:
                kwargs={"headless":True,"args":["--no-sandbox"]}
                if Path("/usr/lib/chromium/chromium").exists():kwargs["executable_path"]="/usr/bin/chromium"
                browser=p.chromium.launch(**kwargs)
                page=browser.new_page(viewport={"width":1440,"height":900})
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(base)
                page.locator("#auth-submit").click()
                page.wait_for_selector("#auth-dialog",state="hidden")
                page.screenshot(path=str(Path(tempfile.gettempdir())/"twiggy-desktop.png"),full_page=True)
                page.locator("#chat-input").fill("Order a vegetarian spicy dish under 300, no peanuts, within 30 minutes")
                page.locator("#send").click()
                page.wait_for_selector("#approval",state="visible",timeout=30000)
                page.wait_for_function("!document.querySelector('#send').disabled")
                assert int(page.locator("#count").text_content())==1
                assert page.locator("#total").text_content().startswith("₹")
                page.screenshot(path=str(Path(tempfile.gettempdir())/"twiggy-preview.png"),full_page=True)
                page.locator("#confirm-btn").click()
                page.wait_for_selector("#tracking",state="visible")
                page.wait_for_function("!document.querySelector('#send').disabled")
                assert int(page.locator("#count").text_content())==0
                page.screenshot(path=str(Path(tempfile.gettempdir())/"twiggy-tracking.png"),full_page=True)
                page.set_viewport_size({"width":390,"height":844})
                page.reload()
                page.wait_for_selector("#auth-dialog",state="hidden")
                page.screenshot(path=str(Path(tempfile.gettempdir())/"twiggy-mobile.png"),full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert not errors,errors
                browser.close()
                print("PASS: desktop auth, streaming preview, live cart, confirm, tracking, mobile overflow, no JS exceptions")
        finally:
            server.terminate();server.wait(timeout=10)
