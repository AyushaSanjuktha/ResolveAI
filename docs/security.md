# ResolveAI Security Architecture

ResolveAI incorporates defense-in-depth security principles across authentication, API access, RAG pipelines, and infrastructure deployment.

## 1. Authentication & Authorization
- **Argon2id Password Hashing**: Passwords are securely hashed using Argon2id with work factors via `passlib`.
- **JWT Tokens**: Cryptographically signed JSON Web Tokens (`HS256`) with strict expiration windows (30-minute access tokens, 7-day refresh tokens).
- **Role-Based Access Control (RBAC)**: Endpoints enforce four distinct roles: `admin`, `manager`, `support_agent`, and `employee`. Privilege escalation and cross-user data access are blocked by role dependencies and ownership filters.

## 2. API & Data Security
- **Pydantic Validation**: All inputs are strictly validated against Pydantic v2 schemas.
- **SQL Injection Prevention**: SQLAlchemy ORM and parameterized async queries are used exclusively.
- **CORS & Rate Limiting**: Controlled cross-origin resource sharing and rate-limiting middleware guard against abuse.
- **Secure Headers**: Nginx injects production security headers (`X-Frame-Options`, `X-Content-Type-Options`, `X-XSS-Protection`, `Referrer-Policy`, and CSP).

## 3. RAG & AI Safety
- **Prompt Injection Screening**: Regular expression filters in `app/ai/guardrails.py` detect and block instruction override attempts before retrieval.
- **PII Redaction**: Automatic scrubbing of sensitive emails, phone numbers, credit card numbers, JWTs, and API keys from logs and payloads.
- **Path Traversal & File Validation**: Strict validation of file types (PDF, DOCX, TXT, CSV), size limits, and filename sanitization (`safe_storage_path`).
- **Citation Grounding & Guardrails**: Strict evidence requirement; unsupported statements trigger safe refusals ("The knowledge base does not contain sufficient information...").
- **MCP Approval Gates**: Mutating tools require explicit human approval (`requires_approval=True`) before any state change.

## 4. Infrastructure Security
- **Environment Isolation**: Secrets are stored exclusively in environment variables or `.env` files (excluded from version control).
- **Non-Privileged Containers**: Multi-stage Dockerfiles utilize secure base images (`python:3.12-slim` and `node:20-alpine` / `nginx:alpine`).
- **Persistent Volumes**: Isolated Docker volumes (`postgres_data`, `knowledge_data`, `uploads_data`) protect state across container restarts.
