# Open Licenses & Asset Attribution

PostForge uses only open-licensed fonts, synthetic/self-generated sample assets, and open-source libraries that require zero paid plans.

## Bundled Fonts (`backend/assets/fonts/`)

| Font File | Family | License | Source |
| :--- | :--- | :--- | :--- |
| `NotoSans-Regular.ttf`, `NotoSans-Bold.ttf` | Noto Sans | SIL Open Font License 1.1 (OFL-1.1) | Google Noto Fonts |
| `NotoSansDevanagari-Regular.ttf`, `NotoSansDevanagari-Bold.ttf` | Noto Sans Devanagari | SIL Open Font License 1.1 (OFL-1.1) | Google Noto Fonts |
| `NotoSansGurmukhi-Regular.ttf`, `NotoSansGurmukhi-Bold.ttf` | Noto Sans Gurmukhi | SIL Open Font License 1.1 (OFL-1.1) | Google Noto Fonts |
| `Poppins-Bold.ttf` | Poppins | SIL Open Font License 1.1 (OFL-1.1) | Google Fonts |
| `Montserrat-Bold.ttf` | Montserrat | SIL Open Font License 1.1 (OFL-1.1) | Google Fonts |
| `Oswald-Bold.ttf` | Oswald | SIL Open Font License 1.1 (OFL-1.1) | Google Fonts |
| `BebasNeue-Regular.ttf` | Bebas Neue | SIL Open Font License 1.1 (OFL-1.1) | Google Fonts |
| `Anton-Regular.ttf` | Anton | SIL Open Font License 1.1 (OFL-1.1) | Google Fonts |

## Sample & Test Assets
- `backend/assets/samples/*` and `backend/tests/fixtures/*` are synthetically generated in-repo using Pillow (CC0 / project-owned, no third-party stock images).

## Core Runtime Dependencies
- **Backend**: FastAPI (MIT), Pydantic (MIT), SQLAlchemy (MIT), Alembic (MIT), Pillow (HPND), `libraqm` / `libfribidi` / `libharfbuzz` (MIT / LGPL-2.1+), `boto3` (Apache-2.0), `PyJWT` (MIT), `cryptography` (Apache-2.0 / BSD-3-Clause), `httpx` (BSD-3-Clause).
- **Frontend**: React (MIT), React Router (MIT), Vite (MIT), TypeScript (Apache-2.0).
