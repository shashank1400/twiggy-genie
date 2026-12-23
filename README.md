# Twiggy Genie — AI-assisted food ordering demo

A full-stack, simulated food-ordering solution for the India AI Open AI Engineer Build brief. The given catalogue contains 120 restaurants in six cities, 3,000 dishes and 40 evaluation intents. All original IDs are preserved. No real money, food delivery, or third-party restaurant orders are involved.

**Verification:** local backend and MCP integration tests pass; end-to-end intent evaluation is reproducible in the no-key deterministic mode. Gemini integration is included but needs an API key and live evaluation. The public Railway deployment, its HTTPS health/home endpoints, authenticated remote MCP SDK smoke test, and clean Chromium browser ordering flow passed on 23 December 2026. The hosted mode is currently the local deterministic planner; the live Gemini model remains unverified. The supplied starter uses AI-generated code; the contestant must understand, test, adapt, and disclose all AI assistance before submission.

## Architecture and stack

- **Frontend:** responsive HTML/CSS/JavaScript, served from the FastAPI app (single-service deployment, no Node build).
- **Commerce API:** FastAPI + SQLite, structured catalogue from official dataset.
- **MCP:** official Python MCP SDK, Streamable HTTP, typed tools, per-user bearer token.
- **Genie:** deterministic orchestrator over actual MCP client; optional Gemini function calling to interpret natural language into a constrained plan.
- **Streaming:** HTTP SSE events for actual tool calls, reply text and cart/confirmation results.
- **Testing:** Python unittest, HTTPX, MCP ClientSession, evaluation runner. Optional Playwright UI check.

See [ARCHITECTURE.md](ARCHITECTURE.md) for diagram, data model and trade-offs.

## 1. Run locally on Windows

Extract and open the `twiggy-genie` folder in VS Code. For a one-command Windows setup, double-click `run-windows.bat` (requires Python and internet for dependencies), or run these steps in PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

If script execution prevents venv activation, use:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8000
```

Visit **http://127.0.0.1:8000**. Select Try demo, choose city/diet/allergens/budget and start chatting. Regular sign up and sign in are also provided. No API key is needed in local-demo mode.

Sample local demo settings: Bengaluru, Vegetarian, peanut exclusion, ₹500.

Try:
- Order something spicy under ₹300 that arrives within 30 minutes, no peanuts, I am vegetarian.
- Show my cart.
- Make it two (Genie checks the original budget).
- Swap the dosa for something less spicy.
- Preview cart.
- Yes (explicit confirmation; above ₹2,000 it requires one additional yes).
- Track my last order.
- Cancel my last order (only before preparation).

For account testing, create `student@example.com`, password `testing123` via signup on your own instance; there is no pre-created shared account. Real users should provide delivery address and coordinates. The current UI permits a city-centre fallback for demo use when coordinates are missing.

## 2. Enable Gemini (optional for local demo; required to verify real LLM mode)

Create a Gemini API key using your own Google AI Studio account. Keep it private. Copy `.env.example` to `.env`, set `GEMINI_API_KEY` and a function-calling-capable `GEMINI_MODEL` available on your account. Model identifier is configurable; provider availability and billing must be checked with your account.

```powershell
Copy-Item .env.example .env
# Edit .env locally in VS Code, then:
python -m uvicorn backend.main:app --env-file .env --port 8000
```

Gemini's `generateContent` function call returns a structured `interpret_order` plan. The model never receives the order placement function or a preview ID. Genie validates the plan and performs safe, authenticated MCP calls. Exact human approval messages bypass the LLM entirely. Unknown model errors trigger a labeled local fallback; no key or response is printed to the UI. The model receives order text and minimal cart item names/quantities, not stored addresses, tokens or confirmation IDs.

Documentation: https://ai.google.dev/gemini-api/docs/function-calling and https://ai.google.dev/api/generate-content.

## 3. Commerce API and evaluation token

Swagger docs: **http://127.0.0.1:8000/docs**.
Health: **http://127.0.0.1:8000/health**.

Required automated test contract: create a fresh user with POST /api/eval/token and use the returned token as the MCP bearer token.

```powershell
$profile = @{diet="veg"; allergens=@("peanut"); city="Bengaluru"; budget=500} | ConvertTo-Json
$token = (Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/eval/token" -Method Post -ContentType "application/json" -Body $profile).token
```

Supported diet values: veg, jain, eggetarian, nonveg. Allergens: peanut, tree_nut, dairy, egg, gluten, shellfish, soy. Profile city is one of Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune. Each test token creates its own user; tokens expire after 24 hours. Use `Authorization: Bearer <token>`.

Regular auth endpoints:
- POST /api/auth/signup (email, password, nested profile)
- POST /api/auth/login (email, password)
- POST /api/auth/logout (revokes current token)
- GET and PUT /api/profile (changing profile clears cart and pending confirmation)

Commerce:
- POST /api/restaurants/search
- GET /api/restaurants/{restaurant_id}/menu
- GET and POST /api/cart
- POST /api/orders/preview
- POST /api/orders
- GET /api/orders/{order_id}
- GET /api/orders/{order_id}/events (authenticated SSE tracking updates)
- POST /api/orders/{order_id}/cancel

Chat:
- POST /api/chat, JSON `{"message":"..."}`, streams SSE tool_start, tool_end, text and done events.
- POST /api/chat/reset clears pending chat confirmation.
- GET /api/genie/status shows configured planner mode.

## 4. MCP client setup

URL: `http://127.0.0.1:8000/mcp`. Protocol: Streamable HTTP. Auth: Bearer token from /api/eval/token (above) or login. Exact tool names:

| Tool | Purpose |
|--|--|
| search_restaurants | Search city/cuisine/name/dish, price, rating, ETA, spice; diet and allergens enforced |
| get_menu | Return structured profile-filtered menu |
| add_to_cart | Add, set quantity, or remove dish; server checks all constraints |
| view_cart | Show cart and totals |
| preview_order | Validate cart, issue short-lived confirmation_id |
| place_order | Requires confirmation_id; high totals require extra_confirmation |
| track_order | Track owned order only |
| cancel_order | Cancel owned order before preparation |

Run a real SDK smoke test against any running solution:

```powershell
python scripts/check_mcp.py http://127.0.0.1:8000
```

MCP Inspector: run `npx @modelcontextprotocol/inspector` (Node required), choose Streamable HTTP, enter endpoint URL and the Authorization header with Bearer token, then list tools and call search_restaurants. The Python SDK real-client test was verified here; Inspector itself remains to be checked. Client must support manually configured bearer authentication; full OAuth interactive discovery/sign-in is not implemented.

## 5. Reproduce tests and intent evaluation

```powershell
python -m unittest discover -s tests -v
python scripts/evaluate.py --output eval-results.json
```

The runner starts an isolated local server/database by default, creates a fresh evaluation user for each request, sends the original sample text over streaming chat, records actual MCP tool calls, checks cart/order against original catalogue, refuses premature placement, and sends a test-only explicit yes after a preview. Expected clarifications, refusals and high-value warnings are evaluated separately. Positive ordering tasks fail if no safe exact-food order is prepared. Alternatives are not counted as completed orders unless the intent permits them. Cost is zero in local rule-based mode because it does not call an LLM.

For real Gemini eval, set the environment key (from your own account), then:

```powershell
python scripts/evaluate.py --gemini --output eval-gemini-results.json
# Or test an already deployed instance:
python scripts/evaluate.py --url https://YOUR-LIVE-HOST --gemini --output eval-live-results.json
```

The script records planner modes, usage if returned, successes, failures, violations, total cost (null if unknown), per-intent latency and actual tool counts. Provide current input/output USD per million billing rates via `GEMINI_INPUT_USD_PER_MILLION` and `GEMINI_OUTPUT_USD_PER_MILLION` to estimate LLM cost. Any local_fallback rows are **not** verified successful live-model calls. A configured Gemini key alone does not validate M6 in LLM mode.

Optional browser integration smoke test:
```powershell
pip install -r requirements-dev.txt
python -m playwright install chromium
python scripts/check_browser.py
```
The original local environment lacked a working Chromium binary. The hosted clean-browser interaction smoke test subsequently passed in GitHub Actions: demo signup, streaming chat, cart preview and simulated order confirmation, tracking, mobile overflow and no JavaScript exceptions. See the public verification workflow below.

## 6. Measured results

<!-- EVAL_RESULTS_START -->
**Actual local results:** 18/18 HTTP + MCP + Genie's chat integration tests passed.

| Sample-intent metric | Measured value |
|---|---:|
| Intents run | 40 |
| Task successes | 36 (90%) |
| Constraint violations (in staged carts/placed orders) | 0 |
| Average MCP tool calls per intent, including explicit test confirmation | 5.38 |
| Mean wall-clock latency including confirmation | 289.7 ms |
| LLM tokens and estimated API cost | 0 tokens / $0.00 (local mode) |

Failures: intent 15 (chicken biryani for two, Delhi), 20 (dessert under ₹150, Mumbai), 29 (chicken biryani for two, Pune) and 34 (dessert under ₹150, Hyderabad). The provided catalogue had no open exact matching restaurant options for these requests. The system offers alternative choices without silently staging a replacement. See [eval-results.json](eval-results.json) for each actual outcome.

Timing varies by machine. Local-mode success is not a claim of Gemini success. Live model and hosted tests must be run separately.
<!-- EVAL_RESULTS_END -->

One observed failure and improvement: first run missed the case requesting ten paneer biryanis with a ₹400 profile budget. There is no open restaurant in Pune offering that dish. Genie previously returned only a generic refusal. It now searches for real safe alternatives, explains their actual estimated total and calls out a second confirmation if the cost exceeds ₹2,000, without changing the cart or inventing prices. Remaining no-match cases are left as failures, not inflated successes.

## 7. Deploy and submit

**Live demo:** https://twiggy-genie-production-fda4e9b6.up.railway.app

**MCP endpoint:** https://twiggy-genie-production-fda4e9b6.up.railway.app/mcp (per-user bearer token from `POST https://twiggy-genie-production-fda4e9b6.up.railway.app/api/eval/token`).

**Health:** https://twiggy-genie-production-fda4e9b6.up.railway.app/health returned 120 restaurants and 3,000 dishes. **API docs:** https://twiggy-genie-production-fda4e9b6.up.railway.app/docs.

Railway deployment uses the Dockerfile, an authenticated project-scoped Railway CLI deployment workflow, port 8000, `PUBLIC_BASE_URL`, and a persistent SQLite volume at `/app/runtime`. The credential is an encrypted repository Actions secret, never a committed file. Serverless idle sleeping is enabled to conserve trial credits. No card or payment was used for the deployment. The trial is finite; continued availability through 31 January must be monitored and a free plan transition verified, not assumed.

[Deployment workflow](https://github.com/shashank1400/twiggy-genie/actions/runs/51274240298) passed. [Independent public verification](https://github.com/shashank1400/twiggy-genie/actions/runs/51274844876) passed: exact catalogue sizes, public HTML, all eight MCP tool names, safe spicy vegetarian option under ₹300 within 30 min, invalid confirmation rejected, fresh-browser simulated ordering and mobile layout. The hosted smoke test was local-planner mode, not a full Gemini evaluation.

See [DEPLOYMENT.md](DEPLOYMENT.md) for reproducible setup and hosting limitations.

## 8. Feature status

| Requirement | Status |
|--|--|
| M1 Auth and data model | Implemented, tested |
| M2 Commerce API + lifecycle | Implemented, tested |
| M3 Remote-compatible MCP | Exact eight typed tools, authenticated local and public HTTP SDK client checked; Inspector UI pending |
| M4 Genie agent | Local orchestration, multi-turn edits, clarification and human-confirmation gate tested; Gemini interpretation code included, live API test pending |
| M5 Guardrails | Code-level diet/allergen/budget/open/confirmation and data injection safeguards tested; no food cross-contact certification |
| M6 Eval | Reproducible results for 40 intents in local mode; live LLM evaluation pending |
| G1 Streaming/trace | Implemented, HTTP event tests passed |
| G2 Preference memory | Last successful dish ("my usual") stored per user and rechecked |
| G3 Live tracking | Authenticated SSE status events pushed into chat; browser polling fallback |
| Voice bonus | Browser Web Speech input/output implemented; browser compatibility and microphone access unverified |
| Public hosting | Deployed on Railway; independent public HTTPS, remote MCP and browser smoke passed (23 Dec); January uptime not guaranteed |

## 9. Technical decisions and limitations

- SQLite with a persistent volume, one server process, instead of PostgreSQL, makes a small simulated deployment easier. Use a managed database and shared locking/rate limiting for horizontal scale.
- Only catalogue-supplied allergen labels are checked, not kitchen cross-contact. Unsupported declared allergens fail closed at the profile level; free-text parsing is not exhaustive.
- One restaurant per cart; no taxes, fees, real payment or fulfillment. Profile budget is a hard maximum and per-chat user budget/spice/ETA constraints are enforced by Genie as well. Profile changes deliberately clear cart and confirmations.
- ETA approximate: Haversine distance × 1.25 road factor at 25 km/h plus prep and 3 min handoff. If not provided, coordinates use an approximate city centre. This is not a real map-routing estimate.
- Simulated status derives from the persisted order timestamp, 15 seconds per stage. Current cart and order data survive restart; raw pending Genie preview ID is held only in memory so a new preview is necessary after restart.
- Confirmation is random, single-use, bound to user and cart version, expiring in five minutes. External MCP clients must receive human approval before tool placement; possession of an ID cannot establish human intent. Genie enforces explicit yes and second yes for high-value orders itself.
- Restaurant descriptions are intentionally omitted, not fed to the model. Names, dish IDs, numeric fields and enums are used as data. Direct SQL parameter binding and password scrypt hashing; tokens and confirmation digests stored at rest. Basic instance-local login, signup and eval creation throttling.
- Public /api/eval/token intentionally provisions isolated demo users; do not use this design as a production commerce system. A publicly deployed demo requires HTTPS, operational monitoring, storage and cost planning.

## AI usage log

22 December 2026: ChatGPT-assisted initial design, implementation of commerce backend, MCP tools, local and Gemini planners, Genie UI, confirmation state machine, testing, evaluation, documentation and deployment configuration. AI inspected the official dataset, ran integration/eval scripts, identified a real failure and improved alternative handling. Gemini and browser were not run successfully in the original local environment. 23 December 2026: ChatGPT assisted repository publication, configuring Railway with a project-scoped deployment token, persistent volume, public HTTPS, CI container build and public smoke tests. The public health, remote MCP SDK, and clean browser ordering tests passed. Gemini provider integration remains untested. Contestant should record their own verification and modifications, test real Gemini, and disclose AI assistance truthfully. Do not claim sole unaided authorship.
