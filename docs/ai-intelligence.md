# ResolveAI AI Intelligence Layer

## Architecture

```text
POST /api/v1/chat
        │
        ▼
┌─────────────────────────────────────────────────────────────────┐
│ LangGraph workflow (app/ai/langgraph_workflow.py)              │
│                                                                 │
│  screen_input ──► retrieve ──► assess_context ──┬──► generate     │
│      │ blocked            │ failed       │      │        │        │
│      ▼                    ▼             ▼      ▼        ▼        │
│   respond ◄──────────── respond ◄─── refuse ◄───┘  validate ─────┘
│                                                        │         │
│                                                        ▼         │
│                                                    respond       │
└─────────────────────────────────────────────────────────────────┘
        │
        ├── provider (app/ai/providers/): google_genai | extractive
        ├── guardrails (app/ai/guardrails.py): injection, PII, validation
        ├── grounding (app/ai/grounding.py): citations, faithfulness, sufficiency
        └── persistence: Conversation, Message, MessageCitation
```

### Grounded answering

`app/ai/service.py` runs the workflow and persists the exchange. Answers are
built **only** from retrieved evidence:

1. **Retrieve** — the existing hybrid pipeline (`app/rag/retriever.py`) is
   reused unchanged: BM25 + dense + RRF + cross-encoder rerank. No second
   retrieval implementation exists.
2. **Assess** — `assess_sufficiency()` decides whether the evidence can support
   an answer. Evidence is rejected when it is empty, below the score floor, too
   short, has no retrieval signal, or shares fewer than two content words with
   the question.
3. **Generate** — the configured provider receives numbered, delimited
   `<source>` blocks and must cite them as `[n]`.
4. **Validate** — citation markers are checked against the numbered sources;
   each answer sentence is scored for support; hallucinated citations and
   unsupported sentences downgrade the outcome to `guarded` and are logged.
5. **Refuse** — when evidence is insufficient the standard refusal is returned
   with no citations, and the LLM is never called.

Conversation history is passed as data. The system prompt states explicitly
that retrieved evidence takes precedence over history, so prior messages cannot
override current evidence.

### Answer outcomes

| Outcome | Meaning |
| --- | --- |
| `answered` | Grounded answer, all citations valid, sentences supported |
| `refused` | Insufficient evidence; standard refusal returned |
| `guarded` | Guardrail fired, an invalid citation, or an unsupported sentence |
| `error` | Retrieval or generation failed; no answer produced |

## Provider configuration

| Value | Requires network | Requires credentials | Cost |
| --- | --- | --- | --- |
| `google_genai` | Yes | `GOOGLE_API_KEY` | Free tier via Google AI Studio |
| `extractive` | No | None | Free, fully offline |

```bash
# .env
LLM_PROVIDER=google_genai      # or extractive
GOOGLE_API_KEY=your-key-here   # only for google_genai
LLM_MODEL=gemini-2.5-flash
LLM_TEMPERATURE=0.2
LLM_MAX_OUTPUT_TOKENS=1024
AI_MIN_EVIDENCE_SCORE=0.5      # cross-encoder floor for usable evidence
```

`LLM_PROVIDER=extractive` is the offline fallback: it selects the question's
most relevant sentences verbatim from the evidence, so it cannot invent
content, and it needs no API key. It is used by the test suite and by any
deployment without paid or credentialed LLM access.

Requiring the Google provider without a key fails loudly with a message
pointing at `LLM_PROVIDER=extractive`, rather than silently degrading.

## Chat APIs

| Method & Path | Access | Purpose |
| --- | --- | --- |
| `POST /api/v1/chat` | Authenticated | Grounded answer with citations |
| `POST /api/v1/chat/stream` | Authenticated | SSE: workflow steps then the final answer |
| `POST /api/v1/chat/conversations` | Authenticated | Create a conversation |
| `GET /api/v1/chat/conversations` | Authenticated | List own conversations (paged) |
| `GET /api/v1/chat/conversations/{id}` | Owner / Admin | Full history with citations |
| `GET /api/v1/chat/conversations/{id}/history` | Owner / Admin | Message history as JSON |

Request body: `question`, optional `conversation_id`, `category`, `top_k`
(1–10), `use_reranker`.

Every assistant message stores its `outcome`, `refusal_reason`, `provider`,
`model`, `retrieval_count`, `faithfulness_score`, and `workflow_trace`.
Citations are persisted as `MessageCitation` rows with `source_index`,
`document_id`, `chunk_id`, `document_title`, `location`, `relevance_score`,
and `is_cited`.

Ownership is enforced: another user's conversation returns 403, and an unknown
one returns 404 (existence is not leaked).

### Streaming

`POST /chat/stream` emits `start`, one `step` event per workflow node, then a
single `answer` event containing the validated payload. The answer is never
streamed token-by-token, so a client cannot render citations before validation.

## Safety and guardrails

- **Prompt injection** — `screen_for_injection()` flags instruction-override,
role-reassignment, instruction-extraction, data-exfiltration, jailbreak and
encoded-payload patterns. A flagged user question is refused before retrieval.
- **Untrusted retrieved content** — retrieved text is wrapped in numbered
  `<source>` blocks and sanitised per chunk, so a document cannot close the
  untrusted region and inject instructions. Instructions inside documents are
  never executed; a test asserts an injected document is not echoed as an answer.
- **Zone separation** — the system prompt travels in its own parameter
  (`system_instruction`) or leading position; the question and retrieved
  content arrive in separately tagged regions.
- **PII-aware logging** — `neutralise_for_logging()` redacts emails, phone
  numbers, card numbers, JWTs and API keys, and truncates, before anything is
  logged.
- **Input validation** — question length, empty content and control characters
  are rejected; tool arguments are validated per schema.
- **No fabricated citations** — `[n]` markers are resolved against real
  sources; out-of-range markers set the outcome to `guarded`.
- **Safe refusal** — when evidence is inadequate the standard refusal is
  returned instead of a guess.

## RAG evaluation

```bash
cd backend
uv run python scripts/run_rag_evaluation.py
uv run python scripts/run_rag_evaluation.py --provider extractive
```

The framework (`app/ai/evaluation.py`) runs the full grounded-answer workflow
over the indexed knowledge base and reports:

| Metric | Definition |
| --- | --- |
| Recall@K | share of expected source documents in the top K results |
| MRR | reciprocal rank of the first expected document |
| Faithfulness | share of answer sentences supported by cited evidence |
| Citation precision | valid citations ÷ citations emitted |
| No-answer precision / recall | correct handling of unanswerable questions |
| Answer accuracy | answerable questions whose answer contains expected terms |

Reports are written to `docs/` as both a machine-readable JSON file and a
Markdown file with a per-question table and an outcome-distribution chart.

## LangGraph workflow

Typed state carries the question, history, evidence, context, sufficiency,
answer, citations, faithfulness, outcome and an append-only `trace`.

| Node | Responsibility |
| --- | --- |
| `screen_input` | Validate and screen the question; short-circuit on injection |
| `retrieve` | Call the hybrid retrieval service (async node) |
| `assess_context` | Decide sufficiency; route to `generate` or `refuse` |
| `generate` | Call the configured provider |
| `validate_citations` | Check citations, score faithfulness, set outcome |
| `refuse` | Return the standard refusal |
| `error` | Return a failure message with the cause logged |
| `respond` | Terminal node producing the final payload |

Failures are contained: a retrieval exception routes to `error` and never
reaches generation, and every node appends a trace entry for observability.

## MCP server

Read-only tools over the same services the REST API uses.

| Tool | Required roles | Purpose |
| --- | --- | --- |
| `search_knowledge_base` | any authenticated | Hybrid search with source metadata |
| `get_document_details` | any authenticated | Document metadata and chunk count |
| `search_historical_tickets` | any authenticated | Keyword search over tickets |
| `get_ticket_details` | any authenticated | One ticket with comments and history |
| `list_tools` | any authenticated | Discovery helper |

Run with:

```bash
cd backend
uv run python -m app.mcp.server
```

### Authentication and permissions

MCP itself has no authentication, so every tool call must identify the caller
with `actor_id` (a ResolveAI user UUID). The server resolves it to an active
user and enforces the same RBAC as the HTTP endpoints: employees searching
historical tickets only ever see their own tickets, and a missing or inactive
`actor_id` is refused.

**Expose the MCP server only over a transport you already trust** — it should
sit behind an authenticated gateway rather than a public port.

### Read-only guarantee

`app/ai/approvals.py` declares tools with a `mutating` flag.
`register_tool()` rejects, at import time, any mutating tool that does not set
`requires_approval=True`. A mutating tool must then present a human-approved
`ApprovalRequest` id, or execution raises `ApprovalRequiredException`.

`ApprovalRequest` (added in migration `20261216_0003`) records the action,
resource, payload, requester, reviewer, status and decision, so a future
ticket-changing action follows a real request → human review → approved
execution path.

## Environment variables added

| Variable | Default | Purpose |
| --- | --- | --- |
| `LLM_TEMPERATURE` | `0.2` | Sampling temperature |
| `LLM_MAX_OUTPUT_TOKENS` | `1024` | Response length cap |
| `GOOGLE_API_KEY` | unset | Google Gen AI key (only if used) |
| `AI_ENABLED` | `true` | Feature toggle |
| `AI_RETRIEVAL_K` | `5` | Chunks used as evidence |
| `AI_MIN_EVIDENCE_SCORE` | `0.5` | Cross-encoder floor for usable evidence |
| `AI_MAX_CONTEXT_CHARS` | `12000` | Context budget |
| `AI_MAX_QUERY_CHARS` | `2000` | Question length cap |
| `AI_MAX_HISTORY_MESSAGES` | `6` | Turns of history sent |
| `AI_ENABLE_GUARDRAILS` | `true` | Guardrail toggle |
| `AI_LOG_REDACT_PII` | `true` | PII redaction in logs |
| `AI_STREAM_ENABLED` | `true` | SSE streaming |
| `MCP_ENABLED` | `true` | MCP server toggle |
| `MCP_SERVER_NAME` | `resolveai-knowledge` | Server name |

## Verification status

- Unit and integration tests cover grounding, guardrails, prompts, the
  workflow, providers (including the Google provider with a stubbed SDK),
  chat APIs, MCP tools and the MCP server.
- The whole suite passes with the offline `extractive` provider and fake
  embedding/reranker models: **no ONNX download and no paid API in tests**.
- **Live Google Gemini calls have not been verified** — no API key was
  available in the development environment. The provider's request shape and
  response mapping were verified against a stubbed SDK client.
- The MCP server is exercised directly through its registered tool handlers;
  it has not been driven over a live stdio transport by an external MCP client.