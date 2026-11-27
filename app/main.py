"""Document scanner backend.

The browser owns the camera: it sends JPEG frames here. This service finds the
page in each frame, crops and straightens it, saves it, and runs OCR in the
background. Everything is written under DATA_DIR/<session>/.
"""

import logging
import os
import re
import subprocess
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import cv2
import img2pdf
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pypdf import PdfWriter
from starlette.concurrency import run_in_threadpool

log = logging.getLogger("scanner")

DATA = Path(os.environ.get("DATA_DIR", "/data"))
OCR_LANG = os.environ.get("OCR_LANG", "eng")
# Used only to give PDFs a sensible physical page size (11 in = letter, 11.7 = A4).
PAGE_LONG_SIDE_IN = float(os.environ.get("PAGE_LONG_SIDE_IN", "11"))
STATIC = Path(__file__).parent / "static"

SESSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
PAGE_RE = re.compile(r"^page-(\d{4})\.jpg$")
ROTATIONS = {
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}

DATA.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Document Scanner")
executor = ThreadPoolExecutor(max_workers=2)
lock = threading.Lock()
jobs: dict[tuple[str, int], Future] = {}
failed: set[tuple[str, int]] = set()


# ---------- page detection ----------

def order_corners(pts: np.ndarray) -> np.ndarray:
    """Return 4 points clockwise starting at the top-left one."""
    pts = pts.reshape(4, 2).astype("float32")
    centre = pts.mean(axis=0)
    angles = np.arctan2(pts[:, 1] - centre[1], pts[:, 0] - centre[0])
    pts = pts[np.argsort(angles)]  # clockwise on screen (y points down)
    start = int(np.argmin(pts.sum(axis=1)))
    return np.roll(pts, -start, axis=0)


def quad_from_mask(mask: np.ndarray, frame_area: float) -> np.ndarray | None:
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    hull = cv2.convexHull(max(contours, key=cv2.contourArea))
    area = cv2.contourArea(hull)
    # Too small to be the page, or so big that the page fills the frame already.
    if area < 0.15 * frame_area or area > 0.97 * frame_area:
        return None
    peri = cv2.arcLength(hull, True)
    for eps in (0.02, 0.03, 0.04, 0.06):
        approx = cv2.approxPolyDP(hull, eps * peri, True)
        if len(approx) == 4:
            return order_corners(approx)
    return order_corners(cv2.boxPoints(cv2.minAreaRect(hull)))


def find_page(img: np.ndarray) -> np.ndarray | None:
    """Find the page outline. Returns 4 corners in image pixels, or None."""
    h, w = img.shape[:2]
    scale = min(1.0, 640 / max(h, w))
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else img
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    frame_area = float(gray.shape[0] * gray.shape[1])

    # 1) Light page on a darker desk. Closing fills in the printed text.
    _, bright = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    # 2) Fallback for low-contrast desks: the outline made by the page edges.
    edges = cv2.dilate(cv2.Canny(gray, 50, 150), np.ones((5, 5), np.uint8))

    for mask in (bright, edges):
        quad = quad_from_mask(mask, frame_area)
        if quad is not None:
            return quad / scale
    return None


def warp(img: np.ndarray, quad: np.ndarray) -> np.ndarray | None:
    tl, tr, br, bl = quad.astype("float32")
    w = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    h = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    if w < 50 or h < 50:
        return None
    dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype="float32")
    matrix = cv2.getPerspectiveTransform(quad.astype("float32"), dst)
    return cv2.warpPerspective(img, matrix, (w, h), flags=cv2.INTER_CUBIC)


# ---------- storage helpers ----------

def session_dir(name: str, create: bool = False) -> Path:
    if not SESSION_RE.match(name):
        raise HTTPException(400, "Session name may only use letters, digits, '-' and '_'.")
    d = DATA / name
    if create:
        d.mkdir(parents=True, exist_ok=True)
    elif not d.is_dir():
        raise HTTPException(404, "No such session.")
    return d


def page_numbers(d: Path) -> list[int]:
    return sorted(int(m.group(1)) for p in d.iterdir() if (m := PAGE_RE.match(p.name)))


def page_path(d: Path, n: int) -> Path:
    return d / f"page-{n:04d}.jpg"


def page_dpi(width: int, height: int) -> int:
    return max(72, round(max(width, height) / PAGE_LONG_SIDE_IN))


def decode(body: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(body, np.uint8), cv2.IMREAD_COLOR) if body else None
    if img is None:
        raise HTTPException(400, "Body is not a readable image.")
    return img


def ocr_page(name: str, n: int, jpg: Path, dpi: int) -> None:
    """Writes page-NNNN.pdf (searchable) and page-NNNN.txt next to the JPG."""
    try:
        subprocess.run(
            ["tesseract", str(jpg), str(jpg.with_suffix("")), "-l", OCR_LANG, "--dpi", str(dpi), "pdf", "txt"],
            check=True, capture_output=True, timeout=300,
        )
    except Exception as exc:  # keep the scan; the page just won't be searchable
        detail = getattr(exc, "stderr", b"") or b""
        log.error("OCR failed for %s page %d: %s %s", name, n, exc, detail.decode(errors="replace"))
        failed.add((name, n))


def session_jobs(name: str) -> list[Future]:
    with lock:
        return [f for (s, _), f in jobs.items() if s == name]


# ---------- request handlers (blocking work, run in a worker thread) ----------

def do_detect(body: bytes) -> dict:
    img = decode(body)
    quad = find_page(img)
    if quad is None:
        return {"quad": None}
    h, w = img.shape[:2]
    return {"quad": [[float(x) / w, float(y) / h] for x, y in quad]}


def do_save(name: str, body: bytes, crop: bool, ocr: bool, rotate: int) -> dict:
    img = decode(body)
    cropped = False
    if crop:
        quad = find_page(img)
        out = warp(img, quad) if quad is not None else None
        if out is not None:
            img, cropped = out, True
    if rotate in ROTATIONS:
        img = cv2.rotate(img, ROTATIONS[rotate])
    h, w = img.shape[:2]

    with lock:
        d = session_dir(name, create=True)
        nums = page_numbers(d)
        n = (nums[-1] if nums else 0) + 1
        path = page_path(d, n)
        if not cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 92]):
            raise HTTPException(500, "Could not write the page to disk.")
        if ocr:
            jobs[(name, n)] = executor.submit(ocr_page, name, n, path, page_dpi(w, h))
    return {"page": n, "pages": len(nums) + 1, "cropped": cropped, "width": w, "height": h,
            "url": f"/files/{name}/{path.name}"}


def do_delete_last(name: str) -> dict:
    d = session_dir(name)
    with lock:
        nums = page_numbers(d)
        if not nums:
            raise HTTPException(404, "No pages to delete.")
        n = nums[-1]
        job = jobs.pop((name, n), None)
    if job:
        job.result()  # let OCR finish so it can't recreate files after we delete them
    for suffix in (".jpg", ".pdf", ".txt"):
        page_path(d, n).with_suffix(suffix).unlink(missing_ok=True)
    failed.discard((name, n))
    remaining = nums[:-1]
    last = f"/files/{name}/{page_path(d, remaining[-1]).name}" if remaining else None
    return {"deleted": n, "pages": len(remaining), "last_url": last}


def do_finish(name: str) -> dict:
    d = session_dir(name)
    for job in session_jobs(name):
        job.result()
    nums = page_numbers(d)
    if not nums:
        raise HTTPException(400, "No pages in this session yet.")

    writer = PdfWriter()
    texts = []
    for n in nums:
        jpg = page_path(d, n)
        pdf = jpg.with_suffix(".pdf")
        if not pdf.exists():  # OCR was off or failed: plain image page
            img = cv2.imread(str(jpg))
            dpi = page_dpi(img.shape[1], img.shape[0])
            layout = img2pdf.get_fixed_dpi_layout_fun((dpi, dpi))
            pdf.write_bytes(img2pdf.convert(str(jpg), layout_fun=layout))
        writer.append(str(pdf))
        txt = jpg.with_suffix(".txt")
        if txt.exists():
            texts.append(f"----- page {n} -----\n{txt.read_text(encoding='utf-8', errors='replace').strip()}\n")

    out_pdf = d / f"{name}.pdf"
    with open(out_pdf, "wb") as fh:
        writer.write(fh)
    writer.close()
    result = {"pages": len(nums), "pdf": f"/files/{name}/{out_pdf.name}", "txt": None}
    if texts:
        out_txt = d / f"{name}.txt"
        out_txt.write_text("\n".join(texts), encoding="utf-8")
        result["txt"] = f"/files/{name}/{out_txt.name}"
    return result


# ---------- routes ----------

@app.post("/api/detect")
async def detect(request: Request):
    return await run_in_threadpool(do_detect, await request.body())


@app.post("/api/sessions/{name}/pages")
async def add_page(name: str, request: Request, crop: bool = True, ocr: bool = True, rotate: int = 0):
    session_dir(name, create=True)
    return await run_in_threadpool(do_save, name, await request.body(), crop, ocr, rotate)


@app.get("/api/sessions/{name}")
def status(name: str):
    if not SESSION_RE.match(name):
        raise HTTPException(400, "Invalid session name.")
    d = DATA / name
    nums = page_numbers(d) if d.is_dir() else []
    pending = sum(1 for f in session_jobs(name) if not f.done())
    return {"pages": len(nums), "ocr_pending": pending,
            "ocr_failed": sum(1 for s, _ in failed if s == name),
            "last_url": f"/files/{name}/{page_path(d, nums[-1]).name}" if nums else None}


@app.delete("/api/sessions/{name}/pages/last")
def delete_last(name: str):
    return do_delete_last(name)


@app.post("/api/sessions/{name}/finish")
def finish(name: str):
    return do_finish(name)


app.mount("/files", StaticFiles(directory=DATA), name="files")
app.mount("/", StaticFiles(directory=STATIC, html=True), name="ui")
