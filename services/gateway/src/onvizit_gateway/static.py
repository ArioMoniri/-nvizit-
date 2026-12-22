"""Serves a static export (plain files written by `next build` with `trailingSlash`).

Rules, from docs/static-export.md: `/kapasite/` is `kapasite/index.html`; `/kapasite` redirects to
`/kapasite/` and keeps the query; an unknown path is `404.html` with status 404. Only files inside the
folder are served: no dot files, no `csp.json`, no path that leaves the folder, no link that points out.
"""

from __future__ import annotations

from pathlib import Path

from starlette.requests import Request
from starlette.responses import FileResponse, PlainTextResponse, RedirectResponse, Response

# Build output with a content hash in the name never changes; everything else but a page is checked on
# each use (ETag), so a new release is seen at once on a kiosk that is never restarted.
IMMUTABLE_PREFIX = "_next/static/"
IMMUTABLE = "public, max-age=31536000, immutable"
REVALIDATE = "no-cache"
# A page is never stored (RB-66): Back, the back/forward cache or a disk copy never show an earlier patient.
PAGE = "no-store"
_PRIVATE = {"csp.json"}


def _segments(path: str) -> list[str] | None:
    """The path as folder names, or None when it is not a plain relative path inside the folder."""
    if not path.startswith("/") or "\\" in path or "\x00" in path:
        return None
    parts = path[1:].split("/")
    if parts and parts[-1] == "":
        parts = parts[:-1]
    if any(part in ("", ".", "..") or part.startswith(".") for part in parts):
        return None
    return parts


def resolve(root: Path, path: str) -> Path | str | None:
    """A file to send, a path to redirect to (directory without the slash), or None."""
    parts = _segments(path)
    if parts is None or (len(parts) == 1 and parts[0] in _PRIVATE):
        return None
    base = root.resolve()
    target = base.joinpath(*parts).resolve()
    if not target.is_relative_to(base):
        return None
    if target.is_dir():
        if not path.endswith("/"):
            return path + "/" if (target / "index.html").is_file() else None
        target = (target / "index.html").resolve()
        if not target.is_relative_to(base):
            return None
    elif path.endswith("/"):
        return None
    return target if target.is_file() else None


def serve(request: Request, root: Path, path: str, *, not_found_page: bool = True) -> Response:
    if request.method not in ("GET", "HEAD"):
        return PlainTextResponse("Method Not Allowed", status_code=405, headers={"Allow": "GET, HEAD"})
    found = resolve(root, path)
    if isinstance(found, str):
        query = request.scope.get("query_string", b"").decode("latin-1")
        return RedirectResponse(found + (f"?{query}" if query else ""), status_code=308)
    if found is None:
        page = root / "404.html"
        if not_found_page and page.is_file():
            return FileResponse(page, status_code=404, headers={"Cache-Control": "no-store"})
        return PlainTextResponse("Not Found", status_code=404, headers={"Cache-Control": "no-store"})
    if found.suffix == ".html":
        return FileResponse(found, stat_result=found.stat(), headers={"Cache-Control": PAGE})
    cache = IMMUTABLE if path.lstrip("/").startswith(IMMUTABLE_PREFIX) and not_found_page else REVALIDATE
    response = FileResponse(found, stat_result=found.stat(), headers={"Cache-Control": cache})
    etag = response.headers.get("etag")
    asked = {tag.strip().removeprefix("W/") for tag in request.headers.get("if-none-match", "").split(",")}
    if etag and etag in asked:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": cache})
    return response
