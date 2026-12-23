# ShopPilot AI — frontend

React interface of ShopPilot AI: Landing Page, accounts (registration, login, logout),
Ma boutique (shop profile and catalogue) and Strategy Lab.
Python (`../backend`) stays responsible for every business rule, score and AI analysis:
this frontend only displays and collects information.

## Requirements

- Node.js `^22.12.0` or `>=24` (required by Vite 8), npm 10 or later.
- The FastAPI backend on `http://127.0.0.1:8000`, started with `SHOPPILOT_AUTH=1` so that each
  account has its own shop (see "Authentication" in `../README.md`, and
  `../backend/docs/STRATEGY_API.md`, `../backend/docs/BUSINESS_API.md`).

## Run locally (two terminals, Windows)

Before terminal 1, activate the Python virtual environment where you installed the backend
dependencies (`requirements.txt` and `requirements-api.txt`, see `../README.md`).

```powershell
# terminal 1, from backend/, with your backend virtual environment activated
$env:SHOPPILOT_AUTH = "1"
python -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000

# terminal 2, from frontend/
npm ci                 # first time only
npm run dev            # open http://127.0.0.1:5173
```

## Commands (from `frontend/`)

```powershell
npm ci                 # install the exact versions of package-lock.json
npm run dev            # http://127.0.0.1:5173, /api and /health proxied to 127.0.0.1:8000
npm run lint           # ESLint
npx tsc --noEmit       # TypeScript, strict mode
npm run test           # Vitest + React Testing Library
npm run build          # type check + production build in dist/
npm run api:types      # regenerate src/api/schema.d.ts from ../backend/docs/openapi.json
npm run test:e2e       # Playwright (prepared; needs `npx playwright install chromium` once)
```

## Structure

```text
src/
  api/            Axios client, error handling, generated types (schema.d.ts), query hooks
  app/            router, providers (theme, queries, motion), layout (sidebar, top bar), modules
  components/     ui/ (shadcn/ui-style components), brand/, feedback/, motion/
  features/       one folder per page (auth, dashboard, business, strategy, settings, coming-soon)
  pages/landing/  public Landing Page
  styles/         design tokens (index.css): brand colours, light and dark themes
```

## Accounts and sessions

- `/connexion` (login) and `/inscription` (registration) call `/api/auth/login` and
  `/api/auth/register`; the backend's French messages are shown (wrong credentials,
  email already used, password rules).
- Every `/app/*` page is private: without a session the visitor is sent to
  `/connexion?next=<requested page>` and comes back to that page after login.
- The session is an HttpOnly cookie set by the backend. The frontend never sees the token and
  keeps no account data (token, password, user) in localStorage or sessionStorage; localStorage
  only holds interface preferences (theme, collapsed sidebar).
- On a `401` from a private API route (expired or revoked session) the cache is cleared and
  the user is sent back to `/connexion`. Logout clears the cache and returns to the Landing Page.
- The browser must reach the API through the Vite proxy (same origin), as `npm run dev` does.

## Rules

- No score, ranking, eligibility or metric is computed in JavaScript.
- Olist simulation data is always labelled as such, never as the merchant's sales.
- No secret in the frontend: no API key, no sensitive `VITE_*` variable. Gemini stays server-side.
- Modules without an integrated backend (Marketing Copilot, Creative Studio, ML + XAI, Learning Loop)
  are shown as "À venir", with no interaction.
- Animations follow `prefers-reduced-motion`.
- Brand colours live in `src/styles/index.css` only; components use semantic tokens.
