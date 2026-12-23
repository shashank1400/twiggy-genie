# Deployment and competition checklist

The working source is packaged locally. Public publication requires a GitHub account and a hosting account. Do not disclose credentials or API keys in chat. Keep a truthful commit history and disclose AI assistance.

## A. Create a fresh public GitHub repository

1. Sign in to https://github.com on your account.
2. Create a new empty repository, e.g. `twiggy-genie`, public, with no auto-generated README if you will push your extracted folder. Confirm it is created in the allowed competition window.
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

## B. Deploy as a single service with persistent SQLite

The Render Blueprint `render.yaml` is in repo root. It specifies a Docker service with a persistent disk and a paid starter plan. Render's official docs state a persistent disk is available on paid services; data on ephemeral filesystems may be lost on restart. Review the actual billing plan and approve any charges yourself.

Official reference: https://render.com/docs/disks and https://render.com/docs/blueprint-spec.

1. Sign into https://dashboard.render.com and link your GitHub repo.
2. Create a Blueprint from the repo and inspect the plan; alternatively create a Docker Web Service from the repo and attach persistent disk at `/var/data`.
3. Set `TWIGGY_DB=/var/data/twiggy.sqlite3`, `ENABLE_EVAL_TOKEN=true`, `GENIE_PLANNER=auto`.
4. Enter your Gemini key as Render's secret environment variable, never as a file in Git. Set `GEMINI_MODEL` to a supported function-calling model on your account.
5. Use generated HTTPS URL as the required live link. The app automatically uses RENDER_EXTERNAL_URL for its public MCP resource URL, and the service PORT for internal MCP loopback. If deploying elsewhere, explicitly set PUBLIC_BASE_URL to your HTTPS host; if your port differs from the default set PORT.
6. Confirm /health returns dataset sizes. Open the site in an incognito browser, create a new demo profile and complete an actual preview → user yes → simulated order flow.
7. From your laptop, run `python scripts/check_mcp.py https://YOUR-HOST`, check Inspector and run the intent eval against the deployed endpoint.
8. Verify real LLM usage rather than local fallback, inspect failure results, and record measured results in README. Keep service and model credentials active until 31 January as required. Do not allow hosting to lapse.

If you use Docker locally instead, `docker build -t twiggy-genie .` then `docker run --rm -p 8000:8000 -v twiggy-data:/app/runtime twiggy-genie`. Add secrets via your environment/hosting settings. Docker build itself has not been run in the current environment.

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
