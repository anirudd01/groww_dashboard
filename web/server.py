"""The data server behind pulse_dashboard.html.

    python -m web.server                  # http://127.0.0.1:8600
    python -m web.server --port 8700      # another port
    python -m web.server --host 0.0.0.0   # reachable from other machines (see PULSE_PUBLIC_MODE)

What it serves:

    /, /<page address>            pulse_dashboard.html (the browser picks the page from the address)
    /web/css, /web/js             the stylesheet and scripts
    /vendor/plotly.min.js         Plotly's own bundle, from the installed plotly package (no CDN)
    GET  /api/nav                 the navbar: sections and pages
    POST /api/page/<address>      one page as JSON blocks, for the control values in the body
    GET  /api/download/<address>  one of a page's download files

It is built on Starlette and uvicorn, which Streamlit already installs, so there is nothing new to
install. Visualisation only: no page places an order.
"""

import argparse
import json
import logging
import os
import secrets
import sys
import threading
from collections import OrderedDict
from contextlib import asynccontextmanager

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The market code reads data/market.db relative to the repo root, and imports `market`, `ui`, `apps`.
os.chdir(ROOT)
sys.path.insert(0, ROOT)

try:
    from dotenv import load_dotenv

    load_dotenv(override=True)
except ImportError:  # pragma: no cover - mirrors the dashboards
    pass

import plotly
import uvicorn
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from utils.public_mode import is_public
from web import pages
from web.builder import Page, Stop, jsonable
from web.pages import sectors

logging.basicConfig(
    level=os.getenv("PULSE_LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
)
logger = logging.getLogger("pulse.web")

HTML_PATH = os.path.join(ROOT, "pulse_dashboard.html")
PLOTLY_JS = os.path.join(os.path.dirname(plotly.__file__), "package_data", "plotly.min.js")
SESSION_COOKIE = "pulse_sid"
MAX_SESSIONS = 500
DEFAULT_PORT = 8600

# -- sessions ------------------------------------------------------------------
# What Streamlit keeps in st.session_state and a control cannot carry: the API explorer's last
# reply and the Kite login page's "unlocked" flag. In memory only, one small dict per browser.

_sessions: OrderedDict[str, dict] = OrderedDict()
_sessions_lock = threading.Lock()


def _session(request: Request) -> tuple[str, dict, bool]:
    """``(id, state, is_new)`` for this browser."""
    sid = request.cookies.get(SESSION_COOKIE, "")
    with _sessions_lock:
        if sid in _sessions:
            _sessions.move_to_end(sid)
            return sid, _sessions[sid], False
        sid = secrets.token_urlsafe(32)
        _sessions[sid] = {}
        while len(_sessions) > MAX_SESSIONS:
            _sessions.popitem(last=False)
        return sid, _sessions[sid], True


def _with_cookie(response: Response, request: Request, sid: str, is_new: bool) -> Response:
    if is_new:
        response.set_cookie(SESSION_COOKIE, sid, httponly=True, samesite="lax",
                            secure=request.url.scheme == "https")
    return response


# -- pages ---------------------------------------------------------------------


def run_page(spec: pages.PageSpec, params: dict, action: str | None, session: dict,
             download: str | None = None) -> Page:
    """Run one page function. A failure becomes an error on the page, as Streamlit shows it."""
    page = Page(params, action, session, download)
    try:
        spec.render(page)
    except Stop:
        pass
    except Exception as exc:
        logger.exception("Page %s failed", spec.slug)
        page.error(f"This page hit an error: {type(exc).__name__}: {exc}")
    return page


def _json(payload: dict) -> Response:
    try:
        body = json.dumps(payload, allow_nan=False, default=str)
    except ValueError:  # a NaN slipped through somewhere
        body = json.dumps(jsonable(payload), allow_nan=False, default=str)
    return Response(body, media_type="application/json", headers={"Cache-Control": "no-store"})


async def api_nav(request: Request) -> Response:
    sections = [
        {"label": label, "pages": [{"slug": s.slug, "label": s.label, "title": s.title, "shared": s.shared}
                                   for s in links]}
        for label, links in pages.nav_spec()
    ]
    hidden = [{"slug": s.slug, "label": s.label, "title": s.title, "shared": s.shared}
              for s in pages.hidden_pages()]
    return _json({"sections": sections, "hidden": hidden, "default": pages.DEFAULT_SLUG, "public": is_public()})


async def api_page(request: Request) -> Response:
    # JSON only: a form on another website cannot send this content type without the browser
    # asking this server first, so no other site can press a page's buttons for the user.
    if "application/json" not in request.headers.get("content-type", ""):
        return JSONResponse({"error": "Send JSON."}, status_code=415)
    spec = pages.all_pages().get(request.path_params["slug"])
    if spec is None:
        return JSONResponse({"error": "No such page."}, status_code=404)
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "The body is not valid JSON."}, status_code=400)
    params = body.get("params") if isinstance(body, dict) else None
    action = body.get("action") if isinstance(body, dict) else None
    sid, session, is_new = _session(request)
    page = await run_in_threadpool(run_page, spec, params if isinstance(params, dict) else {},
                                   action if isinstance(action, str) else None, session)
    payload = page.to_json()
    payload.update({"slug": spec.slug, "title": spec.title})
    return _with_cookie(_json(payload), request, sid, is_new)


async def api_download(request: Request) -> Response:
    spec = pages.all_pages().get(request.path_params["slug"])
    name = request.query_params.get("name", "")
    if spec is None or not name:
        return JSONResponse({"error": "No such download."}, status_code=404)
    try:
        params = json.loads(request.query_params.get("params", "{}"))
    except ValueError:
        params = {}
    sid, session, is_new = _session(request)
    page = await run_in_threadpool(run_page, spec, params if isinstance(params, dict) else {}, None,
                                   session, name)
    if page.download_result is None:
        return JSONResponse({"error": "That file is not available for these settings."}, status_code=404)
    filename, mime, content = page.download_result
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in filename)
    response = Response(content, media_type=mime,
                        headers={"Content-Disposition": f'attachment; filename="{safe}"',
                                 "Cache-Control": "no-store"})
    return _with_cookie(response, request, sid, is_new)


async def index(request: Request) -> Response:
    """The one HTML file, for the root and for every page address."""
    return FileResponse(HTML_PATH, headers={"Cache-Control": "no-cache"})


async def plotly_js(request: Request) -> Response:
    return FileResponse(PLOTLY_JS, media_type="text/javascript",
                        headers={"Cache-Control": "public, max-age=86400"})


@asynccontextmanager
async def lifespan(app: Starlette):
    yield
    await run_in_threadpool(sectors.stop_all_services)


def create_app() -> Starlette:
    web_dir = os.path.join(ROOT, "web")
    return Starlette(
        lifespan=lifespan,
        routes=[
            Route("/api/nav", api_nav),
            Route("/api/page/{slug}", api_page, methods=["POST"]),
            Route("/api/download/{slug}", api_download),
            Route("/vendor/plotly.min.js", plotly_js),
            Mount("/web/css", StaticFiles(directory=os.path.join(web_dir, "css"))),
            Mount("/web/js", StaticFiles(directory=os.path.join(web_dir, "js"))),
            Route("/", index),
            Route("/{slug}", index),
        ],
    )


app = create_app()


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the HTML version of the Pulse dashboards.")
    parser.add_argument("--host", default=os.getenv("PULSE_WEB_HOST", "127.0.0.1"),
                        help="Address to listen on. The default is this machine only.")
    parser.add_argument("--port", type=int, default=int(os.getenv("PULSE_WEB_PORT", DEFAULT_PORT)))
    args = parser.parse_args()
    logger.info("Pulse dashboards: http://%s:%s", args.host, args.port)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
