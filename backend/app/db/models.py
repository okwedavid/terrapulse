"""TerraPulse relational + geospatial schema.

Design notes
------------
* Every environmental value is stored as an ``environmental_observations`` row carrying
  source id, timestamp, units, geographic coverage and processing history, so no number
  can exist in the system without provenance.
* ``data_mode`` is recorded on every observation ('real' | 'demo') so demonstration data
  can never be silently merged into production observations.
* Geometry columns are PostGIS GEOMETRY on PostgreSQL and GeoJSON TEXT elsewhere.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Geometry, TimestampMixin, utcnow


def _uuid() -> str:
    return uuid.uuid4().hex


class Role(Base, TimestampMixin):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(32), unique=True)          # public|farmer|business|admin
    description: Mapped[str | None] = mapped_column(Text)


class User(Base, TimestampMixin):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(120))
    # public|farmer|business|admin|super_admin. "super_admin" may additionally grant and revoke
    # the admin role; plain "admin" moderates reports and nothing more.
    role: Mapped[str] = mapped_column(String(32), default="public")
    organisation: Mapped[str | None] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # consent tracking - we store no PII beyond email/display name
    marketing_consent: Mapped[bool] = mapped_column(Boolean, default=False)

    locations: Mapped[list[SavedLocation]] = relationship(back_populates="user", cascade="all, delete-orphan")


class SavedLocation(Base, TimestampMixin):
    __tablename__ = "saved_locations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(24), default="home")        # home|farm|business|other
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    geom: Mapped[dict | None] = mapped_column(Geometry("POINT"))
    admin_area: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    alert_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    geometry_wkt_source: Mapped[str | None] = mapped_column(String(40), default="user_pin")

    user: Mapped[User] = relationship(back_populates="locations")

    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_saved_locations_user_name"),
                      Index("ix_saved_locations_bbox", "latitude", "longitude"))


class DataSource(Base, TimestampMixin):
    """Catalogue of external providers with licence + attribution metadata."""
    __tablename__ = "data_sources"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)        # e.g. copernicus_dem
    name: Mapped[str] = mapped_column(String(160))
    provider: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(48))                    # elevation|landcover|rainfall|soil|labels|imagery
    licence: Mapped[str] = mapped_column(String(200))
    attribution: Mapped[str] = mapped_column(Text)
    # Text, not String(160): these fields carry licence terms and attribution strings that
    # legitimately run long, and truncating them would silently drop restrictions such as
    # "free tier is non-commercial only". SQLite accepts overlong values silently, so the
    # original widths only failed on PostgreSQL.
    commercial_use: Mapped[str] = mapped_column(Text)
    spatial_resolution: Mapped[str | None] = mapped_column(String(80))
    temporal_resolution: Mapped[str | None] = mapped_column(String(80))
    latency: Mapped[str | None] = mapped_column(String(120))
    requires_credentials: Mapped[bool] = mapped_column(Boolean, default=False)
    docs_url: Mapped[str | None] = mapped_column(String(400))
    limitations: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Dataset(Base, TimestampMixin):
    """A versioned artifact (raster window, vector layer, training set)."""
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"), index=True)
    data_mode: Mapped[str] = mapped_column(String(8), default="real")
    version: Mapped[str] = mapped_column(String(32), default="1")
    format: Mapped[str] = mapped_column(String(24))                      # cog|geotiff|geojson|parquet|shp
    storage_uri: Mapped[str | None] = mapped_column(String(600))
    bbox: Mapped[list | None] = mapped_column(JSON)                      # [minx,miny,maxx,maxy]
    crs: Mapped[str] = mapped_column(String(32), default="EPSG:4326")
    resolution_m: Mapped[float | None] = mapped_column(Float)
    temporal_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    temporal_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    bytes: Mapped[int | None] = mapped_column(Integer)
    checksum: Mapped[str | None] = mapped_column(String(64))
    licence: Mapped[str | None] = mapped_column(String(200))
    attribution: Mapped[str | None] = mapped_column(Text)
    processing_history: Mapped[list | None] = mapped_column(JSON)
    metadata_json: Mapped[dict | None] = mapped_column(JSON)
    obs_count: Mapped[int] = mapped_column(Integer, default=0)

    source: Mapped[DataSource] = relationship()


class IngestionJob(Base, TimestampMixin):
    __tablename__ = "ingestion_jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"), index=True)
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("datasets.id"))
    status: Mapped[str] = mapped_column(String(16), default="pending")   # pending|running|success|failed|cached
    trigger: Mapped[str] = mapped_column(String(24), default="manual")   # manual|schedule|api
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    records_in: Mapped[int | None] = mapped_column(Integer)
    records_out: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    params: Mapped[dict | None] = mapped_column(JSON)


class EnvironmentalObservation(Base, TimestampMixin):
    """One measured/derived environmental value at a location and time."""
    __tablename__ = "environmental_observations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    indicator: Mapped[str] = mapped_column(String(48), index=True)       # elevation, rainfall_mm, landcover_class...
    value: Mapped[float | None] = mapped_column(Float)
    value_text: Mapped[str | None] = mapped_column(String(120))
    unit: Mapped[str | None] = mapped_column(String(24))
    latitude: Mapped[float] = mapped_column(Float, index=True)
    longitude: Mapped[float] = mapped_column(Float, index=True)
    geom: Mapped[dict | None] = mapped_column(Geometry("POINT"))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"), index=True)
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("datasets.id"))
    ingest_job_id: Mapped[str | None] = mapped_column(ForeignKey("ingestion_jobs.id"))
    kind: Mapped[str] = mapped_column(String(24), default="observed")    # observed|forecast|predicted|simulated|reported|reanalysis
    data_mode: Mapped[str] = mapped_column(String(8), default="real")
    quality_flag: Mapped[str] = mapped_column(String(16), default="ok")  # ok|suspect|estimated
    processing: Mapped[dict | None] = mapped_column(JSON)
    raw: Mapped[dict | None] = mapped_column(JSON)

    __table_args__ = (Index("ix_obs_lookup", "indicator", "latitude", "longitude", "observed_at"),)


class ModelVersion(Base, TimestampMixin):
    __tablename__ = "model_versions"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)         # susceptibility-xgb-v1
    task: Mapped[str] = mapped_column(String(48))                        # flood_susceptibility|flood_segmentation
    algorithm: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(24))
    stage: Mapped[str] = mapped_column(String(16), default="candidate")   # candidate|staging|production|archived
    artifact_uri: Mapped[str | None] = mapped_column(String(500))
    training_data_slug: Mapped[str | None] = mapped_column(String(120))
    feature_names: Mapped[list | None] = mapped_column(JSON)
    hyperparams: Mapped[dict | None] = mapped_column(JSON)
    train_regions: Mapped[list | None] = mapped_column(JSON)
    test_regions: Mapped[list | None] = mapped_column(JSON)
    train_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    train_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seed: Mapped[int | None] = mapped_column(Integer)
    git_commit: Mapped[str | None] = mapped_column(String(48))
    notes: Mapped[str | None] = mapped_column(Text)
    is_serving: Mapped[bool] = mapped_column(Boolean, default=False)

    evaluations: Mapped[list[ModelEvaluation]] = relationship(back_populates="model", cascade="all, delete-orphan")


class ModelEvaluation(Base, TimestampMixin):
    __tablename__ = "model_evaluations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    model_id: Mapped[str] = mapped_column(ForeignKey("model_versions.id", ondelete="CASCADE"), index=True)
    split: Mapped[str] = mapped_column(String(32))                       # spatial_holdout|random|temporal
    metrics: Mapped[dict] = mapped_column(JSON)
    n_samples: Mapped[int | None] = mapped_column(Integer)
    n_positive: Mapped[int | None] = mapped_column(Integer)
    thresholds: Mapped[dict | None] = mapped_column(JSON)
    notes: Mapped[str | None] = mapped_column(Text)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    model: Mapped[ModelVersion] = relationship(back_populates="evaluations")


class EnvironmentalAssessment(Base, TimestampMixin):
    """A stored, explainable risk assessment for a point."""
    __tablename__ = "environmental_assessments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    latitude: Mapped[float] = mapped_column(Float, index=True)
    longitude: Mapped[float] = mapped_column(Float, index=True)
    geom: Mapped[dict | None] = mapped_column(Geometry("POINT"))
    hazard: Mapped[str] = mapped_column(String(32), default="flood")     # flood|erosion|heat
    assessment_kind: Mapped[str] = mapped_column(String(24), default="susceptibility")
    score: Mapped[float] = mapped_column(Float)                          # 0..1 calibrated susceptibility
    risk_category: Mapped[str] = mapped_column(String(24))               # Very Low..Very High
    confidence: Mapped[float | None] = mapped_column(Float)
    factors: Mapped[list] = mapped_column(JSON)                          # [{name,value,contribution,direction}]
    model_id: Mapped[str | None] = mapped_column(ForeignKey("model_versions.id"))
    inputs: Mapped[dict | None] = mapped_column(JSON)
    provenance: Mapped[dict | None] = mapped_column(JSON)
    data_mode: Mapped[str] = mapped_column(String(8), default="real")
    data_freshness: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    limitations: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class SatelliteScene(Base, TimestampMixin):
    __tablename__ = "satellite_scenes"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)        # STAC item id
    platform: Mapped[str] = mapped_column(String(24))                   # sentinel-1|sentinel-2
    collection: Mapped[str] = mapped_column(String(48))
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    cloud_cover: Mapped[float | None] = mapped_column(Float)
    bbox: Mapped[list] = mapped_column(JSON)
    footprint: Mapped[dict | None] = mapped_column(Geometry("POLYGON"))
    assets: Mapped[dict | None] = mapped_column(JSON)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    metadata_json: Mapped[dict | None] = mapped_column(JSON)
    data_mode: Mapped[str] = mapped_column(String(8), default="real")


class PredictionResult(Base, TimestampMixin):
    __tablename__ = "prediction_results"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    scene_id: Mapped[str | None] = mapped_column(ForeignKey("satellite_scenes.id"), index=True)
    model_id: Mapped[str | None] = mapped_column(ForeignKey("model_versions.id"))
    task: Mapped[str] = mapped_column(String(48), default="flood_segmentation")
    bbox: Mapped[list] = mapped_column(JSON)
    mask_uri: Mapped[str | None] = mapped_column(String(500))            # stored GeoTIFF / PNG mask
    overlay_uri: Mapped[str | None] = mapped_column(String(500))
    water_fraction: Mapped[float | None] = mapped_column(Float)
    area_km2: Mapped[float | None] = mapped_column(Float)
    inference_ms: Mapped[float | None] = mapped_column(Float)
    tile_size: Mapped[int | None] = mapped_column(Integer)
    source_data_mode: Mapped[str] = mapped_column(String(8), default="real")
    result_kind: Mapped[str] = mapped_column(String(24), default="predicted")
    data_mode: Mapped[str] = mapped_column(String(8), default="real")
    stats: Mapped[dict | None] = mapped_column(JSON)


class SimulationScenario(Base, TimestampMixin):
    __tablename__ = "simulation_scenarios"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    params: Mapped[dict] = mapped_column(JSON)                           # rainfall_intensity, duration, saturation...
    baseline: Mapped[dict | None] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    engine_version: Mapped[str] = mapped_column(String(24), default="hydrology-0.1")
    is_hypothetical: Mapped[bool] = mapped_column(Boolean, default=True)


class CommunityReport(Base, TimestampMixin):
    __tablename__ = "community_reports"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    category: Mapped[str] = mapped_column(String(32), index=True)       # flood|blocked_drainage|erosion|waterlogging|other
    description: Mapped[str] = mapped_column(Text)
    latitude: Mapped[float] = mapped_column(Float, index=True)
    longitude: Mapped[float] = mapped_column(Float, index=True)
    geom: Mapped[dict | None] = mapped_column(Geometry("POINT"))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    photo_uri: Mapped[str | None] = mapped_column(String(500))
    photo_checksum: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24), default="unverified")  # unverified|verified|rejected|duplicate
    verification_note: Mapped[str | None] = mapped_column(Text)
    # What the reviewer actually did to check it. A moderator marking a report "verified" with
    # no stated basis is indistinguishable from a rubber stamp, so the method is recorded
    # alongside the verdict: satellite_check | photo | field_visit | cross_reference | other.
    verification_method: Mapped[str | None] = mapped_column(String(32))
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duplicate_of: Mapped[str | None] = mapped_column(ForeignKey("community_reports.id"))
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)
    reporter_contact: Mapped[str | None] = mapped_column(String(320))
    abuse_score: Mapped[float] = mapped_column(Float, default=0.0)
    client_fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)

    reviews: Mapped[list[ReportReview]] = relationship(back_populates="report", cascade="all, delete-orphan")


class ReportReview(Base, TimestampMixin):
    __tablename__ = "report_reviews"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    report_id: Mapped[str] = mapped_column(ForeignKey("community_reports.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(24))
    rationale: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[dict | None] = mapped_column(JSON)      # method, duplicate_of, ...

    report: Mapped[CommunityReport] = relationship(back_populates="reviews")


class NotificationPreference(Base, TimestampMixin):
    __tablename__ = "notification_preferences"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    location_id: Mapped[str | None] = mapped_column(ForeignKey("saved_locations.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(16), default="email")
    risk_threshold: Mapped[str] = mapped_column(String(24), default="high")   # moderate|high|very_high
    rainfall_threshold_mm: Mapped[float | None] = mapped_column(Float, default=50.0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    quiet_hours: Mapped[str | None] = mapped_column(String(16))


class NotificationEvent(Base, TimestampMixin):
    __tablename__ = "notification_events"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    location_id: Mapped[str | None] = mapped_column(ForeignKey("saved_locations.id"))
    event_type: Mapped[str] = mapped_column(String(48))                 # threshold_breach|report_verified|system
    severity: Mapped[str] = mapped_column(String(16), default="info")
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict | None] = mapped_column(JSON)
    channel: Mapped[str] = mapped_column(String(16), default="email")
    status: Mapped[str] = mapped_column(String(16), default="queued")    # queued|sent|failed|read
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)


class GeneratedReport(Base, TimestampMixin):
    __tablename__ = "generated_reports"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    location_id: Mapped[str | None] = mapped_column(ForeignKey("saved_locations.id"))
    title: Mapped[str] = mapped_column(String(200))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    report_type: Mapped[str] = mapped_column(String(32), default="location_environmental")
    format: Mapped[str] = mapped_column(String(8), default="pdf")
    file_uri: Mapped[str | None] = mapped_column(String(500))
    checksum: Mapped[str | None] = mapped_column(String(64))
    snapshot: Mapped[dict | None] = mapped_column(JSON)                  # frozen inputs used
    data_mode: Mapped[str] = mapped_column(String(8), default="real")
    generated_ms: Mapped[float | None] = mapped_column(Float)


class AuditLog(Base, TimestampMixin):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity: Mapped[str | None] = mapped_column(String(48))
    entity_id: Mapped[str | None] = mapped_column(String(48))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    detail: Mapped[dict | None] = mapped_column(JSON)
    correlation_id: Mapped[str | None] = mapped_column(String(32))


# ---------------- TerraGuide (grounded RAG) ----------------

class KnowledgeDocument(Base, TimestampMixin):
    __tablename__ = "knowledge_documents"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    publisher: Mapped[str] = mapped_column(String(200))
    doc_type: Mapped[str] = mapped_column(String(32), default="guidance")  # guidance|methodology|dataset_doc
    url: Mapped[str | None] = mapped_column(String(500))
    licence: Mapped[str | None] = mapped_column(String(200))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checksum: Mapped[str | None] = mapped_column(String(64))
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)

    chunks: Mapped[list[KnowledgeChunk]] = relationship(back_populates="document", cascade="all, delete-orphan")


class KnowledgeChunk(Base, TimestampMixin):
    __tablename__ = "knowledge_chunks"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text)
    tokens: Mapped[int | None] = mapped_column(Integer)
    embedding: Mapped[list | None] = mapped_column(JSON)                 # pgvector column in Postgres via migration
    embedding_model: Mapped[str] = mapped_column(String(64), default="hashing-256")
    metadata_json: Mapped[dict | None] = mapped_column(JSON)

    document: Mapped[KnowledgeDocument] = relationship(back_populates="chunks")


class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    context_location: Mapped[dict | None] = mapped_column(JSON)
    message_count: Mapped[int] = mapped_column(Integer, default=0)


class ConversationMessage(Base, TimestampMixin):
    __tablename__ = "conversation_messages"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))                       # user|assistant|system
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list | None] = mapped_column(JSON)
    retrieved: Mapped[list | None] = mapped_column(JSON)
    grounded: Mapped[bool | None] = mapped_column(Boolean)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    provider: Mapped[str | None] = mapped_column(String(32))


ALL_MODELS = [
    Role, User, SavedLocation, DataSource, Dataset, IngestionJob, EnvironmentalObservation,
    ModelVersion, ModelEvaluation, EnvironmentalAssessment, SatelliteScene, PredictionResult,
    SimulationScenario, CommunityReport, ReportReview, NotificationPreference, NotificationEvent,
    GeneratedReport, AuditLog, KnowledgeDocument, KnowledgeChunk, Conversation, ConversationMessage,
]
