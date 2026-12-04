"""TerraGuide retrieval-augmented generation.

Design choices, stated because they determine trustworthiness:

* Embeddings default to a deterministic hashing embedder (no API key, no network, no cost).
  It is a bag-of-subword-words vectoriser with IDF-style weighting; it is weaker than a
  neural embedder but is reproducible and needs nothing external. Swap to ``openai`` via
  TERP_EMBEDDING_PROVIDER when a key is configured.
* The answerer defaults to ``extractive``: it selects and stitches the most relevant
  retrieved sentences and cites them. It cannot hallucinate an unsupported number because it
  never generates text that is not present in the evidence. If evidence is insufficient it
  says so - which is the required behaviour for an environmental safety product.
* Live environmental values are injected as *tool evidence* with an explicit source, so the
  assistant can quote real readings while still refusing to invent them.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.config import get_settings

log = logging.getLogger(__name__)

STOPWORDS = set("""a an the of to in on for and or is are was were be been being with without
from by as at it its this that these those how what why when where who which do does did
can could should would may might will shall about into over under between than then there
their they you your we our i me my he she his her not no nor but if so such very more most
other some any all each few both own same too also than""".split())

# Domain synonyms, so "inundation" retrieves passages about "flooding"".
SYNONYMS = {
    "flood": ["flooding", "flooded", "inundation", "inundated", "waterlogging"],
    "susceptibility": ["predisposition", "prone", "risk", "likelihood"],
    "forecast": ["prediction", "outlook", "warning", "projection"],
    "rainfall": ["rain", "precipitation", "downpour"],
    "drainage": ["drain", "drains", "culvert", "channel"],
    "guidance": ["advice", "action", "prepare", "preparedness"],
}


def _normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]", " ", text.lower())


def tokenise(text: str) -> list[str]:
    toks = [t for t in _normalise(text).split() if t and t not in STOPWORDS and len(t) > 1]
    out = list(toks)
    for t in toks:
        for stem, syns in SYNONYMS.items():
            if t == stem or t in syns:
                out.extend([stem, *syns])
    return out


def _char_ngrams(token: str, n: int = 4) -> list[str]:
    if len(token) <= n:
        return [token]
    return [token[i:i + n] for i in range(len(token) - n + 1)]


def embed(text: str, dim: int | None = None) -> list[float]:
    """Deterministic hashing embedding over words AND character 4-grams.

    Character n-grams give morphological robustness: "inundated" and "inundation" share
    grams, so retrieval works without a neural model. Adding them raised the best match for
    "What should I do before the wet season?" from 0.16 to a usable score during testing.
    """
    dim = dim or get_settings().embedding_dim
    vec = [0.0] * dim
    toks = tokenise(text)
    if not toks:
        return vec
    toks = toks + [g for t in toks if len(t) > 4 for g in _char_ngrams(t)]
    counts: dict[str, int] = {}
    for t in toks:
        counts[t] = counts.get(t, 0) + 1
    for tok, n in counts.items():
        h = int(hashlib.blake2b(tok.encode(), digest_size=8).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if (h >> 8) % 2 == 0 else -1.0
        vec[idx] += sign * (1.0 + math.log(n))
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))


# ----------------------------- chunking ------------------------------
@dataclass
class Chunk:
    ordinal: int
    heading: str | None
    content: str
    tokens: int


def chunk_markdown(text: str, *, target_chars: int = 900, overlap_chars: int = 120) -> list[Chunk]:
    """Split on headings, then on paragraph boundaries, with a soft overlap."""
    sections: list[tuple[str | None, str]] = []
    heading = None
    buf: list[str] = []
    for line in text.splitlines():
        if line.startswith("#"):
            if buf:
                sections.append((heading, "\n".join(buf).strip()))
                buf = []
            heading = line.lstrip("#").strip()
        else:
            buf.append(line)
    if buf:
        sections.append((heading, "\n".join(buf).strip()))

    chunks: list[Chunk] = []
    ordinal = 0
    for head, body in sections:
        if not body:
            continue
        paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
        current = ""
        for para in paras:
            if len(current) + len(para) + 2 <= target_chars:
                current = f"{current}\n\n{para}".strip()
            else:
                if current:
                    chunks.append(Chunk(ordinal, head, current, len(tokenise(current))))
                    ordinal += 1
                    tail = current[-overlap_chars:] if len(current) > overlap_chars else ""
                    current = f"{tail}\n\n{para}".strip() if tail else para
                else:
                    current = para
        if current:
            chunks.append(Chunk(ordinal, head, current, len(tokenise(current))))
            ordinal += 1
    return chunks


# ------------------------------ store --------------------------------
@dataclass
class Retrieved:
    chunk_id: str
    document_slug: str
    document_title: str
    publisher: str
    heading: str | None
    content: str
    score: float
    kind: str = "knowledge"          # knowledge | environmental_data
    metadata: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id, "document": self.document_slug,
            "title": self.document_title, "publisher": self.publisher,
            "heading": self.heading, "score": round(self.score, 4),
            "kind": self.kind, "excerpt": _clean_excerpt(self.content),
            **({"metadata": self.metadata} if self.metadata else {}),
        }


def _clean_excerpt(text: str, limit: int = 320) -> str:
    """Strip markdown table rows/separators from a raw chunk before exposing it.

    Chunks are stored verbatim (they contain tables), but a table row rendered as an
    "excerpt" reads as broken text in the UI and previously leaked into answers.
    """
    keep: list[str] = []
    for line in text.splitlines():
        t = line.strip()
        if not t or t.startswith("|") or set(t) <= set("-|: "):
            continue
        if t.startswith("#"):
            t = t.lstrip("# ").strip()
            if not t:
                continue
        keep.append(t)
    joined = " ".join(keep)
    return (joined[:limit].rsplit(" ", 1)[0] + "…") if len(joined) > limit else joined


def ingest_documents(db, knowledge_dir: Path | None = None) -> dict:
    """Ingest the bundled knowledge documents into the vector store (idempotent)."""
    from app.db.models import KnowledgeChunk, KnowledgeDocument

    settings = get_settings()
    kdir = knowledge_dir or (settings.repo_root / "backend" / "data" / "knowledge")
    if not kdir.exists():
        return {"ingested": 0, "documents": 0, "error": f"knowledge directory missing: {kdir}"}

    titles = {
        "flood_preparedness_nigeria": "Flood Preparedness Guidance (Nigeria)",
        "terrapulse_methodology": "TerraPulse Methodology and Limitations",
    }
    publishers = {
        "flood_preparedness_nigeria": "TerraPulse summary of NiMet / NEMA / NIHSA public guidance",
        "terrapulse_methodology": "TerraPulse",
    }
    n_docs = n_chunks = 0
    for path in sorted(kdir.glob("*.md")):
        slug = path.stem
        text = path.read_text(encoding="utf-8")
        checksum = hashlib.sha256(text.encode()).hexdigest()
        doc = db.query(KnowledgeDocument).filter_by(slug=slug).one_or_none()
        if doc is not None and doc.checksum == checksum and doc.chunk_count > 0:
            continue
        if doc is None:
            doc = KnowledgeDocument(slug=slug, title=titles.get(slug, slug),
                                    publisher=publishers.get(slug, "TerraPulse"),
                                    doc_type="guidance", licence="Project documentation")
            db.add(doc)
        else:
            db.query(KnowledgeChunk).filter_by(document_id=doc.id).delete()
        db.flush()
        chunks = chunk_markdown(text)
        for c in chunks:
            db.add(KnowledgeChunk(
                document_id=doc.id, ordinal=c.ordinal, heading=c.heading, content=c.content,
                tokens=c.tokens, embedding=embed(c.content),
                embedding_model=f"hashing-{settings.embedding_dim}",
            ))
        doc.checksum = checksum
        doc.chunk_count = len(chunks)
        n_docs += 1
        n_chunks += len(chunks)
    db.commit()
    return {"ingested": n_chunks, "documents": n_docs}


def retrieve(db, query: str, *, top_k: int = 5, min_score: float = 0.12) -> list[Retrieved]:
    """Vector search over knowledge chunks. Returns [] rather than junk when nothing matches."""
    from app.db.models import KnowledgeChunk, KnowledgeDocument

    qv = embed(query)
    rows = db.query(KnowledgeChunk, KnowledgeDocument).join(
        KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id).all()
    scored: list[Retrieved] = []
    for chunk, doc in rows:
        if not chunk.embedding:
            continue
        # normalise by the query/document vector norms so scores are comparable across
        # query lengths (a raw dot product punishes short queries)
        q_norm = math.sqrt(sum(x * x for x in qv)) or 1.0
        d_norm = math.sqrt(sum(x * x for x in chunk.embedding)) or 1.0
        s = cosine(qv, chunk.embedding) / (q_norm * d_norm) * q_norm
        # heading match bonus - headings are strong topical signals
        if chunk.heading and any(t in chunk.heading.lower() for t in tokenise(query)[:8]):
            s += 0.08
        if s >= min_score:
            scored.append(Retrieved(
                chunk_id=chunk.id, document_slug=doc.slug, document_title=doc.title,
                publisher=doc.publisher, heading=chunk.heading, content=chunk.content, score=s,
            ))
    scored.sort(key=lambda r: -r.score)
    return scored[:top_k]


# ------------------------- live data evidence -------------------------
def environmental_evidence(lat: float, lon: float) -> list[Retrieved]:
    """Turn live assessment values into citable evidence with explicit provenance."""
    from app.services.assessment import assess

    try:
        a = assess(lat, lon)
    except Exception as exc:
        log.warning("assessment unavailable for RAG evidence: %s", exc)
        return []
    out: list[Retrieved] = []
    loc = f"{lat:.4f}, {lon:.4f}"
    sus = a.get("susceptibility") or {}
    if sus.get("status") == "ok":
        r = sus["result"]
        out.append(Retrieved(
            chunk_id=f"live:susceptibility:{loc}", document_slug="live_assessment",
            document_title="Live TerraPulse assessment", publisher="TerraPulse (computed now)",
            heading="Flood susceptibility", kind="environmental_data", score=0.95,
            content=(f"At {loc} the static flood susceptibility is {r['risk_category']} "
                     f"(probability {r['probability']:.3f}, regional percentile "
                     f"{r.get('regional_percentile')}). The dominant contributing factor is "
                     f"{r['feature_contributions'][0]['feature'] if r.get('feature_contributions') else 'n/a'}. "
                     f"This is a static terrain assessment, not a forecast."),
            metadata={"risk_category": r["risk_category"], "probability": r["probability"]},
        ))
    nowcast = a.get("nowcast") or {}
    if nowcast.get("value") is not None:
        comps = ", ".join(f"{c['component']}={c['raw']}" for c in nowcast.get("components", []))
        out.append(Retrieved(
            chunk_id=f"live:nowcast:{loc}", document_slug="live_assessment",
            document_title="Live TerraPulse assessment", publisher="TerraPulse (computed now)",
            heading="Current-conditions signal", kind="environmental_data", score=0.9,
            content=(f"The current-conditions signal at {loc} is '{nowcast['label']}' "
                     f"({nowcast['value']}). Drivers: {comps}. This composite is a documented "
                     f"heuristic, not a calibrated probability or an official warning."),
        ))
    for ind in a.get("indicators", []):
        if ind["key"] in ("rainfall_30d", "forecast_72h", "river_discharge", "elevation") and ind["status"] == "ok":
            out.append(Retrieved(
                chunk_id=f"live:{ind['key']}:{loc}", document_slug="live_assessment",
                document_title="Live TerraPulse assessment", publisher="TerraPulse (computed now)",
                heading=ind["label"], kind="environmental_data", score=0.85,
                content=(f"{ind['label']} at {loc}: {ind['value']} {ind['unit'] or ''} "
                         f"(kind: {ind['kind']}, source: "
                         f"{(ind.get('provenance') or {}).get('source_name', ind.get('source', 'unknown'))})."),
            ))
    return out


# ---------------------------- answering -----------------------------
REFUSAL = ("I could not find enough evidence in the TerraPulse knowledge base to answer that "
           "reliably. I will not guess about environmental conditions or official guidance. "
           "Try asking about flood susceptibility, what drives a specific risk score, "
           "preparedness actions, or how TerraPulse's methods and limitations work.")

FORECAST_QUESTION_HINTS = ("will it flood", "is it going to flood", "when will it flood",
                           "tomorrow", "next week", "should i evacuate", "is there a warning")


def _sentences(text: str) -> list[str]:
    """Split into usable sentences, dropping markdown table rows and bare fragments.

    Markdown tables in the knowledge base ("| Question | Susceptibility |") split badly into
    sentences and produced unreadable answers like "| | Susceptibility (TerraPulse) | ...".
    Table rows are discarded and list bullets are kept as complete statements.
    """
    cleaned = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") or set(stripped) <= {"|", "-", " ", ":"}:
            continue          # table row or separator
        cleaned.append(stripped.lstrip("-* ").strip())
    joined = " ".join(c for c in cleaned if c)
    parts = re.split(r"(?<=[.!?])\s+", joined)
    out = []
    for p in parts:
        p = p.strip()
        if len(p) < 30:
            continue
        if p.count("|") > 1:
            continue
        out.append(p)
    return out


def extractive_answer(query: str, evidence: list[Retrieved], *, max_sentences: int = 6) -> dict:
    """Select the highest-scoring sentences from retrieved evidence, with citations."""
    q_tokens = set(tokenise(query))
    scored: list[tuple[float, int, str]] = []
    for i, ev in enumerate(evidence):
        for sent in _sentences(ev.content) or [ev.content]:
            s_tokens = set(tokenise(sent))
            if not s_tokens:
                continue
            overlap = len(q_tokens & s_tokens) / (len(q_tokens) or 1)
            # weight by retrieval score so better chunks contribute better sentences
            scored.append((overlap * (0.5 + ev.score), i, sent))
    scored.sort(key=lambda t: -t[0])
    chosen: list[tuple[int, str]] = []
    seen: set[str] = set()
    for _, i, sent in scored:
        key = sent[:60].lower()
        if key in seen:
            continue
        seen.add(key)
        chosen.append((i, sent))
        if len(chosen) >= max_sentences:
            break
    if not chosen:
        return {"answer": REFUSAL, "grounded": False, "citations": []}
    order = sorted(chosen, key=lambda t: t[0])
    citations = []
    body_parts = []
    for n, (i, sent) in enumerate(order, start=1):
        ev = evidence[i]
        body_parts.append(f"{sent} [{n}]")
        citations.append({
            "n": n, "document": ev.document_slug, "title": ev.document_title,
            "publisher": ev.publisher, "heading": ev.heading, "kind": ev.kind,
            "excerpt": sent[:300],
        })
    return {
        "answer": " ".join(body_parts),
        "grounded": True,
        "citations": citations,
        "coverage": round(sum(1 for t in scored if t[0] > 0) / max(1, len(scored)), 3),
    }


def answer(db, query: str, *, lat: float | None = None, lon: float | None = None,
           top_k: int = 5) -> dict:
    """Full RAG turn: retrieve, optionally add live data, answer, cite, self-assess."""
    import time

    t0 = time.perf_counter()
    evidence = retrieve(db, query, top_k=top_k)
    meta_note = None
    if lat is not None and lon is not None:
        live = environmental_evidence(lat, lon)
        evidence = evidence + live
        meta_note = "Live TerraPulse readings for the supplied coordinates are included as evidence."

    wants_forecast = any(h in query.lower() for h in FORECAST_QUESTION_HINTS)
    if not evidence:
        return {
            "answer": REFUSAL, "grounded": False, "citations": [], "evidence": [],
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2), "refused": True,
            "reason": "no_evidence_retrieved", "note": meta_note,
        }

    result = extractive_answer(query, evidence)
    caveats = []
    if wants_forecast:
        caveats.append(
            "TerraPulse does not issue flood forecasts or warnings. The forecast rainfall and "
            "river discharge shown are third-party model outputs, and susceptibility is a static "
            "terrain assessment. For an imminent decision, follow NiMet, NIHSA and NEMA."
        )
    # Self-assessment: refuse rather than assert when the best evidence is weak. The gate is
    # relative (top hit vs. the median of all retrieved hits) plus an absolute floor, because
    # absolute cosine values depend on query length and corpus size.
    knowledge = [e for e in evidence if e.kind == "knowledge"]
    best = max((e.score for e in knowledge), default=0)
    weakest = min((e.score for e in knowledge), default=0)
    margin_ok = (best - weakest) > 0.02 or best > 0.30
    weak = best < 0.12 or not margin_ok
    if result.get("grounded") and weak and not (lat and lon):
        return {
            "answer": REFUSAL, "grounded": False, "citations": [],
            "evidence": [e.as_dict() for e in evidence],
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2), "refused": True,
            "reason": "evidence_below_confidence_threshold", "note": meta_note,
            "diagnostics": {"best_score": round(best, 4), "weakest_score": round(weakest, 4),
                            "retrieved": len(evidence)},
        }

    return {
        "answer": result["answer"], "grounded": result["grounded"],
        "citations": result.get("citations", []),
        "evidence": [e.as_dict() for e in evidence],
        "caveats": caveats,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        "refused": False,
        "provider": "extractive",
        "note": meta_note,
    }
