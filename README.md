# 🌐 GlobalChatbot — Enterprise Multi-Tenant RAG Platform

GlobalChatbot is an enterprise-grade, globally deployable **Retrieval-Augmented Generation (RAG)** chatbot and knowledge base service. It pairs **Qdrant** for high-dimensional vector similarity search, **SentenceTransformers** for high-throughput semantic embeddings, and **Groq** for low-latency LLM answer generation.

The platform provides a modern **React 18** administrative and user dashboard, a **FastAPI** backend with per-user authentication (Argon2id + JWT + HttpOnly refresh cookies), **multi-tenant data isolation** (supports PostgreSQL, MySQL, and SQLite via SQLAlchemy & Alembic), scoped **widget keys**, an embeddable **framework-free Shadow DOM chat widget**, and enterprise supply chain security.

---

## 📑 Table of Contents

- [Architectural Overview](#-architectural-overview)
- [Key Security & Privacy Features](#-key-security--privacy-features)
- [Project Structure](#-project-structure)
- [Prerequisites & Quickstart](#-prerequisites--quickstart)
- [Configuration (.env)](#-configuration-env)
- [Key Rotation Guidance](#-key-rotation-guidance)
- [Authentication & Multi-Tenant Model](#-authentication--multi-tenant-model)
- [Knowledge Base Management & Ingestion](#-knowledge-base-management--ingestion)
- [Widget Key Management & Embeddable Widget](#-widget-key-management--embeddable-widget)
- [REST API Reference](#-rest-api-reference)
- [Frontend (React + Vite)](#-frontend-react--vite)
- [Global Cloud Deployment & Docker](#-global-cloud-deployment--docker)
- [Testing & Validation](#-testing--validation)
- [Supply Chain & CI](#-supply-chain--ci)

---

## 🏛 Architectural Overview

```
                      ┌───────────────────────────────────────────────────┐
                      │                 Client Layer                      │
                      │  • React 18 SPA Dashboard (/app)                  │
                      │  • Shadow DOM JS Widget (<script src="widget.js">)│
                      │  • Third-party platforms (WP, Shopify, Slack)     │
                      └───────────────┬───────────────────┬───────────────┘
                                      │                   │
                        Bearer JWT /  │                   │ X-API-Key: wk_...
                        Cookie Auth   │                   │ (Chat-Only Widget Key)
                                      ▼                   ▼
                      ┌───────────────────────────────────────────────────┐
                      │                FastAPI Application                │
                      │  • Security Headers (CSP, HSTS, X-Content-Type)   │
                      │  • Rate Limiting (SlowAPI per-user/IP)            │
                      │  • Input Validation & Sanitization Allowlists     │
                      │  • Multi-Tenant RBAC: get_owned_kb_or_404()      │
                      │  • Audit Logging (Action, User, KB, Timestamp)    │
                      └───────────────┬───────────────────┬───────────────┘
                                      │                   │
                     Relational State │                   │ Vector Operations
                                      ▼                   ▼
                      ┌──────────────────────┐    ┌───────────────────────┐
                      │  SQLAlchemy DB Engine│    │      Qdrant Cloud     │
                      │(Postgres/MySQL/SQLite│    │  Internal Collections │
                      │  • users             │    │  kb_<uuid> (isolated) │
                      │  • knowledge_bases   │    │  384-dim Cosine Metric│
                      │  • widget_keys       │    └───────────┬───────────┘
                      └──────────────────────┘                │
                                                              │ Top-K Chunks + Scores
                                                              ▼
                                                  ┌───────────────────────┐
                                                  │    Groq LLM Engine    │
                                                  │  Strict Grounding     │
                                                  │  Source Attributions  │
                                                  └───────────────────────┘
```

---

## 🔒 Key Security & Privacy Features

1. **Elimination of Cross-Site Scripting (XSS):**
   - All legacy vanilla HTML/JS `innerHTML` uses were purged.
   - Frontend rebuilt in **React 18** with strict text node rendering.
   - Widget rendered entirely inside an isolated **Shadow DOM** (`attachShadow({ mode: "open" })`) using `textContent`.
   - Security test suite asserts that names like `<img src=x onerror=alert(1)>` render strictly as inert text.

2. **Per-User Authentication & Authorization:**
   - Password hashing with **Argon2id** (`passlib[argon2]`).
   - Short-lived signed **JWT Access Tokens** (15 mins) transmitted in the `Authorization: Bearer <token>` header.
   - `HttpOnly; Secure; SameSite=Strict` **Refresh Token Cookies** (7 days) for seamless token renewal.
   - User identity resolved strictly via dependency injection; user IDs from query params or request bodies are never trusted.

3. **Multi-Tenant Data Isolation (Privacy Requirement):**
   - Each knowledge base is tied to an internal Qdrant collection named `kb_<uuid>`. Internal collection names are never revealed to or accepted from clients.
   - Centralized authorization dependency `get_owned_kb_or_404()` validates ownership on every operation (`/chat`, `/upload`, `GET/POST/DELETE /knowledge-bases`).
   - Querying, uploading, or deleting another tenant's KB returns **404 Not Found**, completely masking the existence of foreign resources.
   - `GET /knowledge-bases` strictly filters by `owner_id`. Cross-tenant search queries are blocked at both relational and vector levels.

4. **Chat-Only Scoped Widget Keys:**
   - Public embeds use high-entropy widget keys (`wk_<32_hex_chars>`).
   - Widget keys are hashed with SHA-256 before storage (`hashed_key`).
   - Bound to exactly one knowledge base ID and optionally restricted by `allowed_origins`.
   - Widget keys only permit `POST /chat`. Any attempt to list, upload, or delete with a widget key is rejected with `403 Forbidden`.
   - Revocable and rotatable at any time.

5. **Defense-in-Depth HTTP Protections:**
   - Security headers applied on all responses: `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options`, `Referrer-Policy`, and `Permissions-Policy`.
   - Strict CORS configuration (no wildcard `*` with credentials).
   - Rate limiting via `slowapi` on auth and chat endpoints.
   - Strict Pydantic allowlist regex validators preventing directory traversal and script injection in KB names and file uploads.

---

## 📂 Project Structure

```
globalchatbot/
├── .env.example                 # Configuration template with key rotation docs
├── Dockerfile                   # Multi-stage production non-root container
├── docker-compose.yml           # Self-hosted stack (API + local Qdrant)
├── requirements.txt             # Pinned production dependencies
├── pyproject.toml               # Project metadata, packaging, & tool config
├── main.py                      # Production FastAPI server entrypoint
├── alembic.ini                  # Alembic database migration config
├── alembic/                     # Database migrations
│   └── versions/                # Migration scripts (users, kbs, widget_keys)
│
├── app/                         # Core Python Application
│   ├── main.py                  # FastAPI app factory, lifespan, & Uvicorn runner
│   ├── core/                    # Config, JWT/Argon2id security, & rate limiting
│   ├── db/                      # SQLAlchemy session/engine, ORM models, & CRUD
│   ├── schemas/                 # Pydantic request/response schemas
│   ├── api/                     # Middleware, shared dependencies, & modular routers
│   ├── services/                # Business services (quotas, Redis semantic cache)
│   ├── rag/                     # Parsers, embeddings, Qdrant store, ingestion, & RAG
│   └── cli/                     # CLI commands (ingest, setup_collection, migrate_legacy)
│
├── tests/                       # Automated backend test suite
│   ├── conftest.py              # Shared in-memory DB & FastAPI client overrides
│   ├── test_parsers.py          # Document parser tests (CSV, DOCX, TXT)
│   ├── test_embeddings.py       # SentenceTransformers embedding tests
│   ├── test_database.py         # Multi-database URL & DDL compilation tests
│   └── test_security_tenancy.py # Auth, multi-tenant isolation, & widget key tests
│
├── frontend/                    # Modern React 18 SPA
│   ├── package.json             # Pinned React dependencies
│   ├── vite.config.ts           # Vite bundler & Vitest test runner configuration
│   ├── src/
│   │   ├── api/client.ts        # Axios client with automatic 401 JWT refresh
│   │   ├── context/AuthContext.tsx # React Auth state & in-memory token management
│   │   ├── pages/               # Login, Register, KB Management, Chat, Keys
│   │   └── test/Security.test.tsx # Vitest XSS & inert text rendering tests
│   └── dist/                    # Production built bundle (served by FastAPI at /app)
│
├── static/                      # Static assets
│   ├── widget.js                # Framework-free Shadow DOM embeddable widget
│   └── chat.html                # Legacy reference page
│
└── examples/                    # Integration examples
    ├── html_integration.html    # Shadow DOM script tag integration
    ├── iframe_embed.html        # Embedded iframe playground
    ├── wordpress_snippet.php    # WordPress widget enqueue snippet
    └── shopify_snippet.liquid   # Shopify theme snippet
```

---

## ⚡ Prerequisites & Quickstart

### 1. Requirements
- Python 3.9+ (Python 3.10 or 3.11 recommended)
- Node.js 18+ (for building the React frontend)
- Groq API Key ([console.groq.com](https://console.groq.com/keys))
- Qdrant Cloud or local Qdrant container

### 2. Backend Setup
```bash
# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install locked dependencies
pip install -r requirements.txt

# Copy and configure environment variables
cp .env.example .env

# Run database migrations
alembic upgrade head
```

### 3. Frontend Setup
```bash
cd frontend
npm ci
npm run build
cd ..
```

### 4. Run the Application
```bash
python main.py
```
Visit the interactive dashboard at: `http://localhost:8000/app`

---

## ⚙️ Configuration (.env)

| Variable | Description | Default / Example |
|---|---|---|
| `GROQ_API_KEY` | Groq Cloud API key for LLM queries | Required (`gsk_...`) |
| `GROQ_MODEL` | Model name for grounded answering | `llama-3.3-70b-versatile` |
| `QDRANT_URL` | Qdrant vector database URL | `http://localhost:6333` |
| `QDRANT_API_KEY` | Qdrant vector database API key | Optional for local instance |
| `DATABASE_URL` | SQLAlchemy connection URL (MySQL, PostgreSQL, or SQLite) | `sqlite:///./globalchatbot.db`<br>`mysql+pymysql://user:pass@host:3306/dbname`<br>`postgresql://user:pass@host:5432/dbname` |
| `JWT_SECRET_KEY` | 32+ character random hex key for JWT signing | Required |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Lifetime of access tokens | `15` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Lifetime of refresh cookies | `7` |
| `COOKIE_SECURE` | Set `true` in production with HTTPS | `false` |
| `ADMIN_EMAIL` | Default bootstrap admin email | `admin@example.com` |
| `ADMIN_PASSWORD` | Default bootstrap admin password | `change-me-secure-password-123!` |
| `QUOTA_MAX_KBS` | Maximum KBs allowed per user | `10` |
| `QUOTA_MAX_UPLOAD_MB` | Maximum single-file upload size (MB) | `50` |
| `RATE_LIMIT_AUTH` | Rate limit for auth endpoints | `10/minute` |
| `RATE_LIMIT_API` | Rate limit for standard API endpoints | `60/minute` |
| `ALLOWED_ORIGINS` | Comma-separated allowed CORS origins | `http://localhost:5173,http://localhost:8000` |

---

## 🗄 Database Support (MySQL, PostgreSQL & SQLite)

GlobalChatbot natively supports **MySQL**, **PostgreSQL**, and **SQLite**. Simply set `DATABASE_URL` in your `.env` file — the application automatically normalizes dialect drivers, configures production connection pooling (`pool_pre_ping=True`, `pool_recycle=3600`), and handles migrations with Alembic:

### 1. MySQL (Recommended for production with MySQL/MariaDB)
```bash
# Using PyMySQL (pure Python driver, included):
DATABASE_URL=mysql+pymysql://user:password@localhost:3306/globalchatbot

# Or standard MySQL URL (auto-normalized to use PyMySQL):
DATABASE_URL=mysql://user:password@localhost:3306/globalchatbot
```
*Note: PyMySQL with `charset=utf8mb4` is configured automatically to support international characters and emojis.*

### 2. PostgreSQL (Recommended for production with Postgres)
```bash
# Using modern psycopg v3 or psycopg2 (auto-detected):
DATABASE_URL=postgresql://user:password@localhost:5432/globalchatbot

# Explicit driver if preferred:
DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/globalchatbot
DATABASE_URL=postgresql+psycopg2://user:password@localhost:5432/globalchatbot
```
*Note: Legacy `postgres://` URLs (common on Heroku, Render, and cloud providers) are automatically normalized to `postgresql://`.*

### 3. SQLite (Development & Local Testing)
```bash
DATABASE_URL=sqlite:///./globalchatbot.db
```

### Running Alembic Migrations
Migrations work seamlessly across all three databases:
```bash
alembic upgrade head
```

---

## 🔄 Key Rotation Guidance

### 1. Rotating the JWT Secret Key (`JWT_SECRET_KEY`)
1. Generate a new secure 256-bit random string:
   ```bash
   python3 -c "import secrets; print(secrets.token_hex(32))"
   ```
2. Update `JWT_SECRET_KEY` in `.env` (or environment secrets in Kubernetes/AWS).
3. Restart the FastAPI service.
4. **Impact:** Existing access tokens immediately become invalid. Users seamlessly receive a new access token via their valid `HttpOnly` refresh cookie, or are prompted to log in if their refresh session has expired.

### 2. Rotating Widget Keys
1. In the React Dashboard (`/app/widget-keys`) or via `POST /widget-keys`, create a new widget key for the target knowledge base.
2. Update the `data-api-key="wk_..."` attribute on your external websites, Shopify, or WordPress embeds.
3. Once traffic has shifted to the new key, revoke the old widget key via `DELETE /widget-keys/{key_id}`.
4. **Impact:** The revoked widget key is immediately marked with `revoked_at` and blocked from further queries with `403 Forbidden`.

### 3. Rotating Groq or Qdrant Keys
1. Update `GROQ_API_KEY` or `QDRANT_API_KEY` in `.env`.
2. Perform a rolling restart of the application container. No downtime occurs.

---

## 👥 Authentication & Multi-Tenant Model

GlobalChatbot implements strict multi-tenant boundaries:
- **Tenant Isolation:** Users can only view, query, upload to, or delete their own knowledge bases.
- **Existence Masking:** Attempting to query or modify another user's KB (by ID guessing or name) returns **404 Not Found**, never 403 or 401, completely preventing tenant enumeration.
- **Audit Logging:** Every critical administrative action (login, token refresh, KB creation, file upload, KB deletion, widget key creation) logs an audit event containing `user_id`, `action`, `resource_id`, `ip_address`, and `timestamp` without recording document contents or secrets.

---

## 🔌 Widget Key Management & Embeddable Widget

The single-script chat widget (`static/widget.js`) uses modern Web Components techniques:
- **Shadow DOM Isolation:** Encapsulates styles and DOM tree from host pages so styles do not conflict.
- **Zero Framework Footprint:** Pure vanilla ES6+ with zero third-party dependencies.
- **Strict `textContent` Rendering:** Prevents XSS attacks even if untrusted text is returned from LLM queries.
- **Chat-Only Authorization:** Authenticates strictly via `wk_...` widget keys.

### Embed Snippet Example:
```html
<script
  src="https://your-domain.com/widget.js"
  data-api-key="wk_your_widget_key_here"
  data-kb-id="3fa85f64-5717-4562-b3fc-2c963f66afa6"
  data-api-url="https://your-domain.com"
  data-title="AI Support Assistant"
  data-theme-color="#FF6A00"
  data-position="bottom-right"
></script>
```

---

## 📡 REST API Reference

### Auth Endpoints

#### `POST /auth/register`
Register a new user account. Rate-limited to 10 requests/minute.
```json
{
  "email": "user@example.com",
  "password": "StrongPassword123!"
}
```

#### `POST /auth/login`
Authenticate with email and password. Returns a short-lived JWT in the body and sets a secure `HttpOnly` refresh cookie.
```json
// Response (200 OK)
{
  "access_token": "eyJhbGciOiJIUzI1Ni...",
  "token_type": "bearer",
  "expires_in": 900
}
```

#### `POST /auth/refresh`
Exchange the `HttpOnly` refresh cookie for a new access token.

#### `POST /auth/logout`
Clears the refresh cookie and terminates the user session.

---

### Knowledge Base Endpoints
*All requests require `Authorization: Bearer <access_token>`.*

#### `GET /knowledge-bases`
Lists only the knowledge bases owned by the authenticated user, complete with document counts.

#### `POST /knowledge-bases`
Create a new knowledge base. Name must match `^[a-zA-Z0-9_\- ]{1,64}$`.
```json
{
  "name": "Customer Support Docs"
}
```

#### `DELETE /knowledge-bases/{kb_id}`
Deletes the knowledge base row and drops the isolated internal Qdrant collection in a single operation. Returns 404 if not owned by the caller.

---

### Ingestion & Query Endpoints

#### `POST /upload`
Upload a document (`.csv`, `.pdf`, `.docx`, `.txt`) to a specific knowledge base.
- **Header:** `Authorization: Bearer <access_token>`
- **Form Data:**
  - `file`: `<binary file>`
  - `kb_id`: `<uuid>`

#### `POST /chat`
Execute a semantic RAG query.
- **Header:** `Authorization: Bearer <access_token>` OR `X-API-Key: wk_...`
- **Request Body:**
```json
{
  "query": "What are the remote work policies?",
  "kb_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "top_k": 3
}
```
- **Response Body:**
```json
{
  "answer": "Employees may work remotely up to 2 days per week [Source: company_policies.txt, chunk 1].",
  "sources": [
    {
      "file": "company_policies.txt",
      "chunk_id": 1,
      "relevance_score": 0.89
    }
  ]
}
```

#### `GET /health`
Public health status (does not expose collection names or counts).
```json
{
  "status": "ok",
  "version": "2.0.0"
}
```

---

## 🧪 Testing & Validation

### Backend Privacy & Security Tests
Run the automated backend test suite:
```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python -m unittest discover -s tests -v
```
Coverage includes:
- Document parser accuracy (CSV, DOCX, TXT)
- Embedding generation
- Multi-tenant 404 existence masking (User A cannot see, query, or delete User B's KBs)
- Blocked collection alias injection attacks
- Cross-tenant display name collision handling
- Cross-tenant retrieval isolation (User A queries never return User B chunks)
- Widget key scope boundaries (chat-only, rejection of upload/delete/list)
- Revoked widget key immediate invalidation
- Pydantic regex allowlist validation for names and filenames

### Frontend Security & Unit Tests
Run the React Vitest suite:
```bash
cd frontend
npm test
```
Verifies:
- Malicious KB name `<img src=x onerror=alert(1)>` renders as inert text without executing scripts.
- Embed snippets use scoped widget keys and never leak user JWT access tokens.

---

## 📦 Supply Chain & CI

- **Multi-Stage Dockerfile:** Node 20 builds the React frontend, Python 3.9 wheels are built in a separate builder stage, and a minimal non-root `appuser` (UID 10001) serves the application.
- **Automated CI Workflow:** GitHub Actions workflow (`.github/workflows/ci.yml`) runs on every push:
  - `npm ci` with committed `package-lock.json`
  - React Vitest unit & security tests
  - `npm audit --omit=dev`
  - `pip-audit` to detect known vulnerabilities in Python packages
  - Full Python test suite execution
- **Dependabot:** Automated weekly security vulnerability scans (`.github/dependabot.yml`) for both `npm` and `pip` ecosystems.

---

## 📄 License
MIT License. Free for commercial and private use.
