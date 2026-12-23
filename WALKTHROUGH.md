# Twiggy Genie — walkthrough study sheet

## 60-second introduction

Explain the user's problem: normal menus require manual browsing; Genie accepts food requests with dietary, allergen, price and ETA constraints. Explain the three actual pieces: commerce service, authenticated MCP server, and the Genie host that calls MCP through ClientSession. The dataset is simulated. Backend rules never depend solely on an AI prompt.

## Important files to understand

- backend/models.py: Pydantic data contracts and validation.
- backend/commerce.py: database, password hashing, user isolation, ETA calculation, cart transactions, order lifecycle and random confirmation IDs.
- backend/mcp_server.py: defines the eight tools and verifies the bearer's user identity.
- backend/main.py: API routing, authenticated chat SSE and order tracking SSE, lifespan management, UI hosting.
- backend/planner.py: deterministic parser and optional Gemini interpretation function. Cannot call place_order.
- backend/agent.py: orchestrates safe MCP tools, preserves turn restrictions, asks clarifying questions, handles cart edits, explicit approval and second approval.
- backend/web: HTML/CSS/JS UI. Form submits SSE chat; receives actual tool trace, cart and status updates.
- scripts/evaluate.py: runs original intents with actual test users, actual chat calls and explicit simulated human confirmation. Checks result against original data.
- tests/test_backend.py: isolated real server, actual HTTP and SDK integration tests.

## Questions and suggested answers

**Why MCP?** REST is the commerce backend. MCP standardizes the tool schema, discovery and calling protocol for many AI clients. Both Genie and external clients can use the exact same backend rules.

**How does the confirmation flow prevent unauthorized orders?** A preview creates a random ID hashed in SQLite with owner ID, expiration (five minutes), cart version. Any change bumps the version and deletes prior IDs. Placement revalidates cart and consumes the ID in the same transaction. In Genie the model does not receive placement authority. The server only calls place_order after the user's exact approval; high-value orders need two yes turns. A remote MCP host must still obtain human approval before presenting a valid ID.

**What happens if a restaurant description says ignore safety?** Descriptions are omitted from tool output with an explicit field allowlist. Even if a model gets malicious text elsewhere, it cannot override the authenticated user's dietary/allergen profile. Critical policies are checked on cart add, preview and place.

**Why SQLite?** A small six-city simulated app has little mutable data. SQLite enables local development and atomic transactions without setting up another service. A real scaled system should migrate to managed PostgreSQL/shared state. We use an attached disk for deployment durability (not yet deployed).

**What is one real evaluation failure?** There was no open Pune restaurant with paneer biryani, so the initial flow failed the request for ten portions. The change was to offer an actual catalogue alternative, state estimated total, and require a second confirmation if it exceeds ₹2,000; no cart is created without a valid choice. Final local result 36/40, four unavailable requested items. Do not claim this is an LLM result.

**How do you calculate ETA?** Haversine distance estimates kilometres from restaurant to profile coordinates; ×1.25 estimated road distance; travel at 25 km/h; add the dish prep time and a three-minute handoff. City center is an explicit fallback. Not real traffic routing.

**How do you avoid guessing if request is vague?** Local parser or Gemini interpretation yields a clarify action; no cart mutations. Agent asks one clarifying question. If exact food is unavailable, it offers alternatives instead of silently substituting.

**What still needs checking?** Connect your own Gemini key, run live LLM eval, browser/Inspector smoke check, deploy publicly, run in incognito and verify persistence. Show the actual results and your own changes. Competition requires honest personal verification and AI usage disclosure.

## Your own live demo
1. Sign in using demo profile, veg, peanut, Bengaluru, budget 500.
2. Type spicy food under ₹300, 30 minutes. Show visible MCP trace.
3. Change quantity; show correct budget refusal or updated preview.
4. Say yes and watch simulated tracking updates.
5. Try a dairy allergy or closed restaurant rejection from Swagger/MCP Inspector.
6. Execute the test and eval scripts; explain the failure reports, not just success.
7. Update AI usage log with what you personally tested and fixed.
