"""PDF environmental report generation (ReportLab)."""
from __future__ import annotations

import hashlib
import io
from datetime import datetime, timezone
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

BRAND = {
    "forest": colors.HexColor("#102A27"),
    "jade": colors.HexColor("#20B89A"),
    "amber": colors.HexColor("#E6B84A"),
    "coral": colors.HexColor("#E66B4E"),
    "offwhite": colors.HexColor("#F5F3EA"),
    "charcoal": colors.HexColor("#18211F"),
}

CATEGORY_COLOURS = {
    "Very Low": colors.HexColor("#20B89A"), "Low": colors.HexColor("#7FB86A"),
    "Moderate": colors.HexColor("#E6B84A"), "High": colors.HexColor("#E08A3C"),
    "Very High": colors.HexColor("#E66B4E"),
}


def _styles():
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("tpTitle", parent=ss["Title"], fontName="Helvetica-Bold",
                                fontSize=22, textColor=BRAND["forest"], spaceAfter=4, alignment=0),
        "sub": ParagraphStyle("tpSub", parent=ss["Normal"], fontSize=10,
                              textColor=colors.HexColor("#5A6B66"), spaceAfter=14),
        "h2": ParagraphStyle("tpH2", parent=ss["Heading2"], fontName="Helvetica-Bold",
                             fontSize=13, textColor=BRAND["forest"], spaceBefore=14, spaceAfter=6),
        "body": ParagraphStyle("tpBody", parent=ss["Normal"], fontSize=9.5, leading=14,
                               textColor=BRAND["charcoal"]),
        "small": ParagraphStyle("tpSmall", parent=ss["Normal"], fontSize=8, leading=11,
                                textColor=colors.HexColor("#5A6B66")),
        "big": ParagraphStyle("tpBig", parent=ss["Normal"], fontName="Helvetica-Bold",
                              fontSize=18, textColor=colors.white),
    }


def _kv_table(rows: list[tuple[str, str]], width: float) -> Table:
    data = [[Paragraph(f"<b>{k}</b>", _styles()["small"]), Paragraph(str(v), _styles()["small"])]
            for k, v in rows]
    t = Table(data, colWidths=[width * 0.36, width * 0.64])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -2), 0.4, colors.HexColor("#D8DDD9")),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def build_location_report(assessment: dict, *, location_name: str | None = None,
                          generated_by: str | None = None) -> tuple[bytes, dict]:
    """Render a PDF from an /assess payload. Returns (pdf_bytes, metadata)."""
    st = _styles()
    lat = assessment["location"]["latitude"]
    lon = assessment["location"]["longitude"]
    sus = assessment.get("susceptibility") or {}
    sus_res = sus.get("result") if sus.get("status") == "ok" else None
    category = sus_res["risk_category"] if sus_res else "Unavailable"

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            title="TerraPulse Environmental Report",
                            author="TerraPulse", subject="Location environmental assessment")
    W = A4[0] - 36 * mm
    story: list = []

    story.append(Paragraph("TERRAPULSE", st["title"]))
    story.append(Paragraph("Environmental Assessment Report · Understand Earth. Anticipate Change. Protect Tomorrow.",
                           st["sub"]))

    # header band
    band = Table([[Paragraph(f"<font size=9>LOCATION</font><br/><b>{location_name or f'{lat:.4f}, {lon:.4f}'}</b>",
                             st["body"] if not location_name else st["body"]),
                   Paragraph(f"<font size=9>FLOOD SUSCEPTIBILITY</font><br/><b>{category}</b>", st["body"])]],
                 colWidths=[W * 0.6, W * 0.4])
    band.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BRAND["offwhite"]),
        ("BOX", (0, 0), (-1, -1), 0.8, BRAND["jade"]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(band)
    story.append(Spacer(1, 8))

    generated_at = datetime.now(timezone.utc)
    story.append(Paragraph(
        f"Generated {generated_at.strftime('%d %B %Y at %H:%M UTC')}"
        + (f" for {generated_by}" if generated_by else "")
        + f" · assessment computed {assessment.get('assessed_at', '')[:19]} UTC"
        + f" · data mode: {assessment.get('data_mode', 'unknown')}", st["small"]))

    if cat_colour := CATEGORY_COLOURS.get(category):
        story.append(Spacer(1, 10))
        cat_box = Table([[Paragraph(f"{category} static flood susceptibility", st["big"])]],
                        colWidths=[W])
        cat_box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), cat_colour),
            ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ]))
        story.append(cat_box)

    # Section: assessment summary
    story.append(Paragraph("1. Assessment summary", st["h2"]))
    if sus_res:
        story.append(Paragraph(
            f"The static flood susceptibility at this location is <b>{category}</b> "
            f"(model probability {sus_res['probability']:.3f}; regional percentile "
            f"{sus_res.get('regional_percentile')}). This describes terrain predisposition to "
            f"standing water and is <b>not a flood forecast</b>.", st["body"]))
        story.append(Spacer(1, 6))
        story.append(_kv_table([
            ("Risk category", category),
            ("Model probability", f"{sus_res['probability']:.3f}"),
            ("Regional percentile", str(sus_res.get("regional_percentile"))),
            ("Model", sus_res.get("model_id", "n/a")),
            ("Operating threshold", f"{sus_res.get('threshold')}"),
            ("Category meaning", sus_res.get("category_meaning") or ""),
        ], W))
        if sus_res.get("feature_contributions"):
            story.append(Paragraph("Dominant contributing factors", st["h2"]))
            rows = [(c["feature"],
                     f"value {c['value']:.2f} · reference median {c['reference_median']:.2f} · "
                     f"contribution {c['contribution']:+.4f}")
                    for c in sus_res["feature_contributions"][:6]]
            story.append(_kv_table(rows, W))
    else:
        story.append(Paragraph(
            "The susceptibility model was unavailable when this report was generated. "
            "No substitute value has been inserted.", st["body"]))

    # Section: current conditions
    story.append(Paragraph("2. Current environmental indicators", st["h2"]))
    rows = []
    for ind in assessment.get("indicators", []):
        if ind["status"] == "ok":
            rows.append((ind["label"],
                         f"{ind['value']} {ind['unit'] or ''} · <i>{ind['kind']}</i> · "
                         f"{(ind.get('provenance') or {}).get('source_name', ind.get('source', 'unknown'))}"))
        else:
            rows.append((ind["label"], f"<b>UNAVAILABLE</b> · {ind.get('error', '')[:110]}"))
    story.append(_kv_table(rows, W))

    nw = assessment.get("nowcast") or {}
    if nw.get("value") is not None:
        story.append(Paragraph("3. Current-conditions signal", st["h2"]))
        story.append(Paragraph(
            f"Composite signal: <b>{nw['label']}</b> ({nw['value']}). {nw.get('guidance', '')}", st["body"]))
        if nw.get("components"):
            story.append(Spacer(1, 4))
            story.append(_kv_table([(c["component"], f"raw {c['raw']} · normalised {c['normalised']} · "
                                                     f"weight {c['weight']}") for c in nw["components"]], W))

    # Section: data quality
    dq = assessment.get("data_quality") or {}
    story.append(Paragraph("4. Data quality and provenance", st["h2"]))
    story.append(Paragraph(
        f"{dq.get('indicators_ok', 0)} indicators available, {dq.get('indicators_unavailable', 0)} "
        f"unavailable, {dq.get('indicators_degraded', 0)} degraded.", st["body"]))
    if dq.get("unavailable"):
        story.append(Spacer(1, 4))
        story.append(_kv_table([(u["key"], u.get("error", "")[:160]) for u in dq["unavailable"]], W))
    prov_rows = []
    seen = set()
    for ind in assessment.get("indicators", []):
        p = ind["provenance"]
        if p["source_id"] in seen:
            continue
        seen.add(p["source_id"])
        prov_rows.append((p["source_name"], f"{p['licence']}<br/>{p['attribution'][:150]}"))
    if prov_rows:
        story.append(Spacer(1, 6))
        story.append(_kv_table(prov_rows, W))

    # Section: limitations & next steps
    story.append(Paragraph("5. Limitations", st["h2"]))
    for note in [
        assessment.get("disclaimer", ""),
        "Susceptibility describes terrain, not weather. It cannot tell you whether it will rain.",
        "Copernicus DEM is a surface model (includes buildings and vegetation), not bare earth.",
        "Rainfall history is ERA5 reanalysis at ~9 km, not a rain-gauge observation.",
        "River discharge is GloFAS large-river output and does not represent street-level flooding.",
        "SoilGrids has real coverage gaps in the Niger Delta; gaps are reported, never imputed.",
    ]:
        if note:
            story.append(Paragraph(f"• {note}", st["small"]))
            story.append(Spacer(1, 2))

    story.append(Paragraph("6. Recommended next steps", st["h2"]))
    steps = [
        "Check current NiMet forecasts and any NIHSA or NEMA advisory for your area.",
        "Inspect and clear drains, culverts and channels on or near the property.",
        "Identify and confirm a safe route to higher ground.",
        "Move documents, electronics and valuables above expected water levels before the wet season.",
        "For a farm or business, record assets and consider insurance against flood damage.",
    ]
    for i, s in enumerate(steps, 1):
        story.append(Paragraph(f"{i}. {s}", st["body"]))
        story.append(Spacer(1, 2))

    def _footer(canvas, doc_):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#D8DDD9"))
        canvas.line(18 * mm, 14 * mm, A4[0] - 18 * mm, 14 * mm)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#5A6B66"))
        canvas.drawString(18 * mm, 10 * mm,
                          "TerraPulse · decision support only · not an official emergency authority")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    pdf = buf.getvalue()
    meta = {
        "bytes": len(pdf), "checksum": hashlib.sha256(pdf).hexdigest(),
        "pages_estimate": max(1, len(pdf) // 3000),
        "generated_at": generated_at.isoformat(),
        "location": {"latitude": lat, "longitude": lon},
        "risk_category": category,
    }
    return pdf, meta
