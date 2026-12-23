# Deployment and competition checklist

The working source is published at https://github.com/shashank1400/twiggy-genie and deployed on Railway. Do not disclose credentials or API keys in chat. Keep a truthful commit history and disclose AI assistance.

## A. Create a fresh public GitHub repository

1. Sign in to https://github.com on your account.
2. If reproducing from a fresh workspace, create a new empty public repository, e.g. `twiggy-genie`, with no auto-generated README if you will push your extracted folder. Confirm it is created in the allowed competition window.
3. Open the project folder in VS Code. Before any commit, inspect `.gitignore` and confirm `.env`, credentials and SQLite DBs are excluded.

```powershell
git init
git add .
git status
git diff --cached --stat
git commit -m "Build verified Twiggy commerce and Genie demo"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/twiggy-genie.git
git push -u origin main
```

Commit meaningful improvements and tests across actual days. Do not backdate or fabricate commit history. Verify the repo visibly contains README.md and ARCHITECTURE.md. GitHub Actions runs integration tests, JS syntax check and local 40-intent evaluation.

## B. Deploy as a single service with persistent SQLite (Railway)

**Live instance:** https://twiggy-genie-production-fda4e9b6.up.railway.app  
**Public health:** https://twiggy-genie-production-fda4e9b6.up.railway.app/health  
**Remote MCP:** https://twiggy-genie-production-fda4e9b6.up.railway.app/mcp

Deployment completed and was independently verified on 23 December 2026. No payment or card verification was made. The Railway dashboard showed a 30-day/$5 trial at setup; free trial credits are limited, and the requirement to stay online until 31 January is not yet guaranteed. Monitor usage, trial expiration, plan eligibility, and sleeping/cold starts. Never select a paid plan or attach a payment method without approval.

To reproduce:
1. Create a Railway project, production environment, and empty service named `twiggy-genie`. Keep scope limited to this project.
2. In project settings, create a production project token. In the GitHub repository's Settings → Secrets and variables → Actions, save it as encrypted `RAILWAY_TOKEN`. Do not store it in any source file, log, chat, or environment example.
3. Run the [Deploy Twiggy Genie to Railway workflow](.github/workflows/deploy-railway.yml) manually on main. It uses the official Railway CLI with the project's token to deploy the checked-out Dockerfile from source. No broad Railway GitHub app grant is required.
4. Set healthcheck path `/health`; attach a persistent volume at `/app/runtime`. Set `TWIGGY_DB=/app/runtime/twiggy.sqlite3` and `PORT=8000`. Keep a single replica.
5. After the app runs, generate a Railway HTTPS domain pointing to port 8000; set `PUBLIC_BASE_URL` to the exact HTTPS base URL so MCP metadata points to the remote host. Redeploy. Enable serverless sleeping to conserve free credits (initial requests may be slow).
6. Enable `GENIE_PLANNER=auto` (default). To test real model-assisted intent interpretation, privately configure `GEMINI_API_KEY` and an available function-calling `GEMINI_MODEL`, after verifying pricing and free quota; the deployed demo currently uses the local deterministic planner.
7. Verify the public homepage, 120/3000 catalogue counts, and authenticated MCP with `python scripts/check_mcp.py https://YOUR-HOST`. Run the [public smoke workflow](.github/workflows/verify-live.yml), adjusting its base URL if re-deployed elsewhere. The workflow passed an independent clean Chromium browser demo, simulated order preview and confirmation, tracking and mobile layout check. The full live-LLM eval and MCP Inspector manual check remain pending.

Verified workflow runs: [deployment](https://github.com/shashank1400/twiggy-genie/actions/runs/51274240298), [public smoke tests](https://github.com/shashank1400/twiggy-genie/actions/runs/51274844876).

**Alternative paid hosting:** The included `render.yaml` blueprint specifies a paid Docker service with a persistent disk. Do not activate it unless charges are explicitly approved. See https://render.com/docs/disks and https://render.com/docs/blueprint-spec.

For local Docker: `docker build -t twiggy-genie .` then `docker run --rm -p 8000:8000 -v twiggy-data:/app/runtime twiggy-genie`. Container build and health smoke test passed in GitHub Actions; the actual deployed Railway image also passed health checks. Keep real provider credentials private.

## C. Submission — three lines (adapt honestly)

Twiggy Genie is an AI-assisted food ordering demo with a FastAPI commerce backend and authenticated Streamable HTTP MCP tools over the official restaurant and dish dataset.
Genie uses the same MCP tools for chat, live cart, preview, human confirmation and simulated order tracking, with diet, allergen, budget and prompt-injection safeguards.
It includes reproducible integration tests and sample-intent evaluations; model-assisted intent interpretation is configurable with Gemini.

Only claim live deployment, Gemini results or features you have personally verified. Do not use the submission checkbox until you can truthfully attest to competition rules.

## D. Walkthrough topics
- Explain why MCP is a standard adapter versus a REST API, and why Genie calls it instead of directly adding an item in the DB.
- Explain how confirmation IDs are single-use, tied to cart version/user and expiry. Explain why human consent is still separate.
- Demonstrate real diet, allergy, city, budget and closed-restaurant rejections.
- Explain one failed eval: Pune paneer biryani availability, improved safe alternative handling, 4 unavailable intent cases.
- Demonstrate actual multi-turn cart edit, stale confirmation rejection and two yes messages above ₹2,000.
- Explain SQLite single-service trade-off and why durable hosting needs persistent storage.
- Show your own modifications and verification, honest AI usage and limitations.
