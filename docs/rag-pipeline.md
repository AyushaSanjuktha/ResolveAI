# ResolveAI RAG Pipeline Reference

## Architecture

```text
knowledge_base/*.{pdf,docx,txt,csv}
        │
        ▼
┌──────────────────┐   validation, size + extension, safe storage
│  Upload / API    │   RBAC: staff can upload, anyone can search
└──────────────────┘
        │
        ▼
┌──────────────────┐   PDF page text / DOCX headings / TXT / CSV rows
│   Extraction     │   -> sanitised text + provenance metadata
└──────────────────┘
        │
        ▼
┌──────────────────┐   word-window chunks with overlap
│   Chunking       │   metadata: page, row, section, chunk_index
└──────────────────┘
        │
        ▼
┌──────────────────┐   local ONNX model, batched
│   Embedding      │   BAAI/bge-small-en-v1.5 (384 dims)
└──────────────────┘
        │
        ▼
┌──────────────────┐   pgvector "vector" column (+ HNSW index)
│   Storage        │   KnowledgeDocument + DocumentChunk rows
└──────────────────┘
        │
        ▼   per query
┌──────────────────┐   keyword ranking           ┌──────────────────┐
│   BM25 (sparse)  │                    ┌──────►│   RRF fusion     │
└──────────────────┘                    │       └──────────────────┘
┌──────────────────┐                    │               │
│ Dense (vector)   │────────────────────┘               ▼
│ cosine similarity│                          ┌──────────────────┐
└──────────────────┘                          │ Cross-encoder    │
                                              │ reranking        │
                                              └──────────────────┘
                                                      │
                                                      ▼
                                          ranked chunks + citations
```

## Modules

| Module | Responsibility |
| --- | --- |
| `app/rag/extractor.py` | File parsing (PDF/DOCX/TXT/CSV), sanitisation, structure-aware chunking, metadata, content hashing, path-traversal guard |
| `app/rag/embeddings.py` | Lazily-cached local embedding model and cross-encoder; batch embedding |
| `app/rag/retriever.py` | `dense_retrieve`, `bm25_retrieve`, `rrf_fuse`, `rerank_results`, `hybrid_search` — each independently importable |
| `app/rag/service.py` | Upload/validation/dedup orchestration, document listing and deletion, search service |
| `app/rag/api.py` | `/api/v1/knowledge/**` endpoints |
| `scripts/ingest_knowledge_base.py` | Bulk seed script for the repository's `knowledge_base/` directory |

## Extraction Behaviour

| Format | Behaviour |
| --- | --- |
| **PDF** | One chunk group per page; `page_number` recorded |
| **DOCX** | Paragraphs grouped under the most recent `Heading` style; `section_title` recorded |
| **TXT** | Word-window chunks over the whole document |
| **CSV** | One chunk per data row; `row_number` (2-based, after the header) and `is_table_row` recorded |

Chunking splits on whitespace windows rather than fixed characters, so no word or
field value is ever cut in half. The overlap window repeats trailing tokens from
the previous chunk so a relevant sentence split across a boundary still appears
whole in at least one chunk.

Metadata is emitted with `exclude_none=True`, so absent page/row/section fields
are omitted from the stored JSON rather than persisted as nulls.

## Retrieval Stages

1. **BM25 (sparse)** — `rank_bm25.BM25Okapi` over whitespace-tokenised chunk text.
   `RAG_MIN_BM25_SCORE` discards weakly matching terms (`0.0` keeps everything).
2. **Dense (vector)** — query and chunk embeddings from the local model, scored by
   cosine similarity. `RAG_MIN_DENSE_SCORE` applies the configured threshold.
3. **RRF fusion** — score `1 / (rank + RAG_RRF_K)` per list, summed. Chunks found
   by both retrievers rank above chunks found by only one.
4. **Cross-encoder reranking** — `Xenova/ms-marco-MiniLM-L-6-v2` scores each
   (query, chunk) pair; results are sorted by that score and truncated to
   `top_k`. Disabled entirely with `?use_reranker=false` or `RERANKER_ENABLED=false`.

## APIs

| Method & Path | Access | Purpose |
| --- | --- | --- |
| `POST /api/v1/knowledge/upload` | Admin, Manager, Support Agent | Upload + ingest a document |
| `GET /api/v1/knowledge/documents` | Admin, Manager, Support Agent | List documents (filter by `category`, `status`) |
| `GET /api/v1/knowledge/documents/{id}` | Authenticated | Document detail incl. `chunk_count` |
| `DELETE /api/v1/knowledge/documents/{id}` | Admin, Manager | Delete document, chunks, and stored file |
| `GET /api/v1/knowledge/search` | Authenticated | Hybrid search; params `query`, `top_k`, `use_reranker`, `category` |

Search responses include `chunk_id`, `document_id`, `document_title`, `content`,
`score`, `rank`, and the full `metadata` dict (source filename, file type,
page/row, section) so every result can be traced to its origin.

## Searching Historical Tickets

`tickets_labelled.csv` contains exactly these columns:

```
ticket_id, title, description, channel, priority
```

Chunks are built one row at a time, so a search result preserves all five real
field values with `row_number` pointing at the source line. The pipeline
retrieves these fields verbatim and **never** synthesises resolutions, statuses,
assignees, or any field absent from the CSV.

## Ingestion

```bash
cd backend

# Extract and chunk only, without embedding or writing
uv run python scripts/ingest_knowledge_base.py --dry-run

# Full ingest (needs a reachable DATABASE_URL and downloads models on first run)
uv run python scripts/ingest_knowledge_base.py
```

Re-running is safe: documents whose `content_hash` already exists are skipped, so
embedding is computed only for new or changed files.

## Environment Variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `KNOWLEDGE_BASE_DIR` | `<repo>/knowledge_base` | Directory for bulk ingestion |
| `UPLOAD_DIR` | `backend/uploads` | Safe storage location for uploads |
| `MAX_UPLOAD_SIZE_MB` | `10` | Upload size ceiling |
| `RAG_ENABLED` | `true` | Rag feature toggle |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | Local embedding model |
| `EMBEDDING_DIMENSION` | `384` | Vector length (must match model) |
| `EMBEDDING_BATCH_SIZE` | `64` | Embedding batch size |
| `RERANKER_MODEL` | `Xenova/ms-marco-MiniLM-L-6-v2` | Local cross-encoder |
| `RERANKER_ENABLED` | `true` | Enable the reranking stage |
| `RAG_CHUNK_SIZE` | `512` | Approximate target chunk size (chars) |
| `RAG_CHUNK_OVERLAP` | `64` | Token overlap between chunks |
| `RAG_TOP_K_BM25` | `20` | BM25 candidate count |
| `RAG_TOP_K_DENSE` | `20` | Dense candidate count |
| `RAG_RRF_K` | `60` | RRF damping constant |
| `RAG_TOP_K_RERANK` | `5` | Final result count |
| `RAG_MIN_DENSE_SCORE` | `0.0` | Minimum cosine similarity |
| `RAG_MIN_BM25_SCORE` | `0.0` | Minimum BM25 score |

## Security Notes

- Uploads are validated by extension and size, and stored under a
  server-generated filename inside `UPLOAD_DIR`. `safe_storage_path()` resolves
  the target and rejects anything escaping the upload directory.
- Extracted content is untrusted data: it is sanitised, stored, and indexed, but
  never executed, evaluated, or interpreted as instructions.
- Upload, list, and delete endpoints enforce RBAC; search requires
  authentication.
- Deletion removes the stored file and cascades to chunk rows.

## PostgreSQL / pgvector Verification Status

The `embedding` column is `pgvector.sqlalchemy.Vector(384)` on PostgreSQL and
falls back to JSON on SQLite via `.with_variant(JSON(), "sqlite")`. Migration
`20261216_0002` enables the `vector` extension and creates an HNSW index on
PostgreSQL only. Local unit tests deliberately run on SQLite. **Live behaviour
against a running PostgreSQL instance with pgvector has not yet been verified**
— see the project README's remaining-issues section.