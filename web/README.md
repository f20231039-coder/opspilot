# OpsPilot workspace (web)

Next.js App Router UI for the OpsPilot API: tenant and demo-user switcher, as-of picker, ticket box,
live agent trace (server-sent events), sources with status chips, and the approval card.

```bash
corepack pnpm install
# API in another terminal (repo root): uv run uvicorn opspilot.api.app:create_app --factory --port 8000
corepack pnpm dev            # http://localhost:3000 ; /api/* is forwarded to OPSPILOT_API_URL (default http://127.0.0.1:8000)
corepack pnpm exec playwright test   # smoke tests, API mocked in the browser (no Python, models or keys)
```

An approval sends the hash of the arguments shown on the card; changed arguments go as "Edit & approve".
