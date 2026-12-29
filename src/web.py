"""
FastAPI interface: one same-origin page and a small JSON API.

Thin by design: request validation, local-only guards, error mapping and
security headers.  All conversation logic stays in AssistantService.

Guards: loopback Host only (DNS rebinding), same-origin Origin on writes
(cross-site requests), JSON-only writes, closed request models, no API docs,
strict Content-Security-Policy, no-store on API responses.  There is no
submission route: handoff edits stay in the browser.
"""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, create_model

from src.extraction import ExtractionError
from src.service import (
    AssistantService,
    MessageRejected,
    SessionBusy,
    SessionNotFound,
    TurnLimitReached,
)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)

SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}

EXTRACTION_MESSAGES = {
    "timeout": "The language model did not respond in time.",
    "connection": "The server could not reach the language model provider.",
    "rate_limited": "The model provider is limiting requests. Wait a moment and try again.",
    "authentication": "The model provider rejected the server's credentials. "
                      "Ask the operator to check the live configuration.",
    "provider_error": "The model provider returned an error.",
    "refusal": "The language model declined to interpret this message. Try rephrasing it.",
    "truncated": "The language model's answer was incomplete, so it was discarded.",
    "invalid_output": "The language model returned a result that failed validation, "
                      "so it was discarded.",
    "unscripted": "Offline demo mode recognises only the scripted example messages. "
                  "Choose one from the demo script, or start the server in live mode.",
}

UNCHANGED = "  Nothing in the conversation was changed."


def _error(status: int, kind: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"kind": kind, "message": message}})


class PortalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(min_length=1, max_length=128)
    action: Literal["status", "continue", "disconnect"]


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    replace: str | None = Field(default=None, max_length=128)


def create_app(service: AssistantService, *, port: int) -> FastAPI:
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    allowed_origins = {f"http://{host}" for host in allowed_hosts}

    turn_request = create_model(
        "TurnRequest",
        __config__=ConfigDict(extra="forbid"),
        session_id=(str, Field(min_length=1, max_length=128)),
        message=(str, Field(min_length=1, max_length=service.max_message_chars)),
    )

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            service.close()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.headers.get("host", "") not in allowed_hosts:
            response = _error(400, "invalid_host", "Requests must address the local server.")
        elif request.method not in ("GET", "HEAD") and (
            request.headers.get("origin") not in allowed_origins
        ):
            response = _error(403, "invalid_origin", "Cross-origin requests are not allowed.")
        elif request.method not in ("GET", "HEAD") and (
            request.headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/json"
        ):
            response = _error(415, "unsupported_media_type", "Send JSON.")
        else:
            response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers[name] = value
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        # Do not echo the submitted body back.
        return _error(422, "invalid_request",
                      "The request was not accepted.  Messages are limited to "
                      f"{service.max_message_chars} characters.")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html", media_type="text/html")

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    @app.get("/api/status")
    def status() -> dict:
        return service.status()

    @app.post("/api/session")
    def new_session(body: SessionRequest) -> dict:
        return {"session_id": service.new_session(replace=body.replace)}

    @app.post("/api/portal")
    def portal(body: PortalRequest):
        try:
            return {"state": service.portal_action(body.session_id, body.action)}
        except SessionNotFound:
            return _error(404, "session_not_found", "Start a new conversation.")

    @app.post("/api/turn")
    def turn(body: turn_request):  # type: ignore[valid-type]
        try:
            return service.handle_turn(body.session_id, body.message)
        except ExtractionError as error:
            message = EXTRACTION_MESSAGES.get(error.kind, "The message could not be interpreted.")
            status_code = 422 if error.kind == "unscripted" else 502
            return _error(status_code, error.kind, message + UNCHANGED)
        except SessionNotFound:
            return _error(404, "session_not_found",
                          "This conversation has expired or was replaced.  Start a new conversation.")
        except SessionBusy:
            return _error(409, "session_busy", "The previous message is still being processed.")
        except TurnLimitReached:
            return _error(429, "turn_limit",
                          "This conversation reached its message limit.  Start a new conversation.")
        except MessageRejected:
            return _error(422, "invalid_message", "Enter a message within the length limit.")

    return app
