# GlobalChatbot Super Admin Panel

Standalone platform-owner console located in `admin/`, strictly isolated from customer workspace auth and sessions.

## Architecture

- **Backend (`admin/backend/`)**: FastAPI application running on its own port (`8002` by default) with:
  - Separate staff identity store (`staff_users`, `staff_sessions`, `staff_invites`)
  - Mandatory RFC 6238 TOTP MFA enrollment and verification + one-time recovery codes
  - Separate signing secret (`ADMIN_JWT_SECRET_KEY`), `gcb_admin_refresh` cookie (`Path=/admin/auth/refresh`), 8h absolute / 30m idle session timeouts, 5m step-up re-authentication, and IP allowlist enforcement
  - Full 7-role RBAC matrix (`owner`, `ops`, `support`, `finance`, `security`, `cs`, `analyst`) enforced server-side
  - Hash-chained SHA-256 append-only WORM audit log (`admin_audit_events` + `logs/admin_worm/audit_worm.jsonl`)
  - Two-person approval queue (`approval_requests`) blocking self-approval and executing all 9 critical actions
  - Time-boxed, audited break-glass workflow for scoped content inspection (`Zero-Content Default` everywhere else)
  - All 15 operational, commercial, security, governance, and analytics modules wired to the shared SQLAlchemy database, Qdrant, and Redis cache
- **Frontend (`admin/frontend/`)**: React 18 + TypeScript + Tailwind CSS SPA styled with the GlobalChatbot Cohere 2026 design system (`#ffffff`, `#eeece7`, `#003c33`, `#17171c`, `#071829`) with light/dark theme support.

## Quickstart

1. Build the admin SPA:
   ```bash
   cd admin/frontend
   npm ci --offline
   npm run build
   ```
2. Run the standalone Super Admin API + SPA server (from repo root):
   ```bash
   .venv/bin/python -m admin.backend.main
   ```
   Or start Vite dev server (`http://localhost:5174`) alongside backend (`http://localhost:8002`):
   ```bash
   cd admin/frontend && npm run dev
   ```
3. On first visit to `/login`, initialize the Platform Owner account (or configure `ADMIN_OWNER_EMAIL` + `ADMIN_OWNER_PASSWORD` in `admin/.env`) and enroll TOTP MFA.

## Verification

- Backend suite:
  ```bash
  .venv/bin/python -m unittest discover -s admin/tests -t . -v
  ```
- Frontend type-check, build, and tests:
  ```bash
  cd admin/frontend && npm run build && npm test -- --run
  ```
