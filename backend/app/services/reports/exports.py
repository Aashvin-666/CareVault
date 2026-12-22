import csv
import io
import json
from datetime import datetime, timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from app.core.config import DISCLAIMER

def csv_safe(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s

def to_csv(columns: list[str], rows: list[dict], title: str) -> bytes:
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow([csv_safe(f"# {title}"), csv_safe(f"# Generated {datetime.now(timezone.utc).isoformat()}")])
    wr.writerow([csv_safe(f"# {DISCLAIMER}")])
    wr.writerow(columns)
    for r in rows:
        wr.writerow([csv_safe(r.get(c)) for c in columns])
    return buf.getvalue().encode("utf-8-sig")

def to_json(title: str, payload: dict) -> bytes:
    return json.dumps({"title": title, "generated_utc": datetime.now(timezone.utc).isoformat(),
                       "disclaimer": DISCLAIMER, **payload}, indent=2, ensure_ascii=False).encode("utf-8")

def _ascii(s) -> str:
    return ("" if s is None else str(s)).encode("latin-1", "replace").decode("latin-1")

def to_pdf(title: str, sections: list[dict]) -> bytes:
    """sections: {heading, paragraphs?: [str], table?: {columns, rows}}. Core fonts only (Latin text)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=title, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=48)
    st = getSampleStyleSheet()
    small = st["BodyText"].clone("small", fontSize=8, leading=10)
    el = [Paragraph(_ascii(title), st["Title"]),
          Paragraph(_ascii(f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"), small), Spacer(1, 8)]
    for s in sections:
        el.append(Paragraph(_ascii(s["heading"]), st["Heading2"]))
        for p in s.get("paragraphs", []):
            el.append(Paragraph(_ascii(p).replace("&", "&amp;").replace("<", "&lt;"), st["BodyText"]))
        if s.get("table") and s["table"]["rows"]:
            cols = s["table"]["columns"]
            data = [[Paragraph(_ascii(c), small) for c in cols]] + [[Paragraph(_ascii(r.get(c)).replace("&", "&amp;").replace("<", "&lt;"), small) for c in cols] for r in s["table"]["rows"]]
            t = Table(data, repeatRows=1)
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#d9efec")), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            el.append(t)
        elif s.get("table"):
            el.append(Paragraph("No confirmed entries.", st["BodyText"]))
        el.append(Spacer(1, 8))
    el.append(Spacer(1, 12))
    el.append(Paragraph(_ascii("<b>Disclaimer:</b> " + DISCLAIMER), small))
    doc.build(el)
    return buf.getvalue()
