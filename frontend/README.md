# Rotala frontend

React (Vite) app for travelers (WBS-3.2 onwards). Requires Node.js 22.

| Task | Command (from `frontend/`) |
|---|---|
| Install | `npm ci` |
| Run with hot reload | `npm run dev` → http://localhost:5173 (calls to `/api` go to the backend on port 8000) |
| Tests (Vitest) | `npm test` |
| Type check | `npm run typecheck` |
| Lint | `npm run lint` |
| Production build | `npm run build` |

API calls go through `src/api/http.ts`. A build with `VITE_API_BASE_URL` calls the API at that
address directly (staging, see `.env.example`); without it they go to `/api` on the page's own
origin.

Tests live in `tests/unit/frontend/` like all other tests (CONTRIBUTING §3). `vite.config.ts`
points Vitest there and resolves their imports from this folder; `@/` means `frontend/src/`.
