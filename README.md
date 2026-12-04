# TerraPulse

Environmental intelligence for a changing Nigeria: flood susceptibility, current conditions,
observed radar water, and hypothetical storm scenarios — each labelled as the distinct kind of
claim it is.

**Decision support only. TerraPulse is not an emergency authority and does not issue flood
warnings. Follow NiMet, NIHSA and NEMA for official guidance.**

---

## What it does

| Surface | Question it answers | Claim type |
|---|---|---|
| Susceptibility | How predisposed is this land to flooding? | Model prediction (static) |
| Nowcast | What do conditions look like right now? | Composite index of current drivers |
| Radar water | Did radar see water here on a given date? | Observed proxy |
| Scenario | What would an extreme storm do here? | Hypothetical simulation |

These four are never blended into one number. Every indicator carries its source, licence and a
`kind` tag, and unavailable inputs are reported as unavailable rather than imputed.

## Stack

- **Backend** — FastAPI, SQLAlchemy 2, Alembic, Pydantic v2. 49 documented endpoints.
- **ML** — scikit-learn/XGBoost susceptibility model, PyTorch U-Net for SAR water segmentation,
  rasterio/GDAL terrain processing.
- **Data** — Copernicus GLO-30 DEM, ESA WorldCover, SoilGrids, ERA5 and forecast APIs, GloFAS,
  Sentinel-1 RTC via Microsoft Planetary Computer, UNOSAT flood extents.
- **Frontend** — Next.js 15 (App Router), React 19, Tailwind, MapLibre GL, Recharts.
- **Tests** — pytest (92) and Vitest (18).

## Quick start (development, SQLite)

```bash
cd backend
pip install .
export MPLCONFIGDIR=/tmp/mpl
export TERP_DATABASE_URL="sqlite+pysqlite:///./terrapulse_dev.db"
python -m alembic upgrade head
python -m ml.seed            # roles, demo users, demo locations, community reports
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

```bash
cd frontend
npm install
TFRONT_API_INTERNAL_URL=http://localhost:8000 npm run dev   # http://localhost:3000
```

The web app proxies `/api/proxy/*` to the API server-side, so the browser never needs CORS and no
credential is ever placed in a client bundle.

Demo accounts (development only): `demo@example.com / demo12345`, `farmer@example.com /
farmer12345`, `admin@example.com / admin12345`.

## Full stack (Docker)

```bash
export TERP_JWT_SECRET="$(python -c 'import secrets;print(secrets.token_urlsafe(48))')"
docker compose up --build
```

Brings up PostGIS, runs migrations, serves the API on `:8000` and the web app on `:3000`.

## Tests

```bash
cd backend  && MPLCONFIGDIR=/tmp/mpl python -m pytest tests/ -q
cd backend  && TERP_ALLOW_NETWORK=1 python -m pytest tests/test_providers_integration.py -q
cd frontend && npm run test && npm run typecheck && npm run lint
```

Tests are offline by default (`TERP_ALLOW_NETWORK=0`). Provider tests hit real APIs and assert
physical plausibility and contract shape — never specific values that would rot.

## Machine learning

```bash
cd backend
python -m ml.ingest                 # registry, knowledge corpus, UNOSAT observations
python -m ml.train_susceptibility   # spatial holdout evaluation + model card
python -m ml.train_segmentation     # Sentinel-1 water segmentation vs. thresholds
```

Both trainers write artifacts to `artifacts/models/` and evaluation reports to
`artifacts/reports/`. Reports include the caveats that limit them, including the segmentation
holdout being re-scored after a leakage bug was found (IoU 0.550, not the invalid 0.782).

## Repository layout

```
backend/
  app/
    api/v1/          routers: auth, locations, assess, terrain, scenarios, satellite,
                     community, terraguide, reports, notifications, provenance
    core/            config, security, logging, errors
    db/              models, session, base
    ml/              terrain, features, susceptibility, unet, inference
    providers/       DEM/raster, STAC, Open-Meteo, SoilGrids, source registry
    services/        assessment fusion, scenario, RAG, reports, notifications, caching
  ml/                training and data-ingestion CLIs
  data/knowledge/    curated markdown corpus powering TerraGuide
  tests/             pytest suite
  alembic/           migrations
frontend/
  src/app/           routes (assess, map, scenarios, guide, community, locations, trust pages)
  src/components/    design system and feature components
  src/lib/           typed API client and auth context
```

## Configuration

All settings are environment variables prefixed `TERP_` (backend) or `TFRONT_` (frontend); see
`backend/app/core/config.py`. The app refuses to start in production with a default JWT secret.

Licensing of every upstream dataset — including which providers forbid commercial use — is
exposed at `/provenance` and `/api/v1/provenance/sources`.
