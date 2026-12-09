"""Basic page scanner backend.

The browser owns the camera and sends each page as an image (the camera's own
JPEG still, or a lossless PNG frame). This service saves the bytes unchanged as
DATA_DIR/<session>/pgN_<session>.<ext>, using the page number the browser chose, so
odd pages and even pages can be scanned in separate passes.

The earlier version with auto-crop, OCR and PDF output is kept in shelved/full-ocr/.
"""

import os
import re
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles

DATA = Path(os.environ.get("DATA_DIR", "/data"))
STATIC = Path(__file__).parent / "static"
MAX_PAGE = 9999

SESSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# pg12_<session>.png; page-0012.png is the older naming, still recognised in old sessions.
PAGE_RE = re.compile(r"^(?:pg(\d{1,4})_[A-Za-z0-9_-]+|page-(\d{4}))\.(jpg|png)$")

DATA.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Page Scanner")
lock = threading.Lock()


def session_dir(name: str, create: bool = False) -> Path:
    if not SESSION_RE.match(name):
        raise HTTPException(400, "Session name may only use letters, digits, '-' and '_'.")
    d = DATA / name
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def check_page(n: int) -> None:
    if not 1 <= n <= MAX_PAGE:
        raise HTTPException(400, f"Page number must be between 1 and {MAX_PAGE}.")


def page_files(d: Path) -> dict[int, Path]:
    if not d.is_dir():
        return {}
    return {int(m.group(1) or m.group(2)): p for p in d.iterdir() if (m := PAGE_RE.match(p.name))}


def page_name(name: str, n: int, ext: str) -> str:
    return f"pg{n}_{name}.{ext}"


def image_ext(body: bytes) -> str:
    if body.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    raise HTTPException(400, "Body must be a JPEG or PNG image.")


def remove_page(d: Path, n: int) -> bool:
    found = False
    for p in d.iterdir() if d.is_dir() else ():
        m = PAGE_RE.match(p.name)
        if m and int(m.group(1) or m.group(2)) == n:
            p.unlink()
            found = True
    return found


def summary(name: str, d: Path) -> dict:
    return {"pages": sorted(page_files(d))}


@app.put("/api/sessions/{name}/pages/{n}")
async def save_page(name: str, n: int, request: Request):
    """Save page n, replacing any earlier scan with the same number."""
    check_page(n)
    body = await request.body()
    ext = image_ext(body)
    with lock:
        d = session_dir(name, create=True)
        remove_page(d, n)
        path = d / page_name(name, n, ext)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(body)
        tmp.replace(path)
        result = summary(name, d)
    return {"page": n, "file": path.name, "bytes": len(body),
            "url": f"/files/{name}/{path.name}", **result}


@app.delete("/api/sessions/{name}/pages/{n}")
def delete_page(name: str, n: int):
    check_page(n)
    with lock:
        d = session_dir(name)
        if not remove_page(d, n):
            raise HTTPException(404, f"Page {n} is not saved.")
        return {"deleted": n, **summary(name, d)}


@app.get("/api/sessions/{name}")
def status(name: str):
    return summary(name, session_dir(name))


app.mount("/files", StaticFiles(directory=DATA), name="files")
app.mount("/", StaticFiles(directory=STATIC, html=True), name="ui")
