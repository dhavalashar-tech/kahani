"""Kahani sentiment service.

Run:  uvicorn api:app --reload
Docs: http://localhost:8000/docs     Demo UI: http://localhost:8000/
"""

from __future__ import annotations

import csv
import io
import os
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse

from kahani.engine import analyze
from kahani.report import BrandReport, ReportRequest, build_report
from kahani.report_render import to_html, to_markdown
from kahani.schema import AnalyzeRequest, AnalyzeResponse, Mention

MAX_MENTIONS = int(os.getenv("KAHANI_MAX_MENTIONS", "500"))
HERE = Path(__file__).parent

app = FastAPI(title="Kahani by Ping: Sentiment", version="0.1.0")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(HERE / "static" / "index.html")


@app.get("/health")
def health():
    return {
        "ok": True,
        "default_provider": os.getenv("KAHANI_PROVIDER", "claude"),
        "claude_key": bool(os.getenv("ANTHROPIC_API_KEY")),
        "gemini_key": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
    }


@app.post("/v1/sentiment/analyze", response_model=AnalyzeResponse)
def analyze_json(req: AnalyzeRequest):
    if not req.mentions:
        raise HTTPException(400, "mentions is empty")
    if len(req.mentions) > MAX_MENTIONS:
        raise HTTPException(413, f"at most {MAX_MENTIONS} mentions per request")
    return analyze(req)


@app.post("/v1/sentiment/analyze-csv", response_model=AnalyzeResponse)
async def analyze_csv(
    brand: str = Form(...),
    file: UploadFile = File(..., description="CSV with a 'text' column; optional id, source"),
    brand_context: str | None = Form(None),
    provider: str | None = Form(None),
):
    raw = (await file.read()).decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(raw)))
    if not rows or "text" not in rows[0]:
        raise HTTPException(400, "CSV needs a 'text' column")
    mentions = [
        Mention(id=r.get("id") or str(i + 1), text=r["text"], source=r.get("source") or None)
        for i, r in enumerate(rows)
        if (r.get("text") or "").strip()
    ][:MAX_MENTIONS]
    return analyze(AnalyzeRequest(brand=brand, brand_context=brand_context,
                                  mentions=mentions, provider=provider))


@app.post("/v1/report", response_model=BrandReport,
          responses={200: {"content": {"text/html": {}, "text/markdown": {}}}})
def brand_report(req: ReportRequest, format: str = "json"):
    """One brand name in, one pitch-ready report out (format: json, html or md)."""
    if not req.brand.strip():
        raise HTTPException(400, "brand is empty")
    report = build_report(req)
    if format == "html":
        return HTMLResponse(to_html(report))
    if format == "md":
        return PlainTextResponse(to_markdown(report), media_type="text/markdown")
    return report
