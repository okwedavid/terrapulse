# Architecture

## Request path

```
browser ──▶ Next.js server ──▶ /api/proxy/* rewrite ──▶ FastAPI
                                        │
                                        └── correlation id propagated in logs
```

The browser only ever talks to the Next.js origin. This removes CORS entirely, keeps any server
credential out of the client bundle, and lets the web tier be deployed next to the API on any
platform.

## Layers

**API (`app/api/v1`)** — thin routers: validate input, call a service, return a typed schema.
Cross-cutting concerns live in `deps.py`: `current_user`, `optional_user`, `require_admin`,
`require_roles`, rate limiting and audit logging.

**Services (`app/services`)**
- `assessment` — fans out to providers concurrently, normalises results into indicators carrying
  `kind` and full provenance, computes the nowcast composite, and records exactly which indicators
  failed and why.
- `scenario` — SCS curve-number water balance. Pure arithmetic, no I/O, therefore fully unit
  testable and reproducible from the reported intermediates.
- `rag` — ingestion, chunking, deterministic hashing embeddings (word + char n-gram features),
  cosine retrieval, extractive answering with citations, and refusal when evidence is weak.
- `reports` — PDF generation with a frozen snapshot and checksum.
- `notifications` — threshold evaluation with pluggable delivery; never fires on demo data.

**Providers (`app/providers`)** — one module per upstream family. Every provider returns data plus
provenance, and raises a typed error rather than substituting a default. The registry
(`source_registry.py`) is the single source of truth for licences and attributions.

**ML (`app/ml`, `ml/`)** — `app/ml` is inference-time code shipped with the service; `ml/` holds
training CLIs that write artifacts. The service degrades to "susceptibility unavailable" rather
than failing if artifacts are missing, and logs a warning at boot.

## Data-flow invariants

1. **No silent imputation.** A failed provider produces `status: "unavailable"` with the error
   string. Where a method must assume something (soil hydrologic group), the assumption is named
   in the payload.
2. **Four claim types are never merged.** `kind` travels with every value from provider to UI.
3. **Provenance is mandatory.** Every indicator carries source id, name, licence and attribution;
   a test enforces this across the whole registry.
4. **Deterministic outputs where claimed.** Report checksums and embeddings are reproducible.

## Persistence

SQLAlchemy 2 models with Alembic migrations; geometry columns work on both PostGIS and SQLite (via
GeoAlchemy2 serialisation) so development needs no database server. The initial migration creates
23 tables and 31 indexes and is verified to round-trip (`upgrade head` → `downgrade base` →
`upgrade head`).

## Known gaps

- Sequential-notice: the terrain pipeline is CPU-bound and synchronous; a production deployment
  should move raster work to a worker queue.
- Notifications are evaluated on request rather than scheduled.
- The SAR segmentation model is not yet wired into the live assessment path; it is exposed as a
  separate endpoint with its evaluation report so its accuracy is visible before it influences a
  score.
