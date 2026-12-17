# ResolveAI Architecture & Design

## System Architecture Overview

ResolveAI is designed as a production-grade, modular AI-powered Knowledge & Support Copilot. It separates concerns cleanly between the client interface, the reverse proxy, the FastAPI backend intelligence layer, and the PostgreSQL persistence store with pgvector.

```text
┌────────────────────────────────────────────────────────┐
│                        Browser                         │
└───────────────────────────┬────────────────────────────┘
                            │ HTTP / HTTPS (Port 80)
                            ▼
┌────────────────────────────────────────────────────────┐
│                     Nginx Proxy                        │
│          (Serves SPA / Proxy-Passes /api/)             │
└───────────────────────────┬────────────────────────────┘
                            │ Proxy /api/ to backend:8000
                            ▼
┌────────────────────────────────────────────────────────┐
│                     FastAPI Backend                    │
│   (Auth/RBAC, Tickets, SLA, Hybrid RAG, LangGraph, MCP)│
└───────────────────────────┬────────────────────────────┘
                            │ Async SQLAlchemy 2.x
                            ▼
┌────────────────────────────────────────────────────────┐
│                  PostgreSQL + pgvector                 │
│         (Relational Data + 384-dim HNSW Vector Store)  │
└────────────────────────────────────────────────────────┘
```

## Component Breakdown

1. **Frontend SPA (`frontend/`)**: Built with React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, and React Hook Form. Communicates with backend REST and SSE endpoints.
2. **Nginx Reverse Proxy (`infra/nginx.conf`)**: Serves the single-page application build and reverse-proxies `/api/` traffic to the backend container with security headers.
3. **FastAPI Backend (`backend/`)**:
   - **API Layer**: Versioned endpoints (`/api/v1`) covering Auth, Users, Tickets, SLAs, Knowledge, Chat/Copilot, and Approvals.
   - **RAG Intelligence Layer**: Extractor (PDF/DOCX/TXT/CSV chunking), local FastEmbeddings, hybrid retriever (BM25 + Dense + RRF + Reranker).
   - **LangGraph Workflow**: State machine orchestrating screen input → retrieval → context assessment → generation / refusal → citation validation.
   - **MCP Server**: Read-only Model Context Protocol tool server with mandatory approval gating for mutations.
4. **PostgreSQL + pgvector**: Stores users, tickets, comments, SLA configs, knowledge documents, chunks with 384-dim vector embeddings, conversation history, and approval requests. HNSW indexing ensures sub-millisecond vector similarity search.
