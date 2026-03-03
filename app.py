"""Native English Expression Tool — FastAPI application."""

import time
from collections import defaultdict
from dataclasses import asdict
from enum import Enum
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware

from engine import analyze_text, apply_fixes, llm_rewrite

load_dotenv()

MAX_TEXT_LENGTH = 50_000  # ~10k words max
MAX_SENTENCE_LENGTH = 2_000

app = FastAPI(title="Native English Expression Tool", version="0.1.0")

# --- CORS: only allow localhost origins ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:3000",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


# --- Security headers middleware ---
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response


app.add_middleware(SecurityHeadersMiddleware)


# --- Rate limiter for LLM endpoint ---
class RateLimiter:
    """Simple in-memory rate limiter: max N requests per window per IP."""

    def __init__(self, max_requests: int = 10, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)

    def is_allowed(self, key: str) -> bool:
        now = time.time()
        hits = self._hits[key]
        # Prune old entries
        self._hits[key] = [t for t in hits if now - t < self.window]
        if len(self._hits[key]) >= self.max_requests:
            return False
        self._hits[key].append(now)
        return True


_llm_limiter = RateLimiter(max_requests=10, window_seconds=60)

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


# --- Request models with validation ---
class AnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_TEXT_LENGTH)
    formality: Literal["casual", "formal", "auto"] = "casual"


class FixAllRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_TEXT_LENGTH)
    formality: Literal["casual", "formal", "auto"] = "casual"


class LLMRewriteRequest(BaseModel):
    sentence: str = Field(..., min_length=1, max_length=MAX_SENTENCE_LENGTH)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """Serve the web UI."""
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/api/analyze")
async def api_analyze(req: AnalyzeRequest):
    """Analyze text and return all issues + summary + score."""
    result = analyze_text(req.text, formality=req.formality)
    return {
        "issues": [asdict(i) for i in result.issues],
        "warnings": [asdict(w) for w in result.warnings],
        "summary": asdict(result.summary),
    }


@app.post("/api/fix-all")
async def api_fix_all(req: FixAllRequest):
    """Apply all suggested fixes and return the modified text."""
    result = analyze_text(req.text, formality=req.formality)
    fixed = apply_fixes(req.text, result.issues)
    return {"original": req.text, "fixed": fixed}


@app.post("/api/llm-rewrite")
async def api_llm_rewrite(req: LLMRewriteRequest, request: Request):
    """Rewrite a single sentence using DeepSeek API. Rate-limited: 10 req/min per IP."""
    client_ip = request.client.host if request.client else "unknown"
    if not _llm_limiter.is_allowed(client_ip):
        return JSONResponse(
            status_code=429,
            content={"error": "Rate limit exceeded. Try again in a minute."},
        )
    rewritten = await llm_rewrite(req.sentence)
    return {"original": req.sentence, "rewritten": rewritten}
