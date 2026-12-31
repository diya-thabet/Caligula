# Caligula

Have you ever questioned your local politician? Ever wondered how they manage their lives, or how their opinions shift from X to Y overnight?

Caligula is a political analytics platform designed to track, measure, and explain these shifts. We analyze a politician's changing stances to determine whether their change of heart was a calculated, strategic move, or just blundering hypocrisy.

## The engine

Under the hood, Caligula is an evidence engine for public-interest allegations,
starting with procurement and public-funds cases in Tunisia. It never asks an
LLM whether something is true. A language model (Claude, or any
OpenAI-compatible model, hosted or running on your own server) breaks an
allegation into checkable sub-claims and reads documents; code then verifies
every quote, hashes every
source, detects official records that were rewritten after the fact, collapses
articles that all trace back to one source, and computes the verdict.

See [docs/architecture.md](docs/architecture.md) for the design and roadmap.

## Docker setup (full stack)

The fastest way to run the complete application — editorial web UI, FastAPI backend, PostgreSQL + pgvector, and private SearXNG search — is with [`docker-compose.full.yml`](docker-compose.full.yml).

### Services

| Service | Host URL / Port | Purpose |
|---|---|---|
| `web` | `http://127.0.0.1:8080` | React/Vite dossier UI behind nginx (proxies `/api/`, `/docs`, `/openapi.json`; `30 MB` upload ceiling; SSE buffering disabled for live progress) |
| `api` | `http://127.0.0.1:8000` | FastAPI backend (`caligula serve`) with per-case Postgres isolation, immutable case ledgers, failed-case relaunch, and document attachment parsing/OCR (`ara+fra+eng`) |
| `db` | `127.0.0.1:5432` | `pgvector/pgvector:pg16` initialized with `schema.sql` (documents scoped per `case_id`) |
| `search` | `http://127.0.0.1:8888` | Private SearXNG instance with JSON search enabled via [`searxng-settings.yml`](searxng-settings.yml) (internal URL `http://search:8080`) |

### 1. Configure `.env`

Copy the template and set a local directory for persistent volumes:

```bash
cp .env.example .env
```

Edit `.env`:

- **Replay-only mode (no API keys needed):** set `CALIGULA_DATA_DIR=./data` (and optionally change `POSTGRES_PASSWORD` / `SEARXNG_SECRET`). The app boots with the synthetic STEG case preloaded.
- **Live investigations:** uncomment and fill in your model credentials and search provider in `.env`:

  ```dotenv
  CALIGULA_DATA_DIR=./data

  # Option A — Claude (Anthropic)
  # ANTHROPIC_API_KEY=sk-ant-...

  # Option B — Any OpenAI-compatible API (NVIDIA NIM, Mistral, OpenRouter, vLLM, Ollama)
  CALIGULA_LLM=openai:MODEL_NAME
  CALIGULA_BASE_URL=https://your-provider/v1
  CALIGULA_API_KEY=...
  CALIGULA_SEARCH=searxng

  # Optional tuning for slower/reasoning models
  # CALIGULA_OUTPUT_MODE=json_object
  # CALIGULA_MAX_TOKENS=16000
  # CALIGULA_HTTP_TIMEOUT=600
  # CALIGULA_MIN_INTERVAL=1.0
  # CALIGULA_REASONING_EFFORT=low
  ```

  Inside Docker Compose, `api` automatically overrides `CALIGULA_SEARXNG_URL` to `http://search:8080` so live web search routes directly to the `search` container. If your LLM runs on the host (for example Ollama on port `11434`), point `CALIGULA_BASE_URL` at `http://host.docker.internal:11434/v1` (on Linux Docker Engine, map `host.docker.internal:host-gateway` via `extra_hosts` or use your host bridge IP).

### 2. Build and start the stack

```bash
docker compose -f docker-compose.full.yml up -d --build
```

Verify that all containers are healthy and check whether live investigations are enabled (`"can_investigate": true`):

```bash
docker compose -f docker-compose.full.yml ps
curl -sf http://127.0.0.1:8080/api/health
```

Open **`http://127.0.0.1:8080`** for the web interface (OpenAPI docs are at `http://127.0.0.1:8080/docs`).

### 3. Persistent storage, restarts, and relaunch

All state is persisted under `${CALIGULA_DATA_DIR}`:

- `pgdata/` — PostgreSQL data directory (documents isolated per `case_id`)
- `cases/` — append-only JSONL ledger per case
- `blobs/` — content-addressed raw document snapshots and sanitized uploads
- `out/` — exported reports

Common lifecycle commands:

```bash
# Rebuild after pulling code changes
docker compose -f docker-compose.full.yml up -d --build api web

# Stream backend logs during an investigation
docker compose -f docker-compose.full.yml logs -f api

# Stop the stack (keeps data in ${CALIGULA_DATA_DIR})
docker compose -f docker-compose.full.yml down
```

Pending plans (`awaiting_plan_approval`) remain actionable across `api` restarts. If a live run is interrupted or fails, you can resume it from the last completed round using **Relaunch investigation** in the UI or `POST /api/cases/{case_id}/relaunch`.

### 4. Document attachments & Arabic/French/English OCR

[`Dockerfile.backend`](Dockerfile.backend) ships with `poppler-utils`, `tesseract-ocr`, `tesseract-ocr-ara`, and `tesseract-ocr-fra` pre-installed, so Arabic, French, and English document ingestion works out of the box in Docker:

- Start a new case from documents via the **New case** form (`POST /api/cases/with-attachments`) or attach files to an existing case from its **Documents** tab (`POST /api/cases/{case_id}/documents/upload`).
- Supported formats: PDF (up to 50 pages, text extraction with automatic OCR fallback on scanned pages), images (`PNG`, `JPG`/`JPEG`, `WEBP`, `TIF`/`TIFF`, EXIF/GPS stripped before OCR), and plain/structured text (`TXT`, `MD`, `CSV`, `JSON`, `HTML`).
- Limits & safety screening: up to 10 files per case, 15 MB per file (`30 MB` nginx request limit); executables, archives, SVGs/XXE, encrypted or scripted PDFs, corrupted/unreadable files, duplicates, and off-topic attachments are rejected and logged.

### 5. Running Postgres tests against Docker

> Never point `CALIGULA_TEST_DSN` at the live `caligula` database — database tests recreate tables. Create a dedicated `caligula_test` database inside the `db` container instead:

```bash
docker compose -f docker-compose.full.yml exec db createdb -U caligula caligula_test
CALIGULA_TEST_DSN=postgresql://caligula:caligula@127.0.0.1:5432/caligula_test pytest -q
```

### Database-only compose

If you prefer running the Python API and Vite frontend directly on your host, [`docker-compose.yml`](docker-compose.yml) starts **only** PostgreSQL + pgvector on port `5432`:

```bash
docker compose up -d
```

## Quick start (local CLI & development)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
pytest                                   # Postgres tests run when CALIGULA_TEST_DSN is set

# Offline: replays recorded readings of the synthetic STEG case, writes the case file
caligula run fixtures/steg_synthetic --report out/steg.md

# Same case on PostgreSQL + pgvector (database-only compose)
docker compose up -d
caligula run fixtures/steg_synthetic --db postgresql://caligula:caligula@localhost:5432/caligula

# Rank procurement awards by red flags
caligula screen fixtures/awards_synthetic.json

# Score labelled cases and sweep the thresholds
caligula calibrate fixtures

# Agents on Claude (needs ANTHROPIC_API_KEY or an `ant auth login` profile)
caligula investigate "Le taux de chômage est tombé à 12 % en 2026" --mode factcheck
caligula investigate "$(jq -r .allegation.text fixtures/steg_synthetic/case.json)" \
    --mode investigate --team --case-dir fixtures/steg_synthetic

# Agents on any OpenAI-compatible API, with our own web search
export CALIGULA_BASE_URL=https://api.mistral.ai/v1 CALIGULA_API_KEY=...
caligula investigate "..." --llm openai:MODEL --search brave          # BRAVE_API_KEY

# ...or on a local open model (Ollama here), so case data stays on your server
caligula investigate "..." --llm openai:qwen3:32b@http://localhost:11434/v1 --search searxng

# Mixed: local collectors, a stronger hosted reviewer
caligula investigate "..." --team --collector-llm openai:qwen3:32b@http://localhost:11434/v1 \
    --reviewer-llm claude --search searxng

# The investigation interface and its API (http://127.0.0.1:8000, API docs at /docs)
pip install -e '.[api]'
(cd web && npm ci && npm run build)                                  # the interface, served at /
caligula serve --replay fixtures/steg_synthetic                      # no model: replayed cases only
caligula serve --llm openai:qwen3:32b@http://localhost:11434/v1 --search searxng --ledgers cases/
```

The interface ([docs/ui.md](docs/ui.md)) and the API
([docs/api.md](docs/api.md)) follow each case through its checkpoints: intake (text claim and/or attached documents), plan approval, the run (with live progress tracking, pause/stop, and failed-case relaunch),
scope decisions by a lawyer, and sign-off, with live events for a step
tracker and one view per interface surface.

Model specs are `claude[:MODEL]` or `openai:MODEL[@BASE_URL]`; defaults come
from `CALIGULA_LLM`, `CALIGULA_BASE_URL`, `CALIGULA_API_KEY` and
`CALIGULA_SEARCH` (SearXNG address in `CALIGULA_SEARXNG_URL`). Weaker models
propose more material that code rejects and may miss evidence; they cannot
make anything count that fails validation.

For local (non-Docker) OCR, install `tesseract-ocr` with the `ara`, `fra`, and `eng` language packs (`tesseract-ocr-ara`, `tesseract-ocr-fra`) and `poppler-utils`.

The STEG case and award records in `fixtures/` are synthetic: every company,
document and amount is fictional. The STEG case exercises the full pipeline: a
demand-surge hypothesis gets falsified, a JORT award rewritten from 120M to 80M
TND gets flagged, three articles citing one leak count as one source, and
invented quotes are rejected.

Caligula's output is an evidence assessment, not a finding of guilt. It does not
name individuals; attribution requires human review and a right of reply.
See [docs/agent.md](docs/agent.md) for the agents and [docs/legal.md](docs/legal.md)
for the legal framework the design follows.
