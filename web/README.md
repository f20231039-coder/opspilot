# OpsPilot website (web)

A one-page Next.js site: pick a ticket, watch the agents work step by step, then approve or reject the
action they propose.

- **Replay mode (default):** plays the real recorded runs in `public/runs`, made by
  `uv run python -m opspilot.demo.record` from `configs/demo_tickets.yaml`. Needs no backend, so the site
  can be hosted for free.
- **Live mode:** when the OpsPilot API answers on `/api/health` (see `next.config.ts` for the proxy), a
  "Run live" switch appears and tickets run for real as the chosen demo user.

```bash
corepack pnpm install
corepack pnpm dev        # http://localhost:3000
corepack pnpm test       # unit tests (Vitest)
corepack pnpm exec playwright test   # browser tests, with the API mocked
corepack pnpm build
```

Set `NEXT_PUBLIC_GITHUB_URL` to show the GitHub and report links.
