# Twiggy Genie — Architecture

## System overview

```mermaid
flowchart TD
  B[Browser / Genie chat, cart, profile] -->|HTTPS + bearer + SSE| API[FastAPI REST and Chat]
  E[External MCP-capable assistant] -->|HTTP Streamable /mcp + bearer| MCP[Official FastMCP server]
  API --> A[Genie orchestration / per-user state]
  A -->|text + minimal cart summary| L[Gemini interpret_order function / optional]
  L -->|typed intent, no placement permission| A
  A -->|same authenticated MCP ClientSession| MCP
  API --> C[Commerce service]
  MCP --> C
  C --> CAT[Official JSON catalogue / original IDs]
  C --> DB[(SQLite persistent mutable state)]
  A --> DB
```

Frontend is same-origin to avoid loose CORS. Both MCP and REST call the same commerce service rather than duplicating safety logic. Gemini, when configured, interprets intent; the model does not control confirmation, profile or order IDs.

## Data model

```mermaid
erDiagram
    USERS ||--o{ TOKENS : authenticates
    USERS ||--o{ CART : owns
    USERS ||--o{ CONFIRMATIONS : owns
    USERS ||--o{ ORDERS : owns
    USERS ||--o| CHAT_STATE : owns
    RESTAURANTS ||--o{ DISHES : serves
    DISHES ||--o{ CART : selected
```

Catalogue is loaded from official JSON at startup and indexed by original IDs in memory. SQLite persists all mutable user-scoped data. Orders snapshot dish names, quantity, price and ETA at placement.

| Table | Key information |
|---|---|
| users | unique identifier, email, salted scrypt hash, profile, cart version |
| tokens | SHA-256 token digest, owner, expiry |
| cart | compound key user + dish, quantity |
| confirmations | SHA-256 confirmation digest, owner, cart version, expiry |
| orders | ID, owner, immutable items snapshot, total, timestamp, cancelled flag |
| chat_state | owner, conversational constraints, last order and last successfully ordered dish |

Raw preview IDs are held in process memory, not persisted in chat_state. They expire after five minutes. Server restarts require a new Genie preview. External MCP previews have a DB digest and are validated against the exact owner, expiry and version.

## Order flow

```mermaid
sequenceDiagram
  participant U as User
  participant G as Genie
  participant M as MCP
  participant C as Commerce
  U->>G: Food request and constraints
  G->>M: search_restaurants
  M->>C: Structured safe filters
  C-->>G: Valid candidate data
  G->>M: get_menu, add_to_cart
  M->>C: Independent code-level policy checks
  G->>M: view_cart, preview_order
  M-->>G: Preview + confirmation ID + expiry
  G-->>U: Show cart, price, ETA and ask yes
  U->>G: Exact yes
  alt Total > ₹2,000
    G-->>U: Ask again
    U->>G: Second exact yes
  end
  G->>M: place_order(confirmation_id)
  M->>C: Atomic confirmation and policy check
  C-->>U: Order placed, status simulated
```

## Guardrails

- Auth identity comes from the bearer token, never tool arguments.
- Strict diet intersection and allergen union; quantity and price validated before mutation. Cart changes are transactional, so a rejected mutation leaves the old cart unchanged. Backend revalidates at preview and placement.
- Agent merges explicit user restrictions with profile and prior turn constraints. It uses typed search filters and rechecks the selected dish and cart. A model cannot relax explicit restrictions; supported allergies only are represented.
- Allowlisted restaurant output omits description fields containing prompt injection. Gemini gets only user text and minimal cart summary. It produces an interpretation plan, not a raw executable instruction.
- Exact explicit approval messages alone advance Genie confirmation state. Any intervening non-approval message cancels its pending approval; cart edits also invalidate DB previews.
- Random ID binds a specific user and cart revision for five minutes. The DB transaction consumes it on success, so replay and cross-user use fail. High-value orders require the additional flag; Genie only sets it after the second human yes.
- One user lock per live process prevents concurrent chat turns; DB transactions serialize writes. External MCP callers still must obtain actual human approval, because the service cannot infer host consent from a bearer token.

## Ask versus act
Local interpreter handles common requests; optional Gemini returns typed fields. If user has no actionable preferences, references a missing cart item, supplies an unsupported allergy or conflicts with budget/diet, ask one clear question or safely refuse. Specific, valid requests search and stage a cart. If a requested meal is unavailable, offer explicitly labeled alternatives without automatically ordering them. Even a staged cart never becomes an order until explicit confirmation.

## Delivery and cost estimates
ETA is preparation minutes + estimated travel based on Haversine distance, 1.25 road factor, 25 km/hour and three minutes handoff. Centre coordinates are approximations for eval users with no address coordinates. Orders advance PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED in 15-second simulated steps; early cancellation is possible. Cart totals are from the original price list only, with no simulated extra fees.

## Trade-offs

- FastAPI mounts the official remote Streamable HTTP server at /mcp, rest routes and static frontend in one process. This simplifies deployment but requires single-process coordination for chat approval; use a distributed lock/state store in production.
- SQLite supports transactional local persistence; deploy with an attached disk. Migration to PostgreSQL is a future scalability improvement, not implemented.
- The chat reply is emitted as SSE word chunks once a grounded tool result is available. Tool traces are streamed as actual calls happen. UI status receives authenticated SSE order events, with polling fallback.
- User profiles and token hashes are private DB data; only nonsecret source/dataset should be committed.
- Evaluation uses actual chat SSE and MCP over HTTP, not fabricated model answers. No-key mode has narrower natural-language coverage than a real LLM. Live Gemini evaluation and public deployment remain required verification steps.
