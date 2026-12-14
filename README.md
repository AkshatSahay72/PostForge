# PostForge

Multi-shop social post generator where small businesses upload **real product photos**, describe what they want to say, and get branded social media posts rendered deterministically with Pillow (`libraqm` for English, Hindi Devanagari, and Punjabi Gurmukhi).

An LLM (Groq JSON mode) only selects layout zones, text copy, and captions—never pixels or AI-generated images.

## Architecture
- **Backend**: Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2 + Alembic, Pillow (`libraqm` + `libfribidi` + `libharfbuzz`)
- **Database**: Neon Postgres (`DATABASE_URL`)
- **Storage**: Cloudflare R2 via `boto3` S3-compatible API (ephemeral-disk safe)
- **LLM**: Groq API behind `LLMProvider` (`GROQ_MODEL` configurable)
- **Frontend**: React + Vite + TypeScript (mobile-first)

---

## Local Development

### 1. Environment Variables
Copy `.env.example` to `.env` in the repo root (or `backend/.env`) and configure:
- `DATABASE_URL` (Neon Postgres URL)
- `JWT_SECRET_KEY` & `ADMIN_API_KEY`
- `R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME`
- `GROQ_API_KEY`, `GROQ_MODEL`

### 2. Backend Setup
```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Run backend tests:
```bash
pytest -v
```

Render a sample post via CLI (no DB/LLM needed):
```bash
python -m app.renderer.cli \
  --config assets/samples/sample_pa.json \
  --photo assets/samples/cement_bags.jpg \
  --brand assets/samples/brand_punjab.json \
  --logo assets/samples/shop_logo.png \
  --out tmp/sample_pa.png
```

### 3. Frontend Setup
```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

---

## Cloud Deployment

### Neon Postgres
1. Create a Neon project and database `postforge`.
2. Copy the connection string (`postgresql://...?sslmode=require`) into `DATABASE_URL`.

### Cloudflare R2
1. Create an R2 bucket named `postforge`.
2. Create an R2 API Token with Object Read & Write permissions.
3. Set `R2_ENDPOINT_URL` (`https://<account_id>.r2.cloudflarestorage.com`), `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, and `R2_BUCKET_NAME`.

### Render (Backend Docker)
1. Connect the GitHub repo in Render or use [`render.yaml`](render.yaml).
2. Render builds [`backend/Dockerfile`](backend/Dockerfile) (which compiles/verifies Pillow `libraqm` support) and runs `alembic upgrade head && uvicorn ...` on boot.
3. Set `CORS_ORIGINS` to your Vercel frontend URL.

### Vercel (Frontend)
1. Import the repo in Vercel with **Root Directory** set to `frontend`.
2. [`frontend/vercel.json`](frontend/vercel.json) configures Vite build and SPA routing.
3. Set `VITE_API_BASE_URL` to `https://<your-render-service>.onrender.com/api/v1`.

---

## Invite-Only Onboarding Flow
Create the first shop and invite code using `X-Admin-Secret`:
```bash
curl -X POST http://localhost:8000/api/v1/admin/shops \
  -H "X-Admin-Secret: <ADMIN_API_KEY>" \
  -H "Content-Type: application/json" \
  -d '{"name":"Gill Cement & Steel","phone":"9876543210","languages":["en","pa"]}'
```
Share the returned `invite_code` with the shop owner so they can activate their account at `/login`.


---

## Presence Coach & Official Instagram API
PostForge uses **no scraping** and **no unofficial private APIs**. All Instagram access goes through `InstagramProvider`:
- Local dev / tests default to `MockInstagramProvider` (`USE_MOCK_INSTAGRAM=true`).
- Production uses `OfficialInstagramProvider` (Instagram API with Instagram Login for Business/Creator accounts).
- **Meta App Review Permissions Required**:
  - `instagram_business_basic` (profile & media list)
  - `instagram_business_manage_insights` (reach & online-time insights)
  - Optional `ENABLE_LOCAL_BENCHMARKING=true` uses official Business Discovery (requires Instagram Graph API Business Discovery approval).
- OAuth tokens are encrypted at rest with Fernet (`TOKEN_ENCRYPTION_KEY`) and deleted on Disconnect.
