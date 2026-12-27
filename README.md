# Twiggy Genie — AI Food Ordering over MCP

An end-to-end AI food commerce platform, Streamable HTTP MCP server (`/mcp`), and Genie conversational web assistant with code-enforced diet, allergen, budget, and prompt-injection guardrails.

## Features Implemented
- **M1 Auth & Profile:** Signup/Login + `POST /api/eval/token` with per-user isolation (`veg`, `jain`, `eggetarian`, `nonveg`, allergens, budget, city).
- **M2 Commerce API:** Seeded with 120 restaurants & 3,000 dishes. Computes `delivery_eta = prep_minutes + distance_travel_time`, enforces `is_open` rules, and runs a 5-stage order simulator (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`).
- **M3 MCP Server (`/mcp`):** Official Python MCP SDK Streamable HTTP server with Bearer auth exposing `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order`.
- **M4 Genie Web Agent:** Streaming SSE chat with visible tool-call trace, multi-turn cart edits, clarifying questions on ambiguous prompts, and mandatory cart preview confirmation.
- **M5 Code-Level Guardrails:** Hard blocks on allergens, diet violations, closed restaurants, unconfirmed >₹2,000 orders, expired/reused `confirmation_id`s, and regex + structural sanitization against prompt injections in restaurant descriptions.
- **M6 Evals:** Automated end-to-end evaluation harness in `evals/run_evals.py`.
- **Bonus Features:** Voice input ordering (Web Speech API), Hinglish conversational support, and real-time order progress tracking in UI.

## Local Setup
1. Clone the repository and install dependencies:
   ```bash
   pip install -r requirements.txt
