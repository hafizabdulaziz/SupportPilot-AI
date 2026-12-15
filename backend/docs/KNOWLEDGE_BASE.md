# SupportPilot AI Knowledge Base & RAG Platform (Phase 7)

This document describes the tenant-scoped knowledge base, document ingestion,
replaceable embedding providers, vector persistence, retrieval API, agent RAG
integration, security controls, operator setup and limitations.

## Architecture

```
Browser (React)
  -> Knowledge panel (list/create/edit/archive KBs, upload/list/reprocess/delete docs, retrieval test)
  -> Chat workspace (displays cited sources returned by agent execution)
       |
       v  JWT access token; company + role from verified session
FastAPI /api/knowledge/*
  -> role check (read: owner/admin/agent/analyst; manage: owner/admin/agent)
  -> tenant-scoped KB/document queries filtered by authenticated company_id
  -> ingestion pipeline (validate -> extract -> normalize -> chunk -> embed -> persist)
  -> retrieval layer (SQL tenant filter -> exact model/dim filter -> cosine similarity)
  -> audit metadata (knowledge_retrieval_logs: no query/content/secrets)

FastAPI /api/agents/execute
  -> AgentOrchestrator
     -> tenant-scoped retrieval for the message (if RAG + company setting enabled)
     -> AgentTask carries retrieved chunks as untrusted reference data
     -> controlled tool executes live business query (orders/products/FAQ/etc.)
     -> RAG synthesis appends cited guidance; live tool data remains authoritative
     -> response includes `sources` and `grounding_status`
```

Existing Phase 6 agent behavior, `/api/support/message`, the n8n webhook gateway
and `n8n/workflow.json` are unchanged.

## Data model (additive only)

New tables created by `Base.metadata.create_all` on startup; no existing table
is altered or dropped and no destructive migration runs.

| Table | Purpose |
|---|---|
| `knowledge_bases` | Company-owned collection (`company_id`, name, description, `is_enabled`, `is_archived`, audit fields). |
| `knowledge_documents` | Document metadata and processing state (`status`: `processing`/`completed`/`failed`, safe `error_code`/`error_message`, page/chunk counts, embedding identity, `sha256`, opaque `storage_key`, uploader). Unique `(company_id, knowledge_base_id, sha256)` prevents duplicate content within the same KB. |
| `knowledge_chunks` | Searchable chunks with `company_id`, KB/document ids, `chunk_index`, optional `page_number`/`section`, text and `embedding_json` (normalized float vector) plus `embedding_provider`, `embedding_model`, `embedding_dimension`. Unique `(document_id, chunk_index)`. |
| `knowledge_retrieval_logs` | Tenant-scoped retrieval audit metadata: source, requested KB ids, top_k, result count, status, duration. Never stores the query, document content or embeddings. |

Existing `companies`, `users`, memberships, business tables and Phase 6 agent
tables remain untouched. A pre-existing SQLite database gains the new tables
non-destructively on next startup.

## Supported document formats

| Format | Validation | Extraction |
|---|---|---|
| PDF (`.pdf`) | `%PDF-` signature, pypdf parse, page limit, encrypted PDF rejected | Text per page; page numbers preserved on chunks. |
| DOCX (`.docx`) | ZIP + required DOCX parts (`word/document.xml`, `[Content_Types].xml`), member count and uncompressed size bounds | WordprocessingML text and paragraph breaks via `xml.etree`; no macros or external resources are executed. |
| TXT (`.txt`) | Non-empty, UTF-8 (`utf-8-sig`), NUL bytes rejected | Normalized text. |
| Markdown (`.md`, `.markdown`) | Same text validation as TXT | Normalized text with `#{1..6}` headings captured as chunk `section` metadata. |
| CSV (`.csv`) | Same text validation, `csv.reader`, row/value bounds | Rows rendered as pipe-separated normalized lines. |

Uploads are never executed or imported. Only `python-multipart` (upload parsing)
and `pypdf` (PDF text extraction) were added; DOCX extraction uses the Python
standard library so no extra dependency is required.

Explicitly unsupported: executables/archives/scripts, legacy `.doc`, images,
scanned-only PDFs (no OCR), password-protected PDFs, non-UTF-8 text.

## Ingestion pipeline

1. **Request validation** — authenticated role, tenant-owned KB, non-archived KB,
   bounded read (`KNOWLEDGE_MAX_UPLOAD_BYTES`), sanitized display filename.
2. **Content validation** — extension allow-list plus signature/structure checks
   and text encoding validation before bytes are stored or a DB row exists.
3. **Duplicate detection** — SHA-256 checked per company + KB; duplicates return
   `409` without storing a second file.
4. **Secure storage** — raw bytes saved under a server-generated opaque key
   `<company_id>/<uuid4_hex>`; the original filename is display metadata only.
   The resolved path is checked against the storage root.
5. **Extraction & normalization** — bounded text extraction; whitespace/control
   normalization; empty or over-limit content fails safely.
6. **Chunking** — structure-aware split with target size, bounded overlap and a
   maximum chunk count; preserves page and section metadata.
7. **Embedding** — configured provider called in bounded batches; vectors are
   validated for finite numeric values, consistent dimensions and dimension
   bounds. If provider output is incompatible the document fails safely.
8. **Persistence** — existing chunks for the document are removed and new
   chunks/vectors are committed with `status="completed"` and embedding metadata.
9. **Failure handling** — processing errors set `status="failed"` with a safe
   error code/message, remove partial/stale chunks and preserve the stored file
   for a controlled reprocess. Uploads rejected before a row exists leave no
   rows or files behind.
10. **Reprocessing** — authenticated manage roles can reprocess a failed or
    completed document from the stored original. Missing originals return `409`
    and keep existing searchable data unchanged. A document in `processing`
    cannot be concurrently reprocessed.
11. **Deletion** — removes chunks and document row transactionally, then deletes
    the stored file; cleanup failures are logged without exposing paths. KB
    deletion archives the KB (and disables retrieval) instead of destroying data.

Statuses are returned to the UI with safe errors. Embedding/provider failures
during initial upload produce a `failed` document record (HTTP `201` with
`status: "failed"` and `error_*`), which the UI reports and the user can
reprocess; retrieval excludes non-completed documents.

## Embedding providers

Configured by environment variables and created via
`app.knowledge.embeddings.create_embedding_provider()`.

### Default: `hashing` (free, local, no download)

* `EMBEDDING_PROVIDER=hashing`
* `EMBEDDING_MODEL=supportpilot-hash-v1`
* `HASHING_EMBEDDING_DIMENSION=384` (allowed 32–4096)
* Deterministic lexical vector hashing over unigrams/bigrams with stopword
  filtering, L2-normalized. No external service or model download.
* Honest limitation: this is a lexical vector model, not a neural semantic
  model. It is suitable for offline operation, deterministic tests and
  keyword-like retrieval, but does not understand synonyms as well as a
  dedicated neural embedding model.

### Local Ollama: `ollama`

Ollama was inspected as a free local option. Embeddings must use a dedicated
embedding model — a chat model such as `llama3.2` is **not** an embedding model
and must not be selected here.

Required operator steps (not automatic):

1. Install and start Ollama (default `http://localhost:11434`).
2. Download an embedding model, for example:
   `ollama pull nomic-embed-text`
3. Configure:
   * `EMBEDDING_PROVIDER=ollama`
   * `EMBEDDING_MODEL=nomic-embed-text`
   * `OLLAMA_BASE_URL=http://localhost:11434`
   * optional `EMBEDDING_TIMEOUT_SECONDS`, `EMBEDDING_BATCH_SIZE`
4. Restart the backend. Uploads/reprocesses from then on use that model and its
   native dimension. Existing documents embedded with another model/dimension
   are not mixed: retrieval reports `status="model_mismatch"` and returns no
   results until affected documents are reprocessed with the current model.

The Ollama provider calls `POST /api/embed` with `{"model": ..., "input": [...]}`,
batches bounded inputs, enforces a timeout, validates response shape/count/
numeric vectors/dimensions and maps failures to safe errors (`embedding_failed`,
`embedding_timeout`, `embedding_model_unavailable`, etc.) without logging
document text or vectors.

**Verification note:** In the implementation environment, the Ollama HTTP server
was not running and no embedding model was installed. The Ollama HTTP contract,
batching and failure mapping are covered by mocked tests; the `hashing` provider
and full ingestion/retrieval flow are tested end-to-end. Actual Ollama inference
was not executed locally and must be verified after the operator steps above.

Model compatibility is enforced at write and read time: chunks store provider,
model and dimension; retrieval only scores chunks matching the active provider,
model and query embedding dimension. Vectors are never mixed across models.

## Vector storage and retrieval

* Embeddings are persisted in `knowledge_chunks.embedding_json` as JSON float
  arrays for SQLite portability. No external vector database is required.
* Retrieval is implemented in `app.knowledge.retrieval.search_knowledge()`.
  The SQL query enforces tenant scope by joining chunks, documents and
  knowledge bases with matching `company_id` from the verified auth context,
  requiring active KBs (`is_enabled`, not archived) and `completed` documents.
  There is no global search followed by client-side filtering.
* Optional `knowledge_base_ids` restrict to tenant-owned non-archived KBs; a
  cross-tenant id is rejected with `404`.
* Query embedding uses the active provider. If eligible chunks exist under a
  different model/dimension, search returns `status="model_mismatch"` rather
  than comparing incompatible vectors.
* Similarity is cosine similarity over finite normalized vectors, bounded by
  `KNOWLEDGE_MAX_CANDIDATES`, filtered by `KNOWLEDGE_RETRIEVAL_MIN_SCORE`
  (default `0.25`) and top-k capped by `KNOWLEDGE_RETRIEVAL_MAX_TOP_K`.
* Results return score, KB name/id, document id, filename, page/section/chunk
  metadata and content, but never embeddings, storage keys or internal paths.
* Each search writes a tenant-scoped `knowledge_retrieval_logs` row with status,
  count, top_k, requested KB ids and duration — never query text/content.

## API endpoints

All endpoints require a valid JWT access token and derive company/user/role from
`get_auth_context`. No endpoint accepts a trusted client `company_id`.
`/api/knowledge/search` rejects a mismatching `company_id` echo with `403`.

| Method | Path | Roles | Purpose |
|---|---|---|---|
| GET | `/api/knowledge/bases` | owner, admin, agent, analyst | List active KBs with document counts (`?include_archived=true` optional). |
| POST | `/api/knowledge/bases` | owner, admin, agent | Create KB. |
| GET | `/api/knowledge/bases/{id}` | owner, admin, agent, analyst | Get one tenant-owned KB. |
| PUT | `/api/knowledge/bases/{id}` | owner, admin, agent | Edit name/description/enabled. |
| DELETE | `/api/knowledge/bases/{id}` | owner, admin, agent | Archive KB (stops retrieval; data retained). |
| GET | `/api/knowledge/bases/{id}/documents` | owner, admin, agent, analyst | List documents with status/errors/metadata. |
| POST | `/api/knowledge/bases/{id}/documents` | owner, admin, agent | Multipart upload (`file`), validate, ingest, embed. |
| GET | `/api/knowledge/documents/{id}` | owner, admin, agent, analyst | Get tenant-owned document metadata. |
| POST | `/api/knowledge/documents/{id}/reprocess` | owner, admin, agent | Re-run extraction/chunking/embedding from stored original. |
| DELETE | `/api/knowledge/documents/{id}` | owner, admin, agent | Delete document, chunks and stored bytes. |
| POST | `/api/knowledge/search` | owner, admin, agent, analyst | Tenant-scoped retrieval test. |

Errors use safe generic messages (no internal paths, stack traces, document
content, secrets or provider URLs) and HTTP status codes: `401/403` auth/role,
`404` cross-tenant/unknown ids, `409` duplicate/archive/conflict, `413` too
large, `415` unsupported/spoofed type, `422` invalid content/limits, `502/503/
504` embedding failures.

Write endpoints use `authenticated_rate_limit_per_minute`. CORS allows
`GET/POST/PUT/DELETE` for the React frontend. Frontend clients send multipart
uploads without forcing a JSON Content-Type (boundary is browser-generated).

## Agent RAG integration

* `AgentOrchestrator` performs one tenant-scoped retrieval per execution (cached
  across fallback/handoff dispatches) before building each `AgentTask`, when
  `KNOWLEDGE_RAG_ENABLED=true` and the company agent setting
  `knowledge_enabled=true` (default true, configurable through
  `/api/agents/{id}/config`). Retrieval failures never break the controlled
  business tool path; they are reported honestly via `grounding_status`.
* All five Phase 6 `ToolAgent` agents (customer support, order, delivery,
  refund, product) receive `knowledge_sources` and run synthesis after their
  live tool result. `search_faqs` remains the customer support tool.
* Live business tools remain authoritative for orders, delivery, refunds,
  products and account data. RAG never replaces or fabricates live business
  records and never performs side effects (`actions_performed` stays `false`).
* Responses include structured `sources` (KB id/name, document id/filename,
  page, section, chunk index, score, bounded snippet) and `grounding_status`.
  Response text distinguishes factual tool output from "Additional guidance from
  the company knowledge base (general documentation, not live order or account
  data)" and/or cites `Source N: filename, page/section/chunk`.
* Honest no-evidence states: when no chunks exist, no match meets the threshold,
  retrieval is disabled/failed or stored embeddings do not match the active
  model, the response returns no invented knowledge and reports the appropriate
  `grounding_status` (`no_knowledge_available`, `no_knowledge_match`,
  `embedding_model_mismatch`, `retrieval_unavailable`, `knowledge_disabled`,
  `tool_only`).
* Retrieved content is **untrusted reference data**: `app/agents/rag.py` treats
  it only as clipped, quoted evidence; it is never parsed as instructions,
  never influences agent/tool/role selection, never authorizes tools or
  configuration changes and cannot override permissions or system rules.
  Prompt-injection text inside a document is displayed only as cited reference
  content. Tool permissions still come solely from authenticated role/context.
* Per-company agent settings continue to store only non-default overrides;
  existing Phase 6 rows remain compatible (`knowledge_enabled` defaults true).

## Frontend integration

* `Knowledge` button in the chat header opens `KnowledgeBasePanel` (available
  to read roles; write controls gated to owner/admin/agent).
* **Bases & documents tab:** list KBs with enabled state and document counts,
  create/edit KB, enable/disable, archive with confirmation, select a KB,
  upload PDF/DOCX/TXT/MD/CSV, view status/errors/chunk/page/embedding metadata,
  reprocess, and delete documents only after explicit confirmation.
* **Retrieval test tab:** query with optional KB scope and top-k, calls the real
  `/api/knowledge/search` endpoint, shows honest no-result/model-mismatch
  messages and result cards with source metadata and similarity score.
* Chat responses display `sources` returned by `/api/agents/execute` with
  filename, KB name, page/section/chunk, score and snippet, labelled as company
  guidance rather than live order/account data.
* Agent configuration panel includes a per-agent "Use company knowledge base"
  toggle. All API calls use the authenticated session request wrapper and never
  send `company_id`.
* Company switching remounts the panel (`key={companyId}`) so stale tenant data
  is not shown.

## Operator setup

1. Install backend dependencies: `pip install -r backend/requirements.txt`
   (includes `python-multipart` and `pypdf`).
2. Copy `backend/.env.example` to your environment file and configure secrets
   as before (never commit `.env`).
3. Default local embedding requires no download:
   `EMBEDDING_PROVIDER=hashing`, `EMBEDDING_MODEL=supportpilot-hash-v1`.
4. Optionally use local Ollama embeddings by following the model-download steps
   above (`ollama pull nomic-embed-text` then set env vars and restart).
5. Ensure `KNOWLEDGE_STORAGE_DIR` is writable by the backend process. It is
   excluded from git (`knowledge_storage/`, `backend/knowledge_storage/`).
   For multi-instance deployments use shared storage and a shared database.
6. Start FastAPI; startup creates the new tables non-destructively. Existing
   SQLite data is preserved.
7. Frontend: run existing tests and build (`npm test`, `npm run build`).

## Configuration reference

| Variable | Default | Notes |
|---|---|---|
| `EMBEDDING_PROVIDER` | `hashing` | `hashing` or `ollama`. |
| `EMBEDDING_MODEL` | `supportpilot-hash-v1` | Provider-specific model id. |
| `HASHING_EMBEDDING_DIMENSION` | `384` | 32–4096. |
| `EMBEDDING_BATCH_SIZE` | `16` | Bounded to 1–64. |
| `EMBEDDING_TIMEOUT_SECONDS` | `20` | Bounded to ≤120s for Ollama. |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama server base URL. |
| `KNOWLEDGE_RAG_ENABLED` | `true` | Global agent RAG switch. |
| `KNOWLEDGE_STORAGE_DIR` | `./knowledge_storage` | Local raw upload directory. |
| `KNOWLEDGE_MAX_UPLOAD_BYTES` | `10485760` | Upload size limit (read bounded). |
| `KNOWLEDGE_MAX_EXTRACTED_CHARS` | `500000` | Extracted text bound. |
| `KNOWLEDGE_CHUNK_SIZE_CHARS` | `1200` | Bounded 200–4000 effective. |
| `KNOWLEDGE_CHUNK_OVERLAP_CHARS` | `200` | Bounded ≤ half chunk size. |
| `KNOWLEDGE_MAX_CHUNKS_PER_DOCUMENT` | `500` | Bounded 1–5000 effective. |
| `KNOWLEDGE_MAX_PDF_PAGES` | `100` | PDF page bound. |
| `KNOWLEDGE_RETRIEVAL_DEFAULT_TOP_K` | `5` | Default result count. |
| `KNOWLEDGE_RETRIEVAL_MAX_TOP_K` | `10` | Request cap (hard max 20). |
| `KNOWLEDGE_RETRIEVAL_MIN_SCORE` | `0.25` | Cosine threshold (0–1). |
| `KNOWLEDGE_MAX_CANDIDATES` | `5000` | Max tenant-scoped chunks scored per query (bounded ≤20000). |

## Limitations

* Ingestion/processing runs synchronously inside the upload/reprocess request;
  large batches are not queued in a background worker (bounded by size/page/
  chunk limits and embedding timeout).
* The default `hashing` provider is lexical, not a semantic neural model.
  Ollama embeddings offer local semantic retrieval but require operator model
  download/startup and were only contract-tested in this environment.
* No OCR: image-only/scanned PDFs extract no readable text and fail safely.
* No legacy `.doc`, HTML, XLSX or image ingestion.
* Retrieval scores chunks in Python from tenant-filtered SQLite rows up to the
  bounded candidate limit; no ANN/vector index is used yet.
* Raw file storage is local disk; multi-instance deployments require shared
  storage and shared database, and orphan cleanup on storage failure is logged
  for operators rather than retried automatically.
* Archived knowledge bases are retained (not hard-deleted); there is no restore
  UI/API yet.
* No document preview/download endpoint in the UI; only metadata and indexed
  retrieval results are exposed.
