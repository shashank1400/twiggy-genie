# 22 December — Learn and verify the backend

Time target: 2–3 hours on your Windows laptop.

1. Follow README and start FastAPI locally.
2. Open /docs. Run /health and explain why it returns 120 and 3000.
3. Run /api/eval/token with the vegetarian example. Authorize Swagger using the returned bearer token.
4. Search spicy vegetarian dishes under ₹300 and ETA <= 30 minutes. Record one returned dish ID and compare the response with the JSON catalogue.
5. Add that dish using POST /api/cart. Preview the order, copy the confirmation ID, and place it only after reviewing the cart.
6. Attempt to reuse the confirmation ID; it must fail. Explain why the cart version and transaction are necessary.
7. Create another token (second user). Try tracking the original order with that token. It must fail.
8. Run the unit/integration command and read the assertions of each test.
9. Make one own improvement. Example: validate that actual registrations supply both delivery address and coordinates, but preserve the required minimal /api/eval/token contract. Add a test and re-run.
10. In your own new GitHub repository, commit the verified changes. Do not fake commit dates or history.

## Walkthrough practice

- What are the eight MCP tools and why use MCP instead of independent AI-specific APIs?
- Why is a confirmation token insufficient to prove actual human approval? How will Genie enforce that?
- How do we prevent a user's cart from accessing another user's data?
- Why do we re-check allergens at add, preview, and place?
- What happens when a token or preview expires?
- Which fields are omitted from tools to prevent data-borne prompt injection?
- How is ETA approximated? Which assumptions should we replace with a map-routing service?
- Explain the difference between an integration test and end-to-end sample intent evaluation. Then continue to WALKTHROUGH.md for the completed local app.

Keep a written AI usage log. Be ready to explain every code choice, test and bug you personally checked.
