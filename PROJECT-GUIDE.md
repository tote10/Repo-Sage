# Repo-Sage: Project Guide

This document is the map for the project. Read it before changing code.

## 1. What are we building?

Repo-Sage is a question-answering assistant for Python repositories.

The user gives it a repository and asks a question such as:

> Where is the password verified?

Repo-Sage should:

1. Read the repository.
2. Break the code into meaningful pieces.
3. Find the pieces related to the question.
4. Ask an LLM to answer using only those pieces.
5. Return the answer with real file and line citations.
6. Later, use tools such as `read_file`, `grep`, and `find_callers` when it needs to investigate further.

The important product promise is:

> Do not just answer. Show the code that proves the answer.

## 2. Where are we now?

The current code is a working RAG prototype.

### Working now

- FastAPI application.
- `/health` endpoint.
- `/index` endpoint.
- `/ask` endpoint.
- AST-based Python function/class chunking.
- Local embeddings, with an offline fallback.
- BM25 keyword search.
- Semantic vector search.
- Hybrid search using both methods.
- Lightweight reranking.
- Structured answers containing sources and confidence.
- Sandboxed `read_file` tool.
- 27 passing tests.

### Not finished yet

These are planned, not complete:

- `grep` tool.
- A complete tool request -> execute -> feed-result-back round trip.
- Multi-step agent loop.
- Loop and spending limits.
- `find_callers`.
- Evaluation question set and automatic scoring.
- Database for Repo-Sage users, repositories, and conversations.
- Authentication for Repo-Sage itself.
- Background indexing and caching.
- Streaming responses.
- Docker, frontend, deployment, and rate limits.

The roadmap is in [weeks/docs/ROADMAP.md](./weeks/docs/ROADMAP.md), and the day-by-day status is in [weeks/docs/tracker.md](./weeks/docs/tracker.md).

## 3. The architecture in one picture

```text
                         POST /index
                              |
                              v
                         chunk_repo()
                              |
                              v
                       AST code chunks
                              |
                              v
                         embeddings
                              |
                              v
                    in-memory RepoIndex cache

User question
     |
     v
POST /ask
     |
     v
hybrid_search()
     |
     +--> semantic vector search
     |
     +--> BM25 keyword search
     |
     +--> reciprocal-rank fusion
     |
     +--> reranking
     |
     v
Relevant code chunks only
     |
     v
LLM prompt requiring JSON
     |
     v
Validated answer + sources + confidence
```

The main rule is that the LLM should not receive the whole repository. It receives only the retrieved chunks.

## 4. How a question moves through the code

### Step 1: FastAPI receives the request

[app/main.py](./app/main.py) creates the FastAPI application and includes the router from [app/api/routes.py](./app/api/routes.py).

`POST /ask` is handled by `ask_question()` in [app/api/routes.py](./app/api/routes.py).

The request model accepts:

```json
{
  "question": "Where is the password verified?",
  "k": 3,
  "repo_path": "sample_repo"
}
```

- `question` is required and cannot be empty.
- `k` controls how many final chunks are returned.
- `repo_path` chooses the repository to inspect.

### Step 2: `/ask` calls the RAG pipeline

The route calls `ask()` from [rag/ask.py](./rag/ask.py).

`ask()` calls `hybrid_search()` from [rag/hybrid.py](./rag/hybrid.py).

### Step 3: Hybrid search retrieves code

`hybrid_search()` performs four operations:

1. Semantic search with embeddings.
2. Keyword search with BM25.
3. Reciprocal Rank Fusion to combine the rankings.
4. Reranking to promote chunks that contain the query terms or symbol name.

The result is a list of `(score, chunk)` pairs.

Each chunk contains information like:

```python
{
    "text": "...function source code...",
    "file": "sample_repo/auth.py",
    "start_line": 12,
    "end_line": 13,
    "name": "hash_password",
    "type": "Function",
    "embedding": [...]
}
```

### Step 4: The prompt is built

`rag/ask.py` formats the retrieved chunks as:

```text
File: sample_repo/auth.py (lines 15-16):
def verify_password(...):
    ...
```

The prompt tells the model:

- Use only the supplied code.
- Say “I don't know” if the code does not contain the answer.
- Return JSON.
- Include sources.

### Step 5: The answer is validated

`StructuredAnswer` in [rag/ask.py](./rag/ask.py) describes the expected response:

```python
{
    "answer": "...",
    "sources": [
        {"file": "sample_repo/auth.py", "lines": "15-16"}
    ],
    "confidence": 0.9
}
```

Pydantic validates this structure.

If `GROQ_API_KEY` is available, the configured Groq model generates the answer. If no key is available, the code returns an offline retrieval summary with citations. This fallback is useful for tests and local development, but it is not a full natural-language answer.

## 5. Every current application file

### `app/`

#### [app/main.py](./app/main.py)

Creates the FastAPI application:

```python
app = FastAPI()
app.include_router(router)
```

This is the application entry point used by Uvicorn:

```bash
uvicorn app.main:app
```

#### [app/api/routes.py](./app/api/routes.py)

Defines the HTTP API.

Important models:

- `AskRequest`: input for `/ask`.
- `AskResponse`: output from `/ask`.
- `IndexRequest`: input for `/index`.
- `IndexResponse`: output from `/index`.
- `CitationChunk`: metadata about retrieved chunks.
- `SourceCitationItem`: structured file/line source.

Important routes:

- `GET /`: confirms the API is running.
- `GET /health`: health check.
- `POST /index`: clears and rebuilds the repository index.
- `POST /ask`: searches the repository and answers a question.

`/index` is intentionally idempotent. It calls `clear_index()` before rebuilding with `force_refresh=True`, so running it twice does not append duplicate cached data.

#### [app/core/config.py](./app/core/config.py)

Loads configuration from environment variables:

- `REPO_PATH`: default repository, normally `sample_repo`.
- `EMBEDDING_MODEL`: default `all-MiniLM-L6-v2`.
- `LLM_MODEL`: default `llama-3.1-8b-instant`.
- `GROQ_API_KEY`: optional API key.
- `DEFAULT_TOP_K`: default number of retrieved chunks.

#### `__init__.py` files

The empty `__init__.py` files mark `app`, `app.api`, and `app.core` as Python packages.

### `rag/`

This directory is the retrieval and answer engine.

#### [rag/load_repo.py](./rag/load_repo.py)

The original simple repository loader.

It reads all Python files into one large string, adding a file header before each file. This represents the Week 2 approach. It remains useful for understanding why sending a whole repository to an LLM becomes expensive and inaccurate.

The current `/ask` pipeline does not use this loader; it uses chunks instead.

#### [rag/chunk.py](./rag/chunk.py)

Converts a repository into meaningful code chunks.

`chunk_repo()`:

- Finds Python files recursively.
- Skips `.git`, virtual environments, caches, `node_modules`, and similar directories.
- Reads each Python file.
- Passes its text to `extract_ast_chunks()`.

`extract_ast_chunks()`:

- Parses Python with the standard-library `ast` module.
- Finds top-level functions, async functions, and classes.
- Uses `lineno` and `end_lineno`.
- Stores the exact source text and metadata.

This is better than fixed-size text chunks because a function or class is usually one meaningful unit.

#### [rag/embed.py](./rag/embed.py)

Turns text into numerical vectors.

Preferred path:

- Loads `sentence-transformers`.
- Uses `all-MiniLM-L6-v2`.

Fallback path:

- Tokenizes words.
- Hashes words into a 64-dimensional vector.
- Normalizes the vector.

The fallback allows tests and basic local behavior when the transformer package/model is unavailable. It is less semantically powerful than a real embedding model.

`embed_chunks()` adds an `embedding` field to every chunk.

`embed_text()` embeds a query so it can be compared with chunk embeddings.

#### [rag/search.py](./rag/search.py)

Contains the in-memory vector index.

`RepoIndex`:

- Calls `chunk_repo()`.
- Calls `embed_chunks()`.
- Stores all chunks.
- Builds a normalized NumPy matrix.

`RepoIndex.search()`:

- Embeds the question.
- Computes dot products against normalized chunk vectors.
- Returns the highest-scoring chunks.

The global `_index_cache` prevents rebuilding the same repository for every question.

`get_repo_index()` returns the cached index or rebuilds it when `force_refresh=True`.

`clear_index()` removes cached indexes. This is used by `/index`.

There is no persistent vector database yet. Restarting the process loses the in-memory index.

#### [rag/bm25.py](./rag/bm25.py)

Implements keyword search.

This is important because embeddings can miss exact code identifiers such as:

```text
hash_password
create_access_token
delete_comment
```

`tokenize()` preserves full identifiers and also splits snake_case names into pieces.

`BM25Index` calculates lexical relevance using term frequency and document frequency.

`keyword_search()` is the simple public helper.

#### [rag/hybrid.py](./rag/hybrid.py)

Combines the two retrieval methods.

`reciprocal_rank_fusion()`:

- Receives multiple ranked lists.
- Gives each result a score based on its rank.
- Deduplicates chunks using `file:start-end`.
- Produces one combined ranking.

`rerank_candidates()`:

- Looks at the query terms.
- Checks whether they occur in the chunk.
- Gives a bonus when the function/class name matches.

This is currently a lightweight reranker, not a neural cross-encoder.

`hybrid_search()` is the default retrieval path used by `/ask`.

#### [rag/ask.py](./rag/ask.py)

Owns the question-answering flow.

`SourceCitation` and `StructuredAnswer` define validated answer data.

`build_prompt()` creates the grounding prompt.

`parse_structured_response()`:

- Parses JSON from the model.
- Removes JSON code fences if present.
- Normalizes source formats.
- Falls back to older `SOURCES:` prose formatting.
- Uses retrieved chunk citations if the model does not provide sources.

`ask()`:

1. Retrieves chunks.
2. Builds context.
3. Calls Groq if configured.
4. Parses and validates the answer.
5. Returns both structured sources and legacy citation strings.

#### [rag/tools.py](./rag/tools.py)

Contains the first tool that an agent could use.

`READ_FILE_TOOL` is the tool schema sent to the model.

`sandbox_path()` prevents directory traversal. A path such as `../../etc/passwd` must remain inside the selected repository or it is rejected.

`read_file()`:

- Reads only regular files.
- Supports optional start and end lines.
- Adds line numbers.
- Limits output to 500 lines.
- Returns explicit errors for missing or unsafe paths.

`execute_tool_call()` dispatches a named call to `read_file()` and logs the invocation.

`request_tool_call()` asks Groq whether it wants to use a tool. Without an API key, it has a small heuristic fallback for questions such as “show me auth.py”.

Important: this file does not yet implement `grep`, and the complete tool round trip is not wired into `/ask`.

### `tests/`

#### [tests/test_health.py](./tests/test_health.py)

Checks that `GET /health` returns HTTP 200 and `{"status": "ok"}`.

#### [tests/test_ask.py](./tests/test_ask.py)

Checks:

- `/ask` returns an answer and citations.
- Source objects contain files.
- Empty questions return HTTP 422.
- `k` limits returned citations.
- `/index` succeeds for a valid path.
- Invalid repository paths return HTTP 400.
- Structured JSON, fenced JSON, and legacy prose responses can be parsed.

#### [tests/test_chunk.py](./tests/test_chunk.py)

Checks AST extraction and confirms chunks contain text, file, and valid line ranges.

#### [tests/test_hybrid.py](./tests/test_hybrid.py)

Checks:

- BM25 finds exact symbols.
- Reciprocal Rank Fusion deduplicates results.
- Hybrid search finds known functions.

#### [tests/test_tools.py](./tests/test_tools.py)

Checks:

- Tool schema.
- Reading files.
- Line ranges.
- Missing files.
- Path traversal protection.
- Unknown tool handling.
- Heuristic and mocked model tool calls.

### `sample_repo/`

This is the fake repository that Repo-Sage studies during tests and demonstrations. It is not the Repo-Sage application itself.

It is a small blog API:

- [sample_repo/auth.py](./sample_repo/auth.py): password hashing and JWT functions.
- [sample_repo/database.py](./sample_repo/database.py): SQLAlchemy engine, session factory, and database dependency.
- [sample_repo/main.py](./sample_repo/main.py): sample FastAPI blog application.
- [sample_repo/models/user.py](./sample_repo/models/user.py): `User` database model.
- [sample_repo/models/post.py](./sample_repo/models/post.py): `Post` and `Comment` models.
- [sample_repo/routes/users.py](./sample_repo/routes/users.py): user endpoints.
- [sample_repo/routes/posts.py](./sample_repo/routes/posts.py): post endpoints.
- [sample_repo/routes/comments.py](./sample_repo/routes/comments.py): comment endpoints.

The sample repository exists so searches have recognizable functions such as `verify_password`, `create_access_token`, and `delete_comment`.

## 6. How to set up and run

Run commands from the repository root:

```bash
cd /home/moti/github/Repo-Sage
```

The existing virtual environment is `.venv`.

Run tests:

```bash
PYTHONPATH=. .venv/bin/python -m pytest -q
```

Expected result currently:

```text
27 passed
```

Start the API:

```bash
PYTHONPATH=. .venv/bin/python -m uvicorn app.main:app --reload
```

Check health:

```bash
curl http://127.0.0.1:8000/health
```

Expected:

```json
{"status":"ok"}
```

Open the automatic API documentation in a browser:

```text
http://127.0.0.1:8000/docs
```

## 7. How to use the API

### Index the sample repository

```bash
curl -X POST http://127.0.0.1:8000/index \
  -H "Content-Type: application/json" \
  -d '{"repo_path":"sample_repo"}'
```

This rebuilds the index. Run it again to verify repeatable re-indexing.

### Ask a question

```bash
curl -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{
    "question": "Where is the password verified?",
    "repo_path": "sample_repo",
    "k": 3
  }'
```

Try exact-symbol retrieval:

```bash
curl -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{
    "question": "Where is create_access_token defined?",
    "repo_path": "sample_repo",
    "k": 3
  }'
```

### Test the file tool directly

```bash
PYTHONPATH=. .venv/bin/python - <<'PY'
from rag.tools import read_file

print(read_file("auth.py", repo_path="sample_repo", start_line=1, end_line=10))
print(read_file("../../etc/passwd", repo_path="sample_repo"))
PY
```

The first call prints numbered source lines. The second call should return an access-denied error.

## 8. Configuration

Create a local `.env` file if you want to configure the application. Do not commit it.

Example:

```dotenv
REPO_PATH=sample_repo
EMBEDDING_MODEL=all-MiniLM-L6-v2
LLM_MODEL=llama-3.1-8b-instant
GROQ_API_KEY=your-key-here
DEFAULT_TOP_K=5
```

The API can run without `GROQ_API_KEY`, but the answer is only the local retrieval fallback. A real generated answer requires a valid key.

## 9. What to learn from the project

The project is intentionally built in layers:

1. **FastAPI:** receive and validate HTTP requests.
2. **Repository loading:** read source files.
3. **Chunking:** split code into useful units.
4. **Embeddings:** represent meaning as vectors.
5. **Vector search:** find semantically similar chunks.
6. **Keyword search:** find exact symbols.
7. **Hybrid ranking:** combine different retrieval strengths.
8. **Grounded prompting:** tell the model to use only retrieved code.
9. **Structured output:** make answers predictable JSON.
10. **Tools:** let the model request additional code inspection.
11. **Agents:** repeat tool calls safely when one action is not enough.
12. **Evals:** measure whether answers are correct.
13. **Production:** persistence, authentication, caching, streaming, Docker, and deployment.

Do not jump to agents or deployment before retrieval is understandable and testable. The current next concrete feature is the safe `grep` tool, followed by one complete tool round trip.

## 10. Suggested next work session

Use this order:

1. Read this guide once.
2. Run the tests.
3. Start the API.
4. Call `/index`.
5. Ask three questions:
   - “Where is the password verified?”
   - “Where is an access token created?”
   - “What happens if I delete comments?”
6. Inspect the returned `sources` and open those exact lines in `sample_repo`.
7. Read [rag/hybrid.py](./rag/hybrid.py) and [rag/tools.py](./rag/tools.py).
8. Implement `grep(pattern)` with:
   - repository sandboxing,
   - a maximum number of matches,
   - `file:line` output,
   - tests for normal search and path escape attempts.
9. Only then wire the tool into a single request -> execute -> result -> final answer flow.

The immediate goal is not to build everything. The immediate goal is to understand and finish one reliable loop:

```text
question -> retrieve code -> inspect code -> answer with proof
```

