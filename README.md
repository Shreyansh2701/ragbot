# 🌐 GlobalChatbot — Production-Ready Global RAG Chatbot

GlobalChatbot is an enterprise-grade, globally deployable **Retrieval-Augmented Generation (RAG)** chatbot service. It combines **Qdrant** for high-dimensional vector similarity search, **SentenceTransformers** for high-throughput local semantic embeddings, and **Groq** for low-latency LLM answer generation.

It features a high-performance **FastAPI REST API**, a plug-and-play **single-line embeddable JavaScript widget**, a **hosted iframe-friendly chat page**, multi-format document ingestion (CSV, PDF, DOCX, TXT), API-key authentication, CORS controls, and turnkey integrations for WordPress, Shopify, Slack, and Microsoft Teams.

---

## 📑 Table of Contents

- [Architectural Overview](#-architectural-overview)
- [Reference Review & Evolution](#-reference-review--evolution)
- [Project Structure](#-project-structure)
- [Prerequisites & Quickstart](#-prerequisites--quickstart)
- [Configuration (.env)](#-configuration-env)
- [Knowledge Base Ingestion](#-knowledge-base-ingestion)
  - [Ingestion via CLI](#1-ingestion-via-cli)
  - [Ingestion via REST API](#2-ingestion-via-rest-api)
- [Vector Storage (Qdrant)](#-vector-storage-qdrant)
- [Grounding & Answer Generation (Groq)](#-grounding--answer-generation-groq)
- [Integration Layer](#-integration-layer)
  - [1. Single-Script Embeddable Widget](#1-single-script-embeddable-widget)
  - [2. Shareable Hosted Chat & Iframe](#2-shareable-hosted-chat--iframe)
  - [3. WordPress Integration](#3-wordpress-integration)
  - [4. Shopify Integration](#4-shopify-integration)
  - [5. Slack Bot Integration](#5-slack-bot-integration)
  - [6. Microsoft Teams Integration](#6-microsoft-teams-integration)
- [REST API Reference](#-rest-api-reference)
- [Global Cloud Deployment](#-global-cloud-deployment)
  - [Docker & Docker Compose](#option-a-docker-compose-self-hosted)
  - [AWS ECS / App Runner](#option-b-aws-app-runner--ecs)
  - [GCP Cloud Run](#option-c-google-cloud-run)
  - [Railway / Render](#option-d-railway--render)
- [Testing & Validation](#-testing--validation)

---

## 🏛 Architectural Overview

```
                      ┌───────────────────────────────────────┐
                      │            Client Interfaces          │
                      │  • Single-tag JS Widget (<script>)    │
                      │  • Hosted Iframe Chat Page            │
                      │  • Third-party platforms (WP, Shopify)│
                      │  • Enterprise Bots (Slack, Teams)     │
                      └──────────────────┬────────────────────┘
                                         │  HTTPS / JSON
                                         │  (X-API-Key Header)
                                         ▼
                      ┌───────────────────────────────────────┐
                      │          FastAPI Integration          │
                      │  • CORS & Origin Validation           │
                      │  • API Key Authentication Layer       │
                      │  • REST Endpoints (/chat, /upload)    │
                      │  • Static Asset CDN (/widget.js)      │
                      └──────────┬─────────────────┬──────────┘
                                 │                 │
                 Document Stream │                 │ Query Stream
                                 ▼                 ▼
        ┌─────────────────────────────┐   ┌─────────────────────────────┐
        │     Ingestion Pipeline      │   │        RAG Pipeline         │
        │  • CSV / PDF / DOCX Parsers │   │  • SentenceTransformers     │
        │  • Context Chunking         │   │    (all-MiniLM-L6-v2)       │
        │  • Rich Source Metadata     │   │  • Semantic Query Vector    │
        └──────────────┬──────────────┘   └──────────────┬──────────────┘
                       │                                 │
                       │ Point Upserts     Top-K Search  │
                       ▼                                 ▼
        ┌───────────────────────────────────────────────────────────────┐
        │                Qdrant Cloud / Vector Database                 │
        │       Collection: company_docs (384-dim, Cosine Metric)       │
        │       Stores: dense vectors + payload + source references     │
        └──────────────────────────────┬────────────────────────────────┘
                                       │
                                       │ Top-K Chunks + Scores
                                       ▼
        ┌───────────────────────────────────────────────────────────────┐
        │                      Groq LLM Engine                          │
        │  • Strict Grounding Prompt ("Answer ONLY from context")       │
        │  • Source Attribution ([Source: filename, page/row])          │
        │  • Explicit Fallback when facts are missing                   │
        └──────────────────────────────┬────────────────────────────────┘
                                       │
                                       ▼
                             Answer + Citations
```

---

## 🔍 Reference Review & Evolution

Starting from the reference prototype in `week3/day4/` (`qdrant.py` and `knowledge_base.txt`), we evaluated what to reuse and what needed production re-architecting:

| Component | Day 4 Reference (`week3/day4`) | GlobalChatbot Production Architecture |
|---|---|---|
| **Code Structure** | Monolithic linear script (`qdrant.py`) executing at root | Modular package architecture (`app/` modules, CLI, API, config) |
| **Document Ingestion** | Hardcoded text file (`knowledge_base.txt`) split by lines | Multi-format parser engine: **CSV**, **PDF**, **DOCX**, and **TXT** with chunk indexing and coordinate metadata |
| **Ingestion Triggers** | Script re-run that wipes the collection | Reusable CLI tool (`ingest_cli.py`) + REST API endpoint (`POST /upload`) |
| **Vector Storage** | Deleted & recreated collection on every run | Configurable collection manager (`setup_collection.py`) with upsert batching, idempotency checks, and metadata filtering |
| **Qdrant API Compatibility** | Targeted legacy `search()` / `query_points()` | Dual-mode support for both modern `query_points()` and standard `search()` with payload mapping |
| **Answer Grounding** | Minimal system prompt with simple printout | Strict prompt engineering, automatic source extraction, JSON citations with relevance scores |
| **Client Access** | Terminal `print()` output | REST API (`POST /chat`), **Embeddable JS widget**, **Hosted iframe page**, and integrations for **WordPress**, **Shopify**, **Slack**, and **Teams** |
| **Security & Auth** | None (open script) | Header/query API Key authentication (`X-API-Key`), fine-grained CORS origins |
| **Deployment** | Local Python script only | Production multi-stage `Dockerfile`, `docker-compose.yml`, health checks, cloud deployment documentation |

---

## 📂 Project Structure

```
globalchatbot/
├── .env                         # Active environment variables (Groq key, Qdrant URL, etc.)
├── .env.example                 # Configuration template with full documentation
├── Dockerfile                   # Multi-stage production container build
├── docker-compose.yml           # Self-hosted stack (Chatbot API + Qdrant container)
├── requirements.txt             # Locked production dependencies
├── pyproject.toml               # Project metadata & tooling config
├── config.py                    # Centralized settings and environment loader
├── main.py                      # Uvicorn server entry point
├── setup_collection.py          # Qdrant collection initialization & migration CLI
├── ingest_cli.py                # Standalone CLI ingestion tool
├── test_suite.py                # Automated unit and integration test suite
│
├── app/                         # Core application package
│   ├── __init__.py
│   ├── api.py                   # FastAPI REST application, endpoints, & security
│   ├── embeddings.py            # Local SentenceTransformer embedding provider
│   ├── vector_store.py          # Qdrant client, collection creation, search, & upsert
│   ├── parsers.py               # Document parsers for CSV, PDF, DOCX, & TXT
│   ├── ingestion.py             # High-level batch ingestion orchestration
│   └── rag.py                   # RAG answer generation & source attribution engine
│
├── knowledge/                   # Sample knowledge base documents
│   ├── employees.csv            # Structured tabular employee dataset
│   ├── engineering_guidelines.docx # Rich text document with policies & stipends
│   └── company_policies.txt     # Raw textual policy statements
│
├── static/                      # Frontend assets served by FastAPI
│   ├── widget.js                # Self-contained, responsive embeddable chat widget
│   └── chat.html                # Standalone hosted chat interface (iframe compatible)
│
└── examples/                    # Ready-to-deploy client integration examples
    ├── html_integration.html    # Minimal HTML snippet using <script> tag
    ├── iframe_embed.html        # Responsive iframe container example
    ├── wordpress_snippet.php    # PHP code for WordPress themes or plugins
    ├── shopify_snippet.liquid   # Liquid template snippet for Shopify theme.liquid
    ├── slack_integration.py     # Production Slack Socket Mode bot
    └── teams_integration.py     # Microsoft Teams Bot Framework webhook service
```

---

## ⚡ Prerequisites & Quickstart

### 1. Requirements
- Python 3.9+ (Python 3.10 or 3.11 recommended)
- A [Groq API Key](https://console.groq.com/keys)
- A [Qdrant Cloud cluster](https://cloud.qdrant.io) (or local Docker instance)

### 2. Installation

Clone or navigate to the directory:
```bash
cd /Users/shreyansh/Developer/ai_engineer/globalchatbot
```

Create and activate a virtual environment:
```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:
```bash
pip install -r requirements.txt
```

---

## ⚙️ Configuration (.env)

Create a `.env` file from `.env.example`:
```bash
cp .env.example .env
```

Configure your secrets:
```ini
# Groq LLM API Key
GROQ_API_KEY=gsk_your_groq_api_key_here
GROQ_MODEL=openai/gpt-oss-120b

# Qdrant Cloud or Local
QDRANT_URL=https://your-cluster-id.region.aws.cloud.qdrant.io
QDRANT_API_KEY=your_qdrant_api_key_here
QDRANT_COLLECTION=company_docs

# Embedding Model (runs locally, 384-dimensional)
EMBEDDING_MODEL=all-MiniLM-L6-v2
EMBEDDING_DIMENSION=384

# Authentication Key for /chat and /upload
API_KEY=globalchatbot-default-key-change-me

# CORS Allowed Origins (* or comma-separated domains)
ALLOWED_ORIGINS=*

# Server Port
PORT=8000
```

---

## 📥 Knowledge Base Ingestion

GlobalChatbot accepts **CSV**, **PDF**, **DOCX**, and **TXT** files. Each parser extracts raw text, structures it into semantically cohesive chunks, and generates rich metadata:
- **CSV**: Rows are formatted as key-value pairs with row index ranges (`rows: 1-5`).
- **PDF**: Pages are extracted sequentially with page numbers (`page: 2`).
- **DOCX**: Document paragraphs are grouped into windowed word chunks.
- **TXT**: Text blocks are chunked with paragraph indices.

### 1. Ingestion via CLI

Ingest individual files or entire folders at once into any custom or default knowledge base:

```bash
# Initialize the Qdrant collection first (optional, done automatically on ingestion)
python setup_collection.py

# Ingest all files into default collection:
python ingest_cli.py knowledge/

# Ingest into a user-decided knowledge base:
python ingest_cli.py knowledge/ --kb customer_support
python ingest_cli.py knowledge/employees.csv --kb hr_docs
python ingest_cli.py project_specs.pdf --collection engineering_specs

# Output machine-readable JSON:
python ingest_cli.py knowledge/ --kb hr_docs --json
```

Sample CLI output:
```
============================================================
INGESTION RESULTS
============================================================
  ✅ employees.csv -> [hr_docs]: 2 chunks (success)
  ✅ engineering_guidelines.docx -> [hr_docs]: 1 chunks (success)
  ✅ company_policies.txt -> [hr_docs]: 1 chunks (success)

Total: 3 files, 4 chunks ingested
============================================================
```

### 2. Ingestion via REST API

Upload files directly into a specific knowledge base chosen by the user:

```bash
curl -X POST "http://localhost:8000/upload" \
  -H "X-API-Key: globalchatbot-default-key-change-me" \
  -F "file=@knowledge/employees.csv" \
  -F "knowledge_base=hr_docs"
```

Response:
```json
{
  "file": "employees.csv",
  "chunks": 2,
  "status": "success",
  "knowledge_base": "hr_docs"
}
```

---

## 🗄 Vector Storage (Qdrant)

The vector store layer in `app/vector_store.py` manages:
- **Cosine Distance Metric**: Optimal for `all-MiniLM-L6-v2` normalized embeddings.
- **Batch Upserts**: Points are upserted in batches of 100 with UUID point IDs.
- **Metadata Filters**: Users can restrict searches to specific files via the `source_filter` parameter.

To inspect or reset the collection:
```bash
# Check status or create
python setup_collection.py

# Delete existing points and recreate fresh collection
python setup_collection.py --recreate
```

---

## 🤖 Grounding & Answer Generation (Groq)

The RAG module (`app/rag.py`) guarantees factual reliability:
1. **Strict System Prompt**: The LLM is explicitly forbidden from using external knowledge or hallucinating answers.
2. **Standard Fallback**: If the context does not contain the answer, the LLM responds:
   > *"I don't have enough information in my knowledge base to answer this question."*
3. **Source Attribution**: Responses cite sources in-line and return a structured `sources` array with file name, page/row location, and cosine relevance scores.

---

## 🔌 Integration Layer

### 1. Single-Script Embeddable Widget

Add the chatbot to any website by pasting a single `<script>` tag before the closing `</body>` tag:

```html
<script
  src="https://YOUR_DOMAIN/widget.js"
  data-api-key="YOUR_API_KEY"
  data-api-url="https://YOUR_DOMAIN"
  data-knowledge-base="customer_support"
  data-title="Company Assistant"
  data-theme-color="#FF6A00"
  data-position="bottom-right"
></script>
```

#### Supported Data Attributes:
| Attribute | Description | Default |
|---|---|---|
| `data-api-key` | Your `X-API-Key` secret | `""` |
| `data-api-url` | Base URL of your GlobalChatbot API | Auto-detected from script tag |
| `data-knowledge-base` | Specific knowledge base collection to query | Default collection in `.env` |
| `data-title` | Title displayed in the chat header | `"Chat with us"` |
| `data-theme-color` | Hex primary color for button & header | `"#FF6A00"` |
| `data-position` | Widget placement (`bottom-right` or `bottom-left`) | `"bottom-right"` |

### 2. Shareable Hosted Chat & Iframe

For platforms like Notion, Confluence, internal intranets, or CMS builders that prohibit custom JavaScript:

```html
<iframe
  src="https://YOUR_DOMAIN/chat-page?api_key=YOUR_API_KEY"
  width="100%"
  height="600"
  style="border: none; border-radius: 12px; box-shadow: 0 4px 16px rgba(0,0,0,0.1);"
></iframe>
```

Users can also visit `https://YOUR_DOMAIN/chat-page` directly as a full-page chat interface.

### 3. WordPress Integration

See `examples/wordpress_snippet.php`.

Add to your child theme's `functions.php`:
```php
function enqueue_globalchatbot_widget() {
    wp_enqueue_script(
        'globalchatbot-widget',
        'https://YOUR_DOMAIN/widget.js',
        array(),
        '1.0',
        true
    );
    wp_add_inline_script(
        'globalchatbot-widget',
        'document.querySelector("script[src*=\"widget.js\"]").setAttribute("data-api-key", "YOUR_API_KEY");' .
        'document.querySelector("script[src*=\"widget.js\"]").setAttribute("data-api-url", "https://YOUR_DOMAIN");',
        'before'
    );
}
add_action('wp_enqueue_scripts', 'enqueue_globalchatbot_widget');
```
*Alternatively, paste the `<script>` tag into a **Custom HTML** block.*

### 4. Shopify Integration

See `examples/shopify_snippet.liquid`.

1. Go to **Shopify Admin** → **Online Store** → **Themes**.
2. Click **Actions** → **Edit code**.
3. Open `Layout/theme.liquid`.
4. Paste before `</body>`:
```liquid
<!-- GlobalChatbot Widget -->
<script
  src="https://YOUR_DOMAIN/widget.js"
  data-api-key="YOUR_API_KEY"
  data-api-url="https://YOUR_DOMAIN"
  data-title="Need help? Chat with AI"
  data-theme-color="#008060"
></script>
```

### 5. Slack Bot Integration

See `examples/slack_integration.py`.

Runs in **Slack Socket Mode** (no public inbound IP required):
```bash
pip install slack-bolt requests
export SLACK_BOT_TOKEN="xoxb-your-bot-token"
export SLACK_APP_TOKEN="xapp-your-app-token"
export CHATBOT_API_URL="http://localhost:8000"
export CHATBOT_API_KEY="globalchatbot-default-key-change-me"

python examples/slack_integration.py
```
*The bot responds to `@mentions` in public/private channels and direct messages.*

### 6. Microsoft Teams Integration

See `examples/teams_integration.py`.

Connects via Azure Bot Framework:
```bash
pip install botbuilder-core botbuilder-schema aiohttp requests
export TEAMS_APP_ID="your-app-id"
export TEAMS_APP_PASSWORD="your-app-password"
export CHATBOT_API_URL="http://localhost:8000"

python examples/teams_integration.py
```

---

## 📡 REST API Reference

### `POST /chat`
Execute a semantic query and receive a grounded response.

**Headers:**
- `X-API-Key: <API_KEY>` (or pass `?api_key=<API_KEY>`)
- `Content-Type: application/json`

**Request Body:**
```json
{
  "query": "How many days of paid leave do employees get?",
  "knowledge_base": "hr_docs",
  "top_k": 3,
  "source_filter": "company_policies.txt"
}
```

**Response Body (200 OK):**
```json
{
  "answer": "Employees receive 24 paid leaves in a year.",
  "sources": [
    {
      "file": "company_policies.txt",
      "type": "text",
      "location": {
        "chunk_index": 0
      },
      "relevance_score": 0.8421
    }
  ],
  "query": "How many days of paid leave do employees get?",
  "knowledge_base": "hr_docs"
}
```

### `POST /upload`
Upload and ingest a document directly into a target knowledge base.

**Headers:**
- `X-API-Key: <API_KEY>`

**Form Data:**
- `file`: Multipart binary (`.csv`, `.pdf`, `.docx`, `.txt`, `.md`)
- `knowledge_base`: (Optional) Target knowledge base name (defaults to default collection)

### `GET /knowledge-bases` (or `GET /collections`)
List all available knowledge bases in the vector store with their point counts.

**Headers:**
- `X-API-Key: <API_KEY>`

```json
[
  { "name": "company_docs", "points_count": 4 },
  { "name": "hr_docs", "points_count": 12 },
  { "name": "sales_faq", "points_count": 28 }
]
```

### `POST /knowledge-bases`
Create a new knowledge base collection.

### `DELETE /knowledge-bases/{name}`
Delete an existing knowledge base collection.

### `GET /health`
Returns system status and Qdrant collection statistics.

```json
{
  "status": "healthy",
  "version": "1.0.0",
  "collection": {
    "name": "company_docs",
    "points_count": 4,
    "status": "green"
  }
}
```

---

## 🌍 Global Cloud Deployment

### Option A: Docker Compose (Self-Hosted)
Runs both the API and a local Qdrant vector database container:

```bash
docker compose up -d --build
```
Access the service at `http://localhost:8000`.

### Option B: AWS App Runner / ECS
1. Push image to Amazon ECR:
   ```bash
   aws ecr get-login-password | docker login --username AWS --password-stdin <ACCOUNT>.dkr.ecr.<REGION>.amazonaws.com
   docker build -t globalchatbot .
   docker tag globalchatbot:latest <ACCOUNT>.dkr.ecr.<REGION>.amazonaws.com/globalchatbot:latest
   docker push <ACCOUNT>.dkr.ecr.<REGION>.amazonaws.com/globalchatbot:latest
   ```
2. In AWS App Runner, create a service from the container image.
3. Configure environment variables (`GROQ_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`, `API_KEY`).
4. Set port to `8000`.

### Option C: Google Cloud Run
```bash
gcloud builds submit --tag gcr.io/PROJECT_ID/globalchatbot
gcloud run deploy globalchatbot \
  --image gcr.io/PROJECT_ID/globalchatbot \
  --platform managed \
  --port 8000 \
  --allow-unauthenticated \
  --set-env-vars GROQ_API_KEY=...,QDRANT_URL=...,QDRANT_API_KEY=...
```

### Option D: Railway / Render
1. Connect your GitHub repository.
2. Select **Dockerfile** as build type.
3. Add Environment Variables in the service settings dashboard.
4. Deploy!

---

## 🧪 Testing & Validation

Run the automated test suite:
```bash
python test_suite.py
```

### Example Test Queries & Behaviors

#### Query 1: Grounded Factual Question
- **Query**: `"What is the annual gym reimbursement policy?"`
- **Retrieved Chunk**: `"Employee receives Rs 5000 per month for gym reimbursement."`
- **Expected Answer**: `"Employees receive Rs 5000 per month for gym reimbursement [Source: company_policies.txt, chunk 0]."`
- **Sources returned**: `[{"file": "company_policies.txt", "relevance_score": 0.83}]`

#### Query 2: Tabular Metadata Query
- **Query**: `"Who is the AI Research Scientist and where are they located?"`
- **Retrieved Chunk**: `"id: 7 | name: Grace Hopper | department: Engineering | role: AI Research Scientist | location: New York ..."`
- **Expected Answer**: `"Grace Hopper is the AI Research Scientist, and she is based in New York [Source: employees.csv, rows 6-10]."`

#### Query 3: Out-of-Domain Question (Absence Handling)
- **Query**: `"What is the company stock ticker symbol?"`
- **Expected Answer**: `"I don't have enough information in my knowledge base to answer this question."`
- **Behavior**: The model does NOT guess or invent financial data.

---

## 📄 License
MIT License. Free for commercial and private use.

