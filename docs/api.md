# ResolveAI API Documentation

ResolveAI provides a versioned REST API (`/api/v1`) along with a Server-Sent Events (SSE) streaming endpoint for AI Copilot chat and an MCP tool server.

## Core API Endpoints

### 1. Authentication (`/api/v1/auth`)
- `POST /register`: Register a new user account.
- `POST /login`: Authenticate and obtain JWT access & refresh tokens.
- `GET /me`: Retrieve the currently authenticated user profile.

### 2. Tickets (`/api/v1/tickets`)
- `GET /`: List tickets with pagination, filtering (`status`, `priority`, `category`, `assignee_id`, `breached`, `search`).
- `POST /`: Create a new support ticket (auto-calculates SLA deadlines).
- `GET /{ticket_id}`: Retrieve detailed ticket view including comments and status audit history.
- `PATCH /{ticket_id}`: Update ticket details.
- `PATCH /{ticket_id}/assign`: Assign or unassign a staff member.
- `PATCH /{ticket_id}/status`: Transition ticket status with a required reason.
- `POST /{ticket_id}/comments`: Add a public or internal comment.

### 3. SLA Management (`/api/v1/sla`)
- `GET /configs`: List SLA threshold configurations by priority.
- `PUT /configs/{priority}`: Upsert SLA response and resolution time limits (Admin/Manager only).
- `GET /breached`: List currently breached tickets.
- `GET /summary`: Summary KPIs for SLA compliance.

### 4. Knowledge Base & RAG (`/api/v1/knowledge`)
- `POST /upload`: Upload a knowledge document (PDF, DOCX, TXT, CSV), triggering parsing, chunking, and vector embedding.
- `GET /documents`: List ingested documents.
- `GET /documents/{document_id}`: Get document metadata and chunk details.
- `DELETE /documents/{document_id}`: Delete a document and its chunks (Admin/Manager only).
- `GET /search`: Perform hybrid RAG search (BM25 + Dense + RRF + Rerank) with relevance scores.

### 5. AI Copilot Chat (`/api/v1/chat`)
- `POST /`: Send a question, retrieve grounded evidence, run guardrails and LangGraph workflow, return a cited answer or safe refusal.
- `POST /stream`: Stream workflow steps and answer tokens via Server-Sent Events (SSE).
- `GET /conversations`: List user conversation threads.
- `GET /conversations/{conversation_id}`: Get conversation details and message history.

### 6. Approvals (`/api/v1/approvals`)
- `GET /`: List pending human approval requests for mutating actions.
- `POST /{approval_id}/decide`: Approve or reject a pending action (Manager/Admin only).

Interactive Swagger UI and ReDoc are available at `/docs` and `/redoc` when the backend is running.
