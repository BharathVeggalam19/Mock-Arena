# AI Interview Arena (Mock.Ai)

A production-oriented, modular monolith AI interview preparation platform for students and freshers.

## Current Status: Phase 1 (Foundation, Auth & Dashboard)

### Completed in Phase 1
- **Modular Monolith Backend:** FastAPI + SQLAlchemy + Alembic + PostgreSQL (`pgvector` ready)
- **Authentication:** JWT access & refresh tokens, `bcrypt` password hashing, protected user endpoints
- **Database Models & Migrations:** `users`, `user_profiles`, `user_rewards`, `achievements`, `user_achievements`
- **Frontend:** React + TypeScript + Vite + Tailwind CSS + Framer Motion with protected routes, responsive sidebar navigation, and gamified dashboard cards (XP, Level, Streaks, Assessment Progress)

### Planned Modules (Subsequent Phases)
- **Phase 2:** Question Bank & Timed Assessment Engine
- **Phase 3:** AI Question Generation (LLM Provider Abstraction)
- **Phase 4:** Previous-Year Paper Ingestion & RAG
- **Phase 5:** Isolated Docker Coding Sandbox
- **Phase 6:** Conversational AI Mock Interviewer
- **Phase 7:** Analytics & Insights

---

## Setup Instructions

### Option A: Full Stack with Docker Compose
```bash
cp .env.example .env
docker compose up --build
```
- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000`
- Swagger Docs: `http://localhost:8000/docs`

### Option B: Local Development (PostgreSQL + Redis via Docker, Apps Local)
1. **Start PostgreSQL & Redis:**
   ```bash
   docker compose up -d postgres redis
   ```
2. **Configure environment:**
   ```bash
   cp .env.example .env
   ```
3. **Run Backend & Alembic Migrations:**
   ```bash
   cd backend
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   alembic upgrade head
   uvicorn app.main:app --reload --port 8000
   ```
4. **Run Frontend:**
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

## Running Tests & Checks
- **Backend tests:** `cd backend && .\.venv\Scripts\python.exe -m pytest -v`
- **Frontend build & typecheck:** `cd frontend && npm run build`
