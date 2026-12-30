# AI Interview Arena (Mock.Ai)

A full-stack, modular monolith AI interview preparation platform for students and freshers, combining timed assessments, AI-generated questions, previous-year paper RAG ingestion, an isolated Docker coding sandbox, and conversational AI mock interviews.

---

## Architecture Overview

- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS v4, Framer Motion, Monaco Editor (`@monaco-editor/react`), React Router v7 (with route-level code splitting)
- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2, Alembic (modular monolith under `backend/app/modules/`)
- **Relational Database:** PostgreSQL 16 (`users`, `auth`, `questions`, `assessments`, `ai`, `documents` metadata, `code`, `interviews`)
- **Vector Database:** ChromaDB (`PersistentClient` for local development, `HttpClient` service in Docker Compose)
- **Embeddings & LLMs:**
  - **Embeddings:** Local `sentence-transformers` (`all-MiniLM-L6-v2`, 384 dimensions by default), plus interchangeable Gemini and OpenAI embedding adapters
  - **LLMs:** Interchangeable Gemini and OpenAI adapters with structured JSON output, retries, timeouts, and redacted diagnostic error logging
- **Background Workers & Queue:** Celery + Redis
- **Coding Sandbox:** Isolated ephemeral Docker containers (`backend/sandbox/Dockerfile`) with non-root execution, disabled networking, read-only rootfs, CPU/memory/PID limits, and timeouts

---

## Current Implementation Status

### Implemented (Phases 1–6)

1. **Foundation, Auth & Dashboard (`auth`, `users`)**
   - JWT access tokens and rotating, server-revocable refresh tokens with replay detection (`POST /api/v1/auth/register`, `login`, `refresh`, `logout`)
   - `bcrypt` password hashing and production `SECRET_KEY` validation
   - Gamified dark UI dashboard with XP, levels, daily streaks, achievements, and progress tracking

2. **Question Bank & Assessment Engine (`questions`, `assessments`)**
   - Topic and Question Bank management supporting `mcq`, `coding`, `output_prediction`, and `debugging` question types
   - Randomized assessment generation, server-authoritative timers (`expires_at`), answer autosave, mark-for-review, automatic submission on expiry, deterministic backend scoring (including fractional coding marks), and delete protection on referenced questions

3. **AI Question Generation (`ai`)**
   - Prompt, role, topic, difficulty, count, and question-type generation via Gemini or OpenAI
   - Prompt-injection safeguards, Pydantic output validation, duplicate detection, and job preview/approve/regenerate workflows

4. **Document Ingestion & ChromaDB RAG (`documents`)**
   - Secure upload and validation for PDF (PyMuPDF + `pytesseract` OCR fallback), DOCX (`python-docx`), and TXT files
   - Celery + Redis asynchronous chunking, question extraction with page citations, and document re-embedding (`POST /api/v1/documents/{id}/reembed`)
   - PostgreSQL stores relational document/chunk metadata (`documents`, `document_chunks`), while ChromaDB stores embeddings and serves cosine-similarity semantic retrieval with strict `user_id` and embedding-model metadata isolation

5. **Secure Coding Evaluation Arena (`code`)**
   - Monaco-based Python coding interface with Run Code, Submit Solution, runtime/memory reporting, and submission history
   - Visible and hidden test case separation; batched multi-case execution inside isolated non-root Docker containers

6. **Conversational AI Mock Interviewer (`interviews`)**
   - Role, experience level, difficulty, interview type (`Technical`, `HR`, `Coding`, `Mixed`), duration, and question source (`AI`, `Question Bank`, `Documents`, `RAG`) configuration
   - Persistent multi-turn interview sessions with adaptive follow-up questions, integrated Monaco coding workspace, rubric-based answer evaluation, detailed feedback reports, and one-time XP awards

### Planned
- **Phase 7 — Analytics & Insights (`/analytics`):** Detailed cross-assessment topic mastery, weakness detection, and historical readiness trends (currently rendered as a planned module placeholder).

---

## Project Structure

```text
Mock.Ai/
├── .env.example                 # Root environment template (copied to .env)
├── docker-compose.yml           # Postgres, ChromaDB, Redis, DinD sandbox, Backend, Celery, Frontend
├── backend/
│   ├── alembic/versions/        # Database migrations (0001 through 0008)
│   ├── app/
│   │   ├── core/                # Config, database, security, Celery, logging
│   │   └── modules/             # auth, users, questions, assessments, ai, documents, code, interviews
│   ├── sandbox/Dockerfile       # Non-root Python sandbox image
│   ├── tests/                   # Pytest unit, RAG/ChromaDB, coding, interview & live infra suites
│   └── requirements.txt
└── frontend/
    └── src/
        ├── api/                 # API client with token refresh & retry
        ├── components/          # Shared UI & layout components
        ├── context/             # AuthContext
        ├── pages/               # Dashboard, Question Bank, Assessments, AI Generator, Documents, Coding, Interviews
        └── types/
```

---

## Setup Instructions

### Prerequisites
- **Docker & Docker Compose** (for full-stack or container services)
- **Python 3.11 or 3.12** for local backend development (`chromadb` / `onnxruntime` require Python 3.11–3.12 wheels)
- **Node.js 20+** and `npm` for the frontend
- Optional for local OCR: Tesseract OCR installed on PATH (`pytesseract`)

### Option A: Full Stack with Docker Compose

1. Create your root `.env` file from the template and configure `SECRET_KEY` and any LLM API keys (`GEMINI_API_KEY` / `OPENAI_API_KEY`):
   ```bash
   cp .env.example .env
   ```
2. Build the coding sandbox image and start all services:
   ```bash
   docker build -t mockai-python-sandbox:latest ./backend/sandbox
   docker compose up --build
   ```
   - Frontend: `http://localhost:5173`
   - Backend API: `http://localhost:8000`
   - Swagger Docs: `http://localhost:8000/docs`
   - ChromaDB HTTP server: `http://localhost:8001` (container port `8000`)

> **Note:** `docker-compose.yml` configures the backend and Celery worker with `CHROMA_MODE=http` pointing to the `chromadb` service, whereas `.env.example` defaults to `CHROMA_MODE=persistent` (`./chroma_data`) for local development.

---

### Option B: Local Development (Backend + Frontend Locally)

1. **Create and configure the root `.env`:**
   ```bash
   cp .env.example .env
   ```
   Key settings loaded from the root `.env` by `backend/app/core/config.py`:
   - `DATABASE_URL`: PostgreSQL connection string (e.g. `postgresql+psycopg://postgres:<password>@localhost:5432/mockai_db`)
   - `EMBEDDING_PROVIDER=local`, `EMBEDDING_MODEL=all-MiniLM-L6-v2`, `EMBEDDING_DIMENSIONS=384` (no external API key required for RAG embeddings)
   - `CHROMA_MODE=persistent`, `CHROMA_PERSIST_DIRECTORY=./chroma_data`, `CHROMA_COLLECTION_NAME=mockai_documents`
   - `LLM_PROVIDER=gemini` (or `openai`) with corresponding `GEMINI_API_KEY` or `OPENAI_API_KEY`

2. **Start supporting services (PostgreSQL & Redis):**
   Run local PostgreSQL (`mockai_db`) and Redis, or start them via Docker:
   ```bash
   docker compose up -d postgres redis
   ```

3. **Set up the Backend, run Alembic migrations, and start the API:**
   ```bash
   cd backend
   python -m venv .venv
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   # Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   alembic upgrade head
   uvicorn app.main:app --reload --port 8000
   ```

4. **(Optional) Start Celery Worker & Build Coding Sandbox Image:**
   ```bash
   cd backend
   celery -A app.core.celery_app:celery_app worker --loglevel=info
   ```
   ```bash
   docker build -t mockai-python-sandbox:latest ./backend/sandbox
   ```

5. **Run the Frontend:**
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Open `http://localhost:5173`.

---

## Running Tests & Checks

### Backend Tests (SQLite + Mocked LLM / Local ChromaDB)
```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

### Live Infrastructure Tests (Optional)
Live integration checks in `backend/tests/test_live_infrastructure.py` and `backend/tests/test_interviews.py` are skipped by default unless explicitly enabled against running services:
- `RUN_LIVE_POSTGRES_TESTS=1` (requires live PostgreSQL migrated with `alembic upgrade head`)
- `RUN_LIVE_REDIS_TESTS=1` (requires running Redis)
- `RUN_LIVE_DOCKER_TESTS=1` (requires Docker daemon and `mockai-python-sandbox:latest`)
- `RUN_REAL_LOCAL_EMBEDDING_TEST=1` (runs standalone real `all-MiniLM-L6-v2` smoke test)

### Alembic Migration Check
```bash
cd backend
.\.venv\Scripts\alembic.exe upgrade head
```

### Frontend Typecheck & Production Build
```bash
cd frontend
npm run build
```
