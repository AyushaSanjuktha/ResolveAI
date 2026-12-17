# ResolveAI

ResolveAI is an Intelligent Knowledge & Support Copilot built as a B.Tech capstone project. It integrates a modular FastAPI + PostgreSQL (pgvector) backend with a responsive React + TypeScript + Tailwind frontend, providing automated RAG intelligence, ticket management, SLA tracking, and role-based access control.

---

## Key Features & Capabilities

- **AI Copilot & Hybrid RAG**: BM25 keyword search, dense vector retrieval (384-dim BAAI/bge-small-en-v1.5 via FastEmbed), RRF fusion, and cross-encoder reranking. Answers are strictly grounded in retrieved evidence with citation tracking and safe refusal handling.
- **RAG Safety & Guardrails**: Prompt-injection screening, PII redaction, input sanitization, and strict separation of system instructions from untrusted document content.
- **Ticket Management**: Full lifecycle CRUD, priority/status filtering, staff assignment, validated status transitions, public/internal comments, and immutable audit history.
- **SLA Management**: Priority-based response and resolution targets, automatic UTC deadline calculation, real-time breach monitoring, and compliance KPIs.
- **Knowledge Base**: Multi-format document ingestion (PDF, DOCX, TXT, CSV), structure-aware chunking, deduplication by content hash, search, and deletion.
- **Authentication & RBAC**: Argon2id password hashing, JWT authentication, session management, and role-based permissions (`admin`, `manager`, `support_agent`, `employee`).
- **Human-in-the-Loop Approvals**: Approval gate queue for mutating agent actions.
- **MCP Server**: Read-only Model Context Protocol tool server for knowledge and ticket retrieval.
- **Responsive React Frontend**: Modern SaaS dashboard built with React, Vite, Tailwind CSS, TanStack Query, React Hook Form, and Zod.

---

## Technology Stack

- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, React Hook Form, Zod, Lucide icons, Sonner
- **Backend**: Python 3.12+, FastAPI, Pydantic Settings, SQLAlchemy 2.x (async), PostgreSQL + `asyncpg`, `pgvector`, Alembic, PyJWT, Argon2, `uv`
- **RAG & AI**: FastEmbed, rank-bm25, LangGraph workflow orchestration, Google Gen AI SDK (Gemini) / offline extractive fallback provider
- **Infrastructure**: Docker & Docker Compose, Nginx reverse proxy with security headers, GitHub Actions CI/CD
- **Testing**: Pytest, `pytest-asyncio`, `pytest-cov`, Vitest, Playwright E2E

---

## System Architecture & Folder Structure

```text
├── .github/workflows/ci.yml         # GitHub Actions CI/CD pipeline
├── backend/                         # FastAPI backend service
│   ├── alembic/                     # Database migrations & versions
│   ├── app/                         # Application source code
│   │   ├── api/v1/                  # Versioned REST endpoints (auth, tickets, sla, knowledge, chat, approvals)
│   │   ├── core/                    # Config, logging, security, exceptions
│   │   ├── db/                      # Async SQLAlchemy session and base
│   │   ├── models/                  # Database models (User, Ticket, KnowledgeDocument, Conversation, etc.)
│   │   ├── rag/                     # Extractor, embeddings, retriever, service
│   │   └── mcp/                     # Model Context Protocol server and tools
│   ├── scripts/                     # Evaluation & ingestion runner scripts
│   ├── tests/                       # Isolated pytest test suite
│   ├── Dockerfile                   # Multi-stage backend container build
│   └── pyproject.toml
├── frontend/                        # React SPA frontend service
│   ├── src/
│   │   ├── api/                     # Centralized Axios API clients
│   │   ├── components/              # UI primitives, layout, chat bubbles, ticket forms
│   │   ├── context/                 # AuthContext provider
│   │   ├── hooks/                   # React Query data hooks
│   │   └── pages/                   # Dashboard, Copilot, Knowledge, Tickets, SLA, Approvals, Login, Register
│   ├── e2e/                         # Playwright E2E tests
│   ├── Dockerfile                   # Multi-stage frontend container build
│   └── vite.config.ts
├── infra/                           # Infrastructure configs
│   ├── docker-compose.yml           # Complete container stack (postgres, backend, frontend)
│   └── nginx.conf                   # Nginx reverse proxy configuration with security headers
├── docs/                            # Technical architecture, API, security, and evaluation reports
└── knowledge_base/                  # Default seed documents (HR, IT, policies)
```

---

## Developer Setup Guide (Windows-Friendly)

### Prerequisites
- Python 3.12+ with `uv` installed (`pip install uv`)
- Node.js 20+ and npm
- Docker Engine & Docker Compose

### 1. Configure Environment Variables
Copy `.env.example` to `.env` at the root and update credentials:
```powershell
Copy-Item .env.example .env
```

### 2. Start PostgreSQL with pgvector
Start PostgreSQL using Docker:
```powershell
docker compose -f infra/docker-compose.yml up -d postgres
```

### 3. Run Database Migrations
From the `backend/` directory:
```powershell
cd backend
uv sync --python 3.12
uv run alembic upgrade head
```

### 4. Ingest Knowledge Base
```powershell
uv run python scripts/ingest_knowledge_base.py
```

### 5. Start Backend Locally
```powershell
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
- Swagger Docs: `http://localhost:8000/docs`

### 6. Start Frontend Locally
Open a new terminal window:
```powershell
cd frontend
npm install
npm run dev
```
- Frontend App: `http://localhost:5173`

### 7. Run Tests
- **Backend Tests**:
  ```powershell
  cd backend
  uv run pytest --cov=app
  ```
- **Frontend Tests**:
  ```powershell
  cd frontend
  npm test -- --run
  ```

---

## Docker Deployment

To run the complete production stack (PostgreSQL + FastAPI backend + Nginx-served React frontend):
```powershell
docker compose -f infra/docker-compose.yml up --build -d
```
- Access application: `http://localhost/`
- API health check: `http://localhost:8000/api/v1/health`
- Stop services safely:
  ```powershell
  docker compose -f infra/docker-compose.yml down
  ```

---

## GitHub Actions CI/CD Workflow

The CI pipeline ([.github/workflows/ci.yml](.github/workflows/ci.yml)) automatically runs on pushes and pull requests to main/dev branches:
1. **Backend Job**: Sets up Python 3.12 & `uv`, starts PostgreSQL + pgvector service, runs Ruff linting, and executes the complete `pytest` suite.
2. **Frontend Job**: Sets up Node.js 20, runs `npm ci`, ESLint, TypeScript typecheck (`tsc`), Vitest unit tests, and the production build.
3. **Docker Job**: Builds multi-stage container images for both backend and frontend.

---

## Documentation & References
- Architecture: [docs/architecture.md](docs/architecture.md)
- RAG Pipeline: [docs/rag-pipeline.md](docs/rag-pipeline.md)
- AI Intelligence Layer: [docs/ai-intelligence.md](docs/ai-intelligence.md)
- Security: [docs/security.md](docs/security.md)
- Deployment: [docs/deployment.md](docs/deployment.md)
- API Reference: [docs/api.md](docs/api.md)
