# PostForge

Multi-shop social post generator using real product photos, deterministic Pillow rendering (with Devanagari & Gurmukhi shaping via `libraqm`), and JSON-only LLM layout selection.

## Status
- **Phase 1** (complete): Repo structure, Dockerfile with `libraqm`, FastAPI skeleton, Neon Postgres + SQLAlchemy 2 + Alembic schema, and Cloudflare R2 storage helper.

## Local Quickstart (Backend)

1. Copy `.env.example` to `.env` and fill in your Neon `DATABASE_URL` and Cloudflare R2 credentials.
2. Create a virtual environment and install dependencies:
   ```bash
   cd backend
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   # Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Run Alembic migrations:
   ```bash
   alembic upgrade head
   ```
4. Start the API server:
   ```bash
   uvicorn app.main:app --reload
   ```
5. Run tests:
   ```bash
   pytest
   ```
