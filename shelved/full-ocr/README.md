# Document Scanner

A small self-hosted web app that turns a webcam (or document camera) into a page scanner.
The browser streams frames to a Python backend that finds the page, crops and straightens it,
runs OCR with [OCRmyPDF](https://ocrmypdf.readthedocs.io/) (Tesseract), and combines the pages into a single searchable PDF.

## Quickstart

Requirements: [Docker](https://docs.docker.com/get-docker/) with Docker Compose.

```sh
git clone https://github.com/x97gfq/DocumentScanner.git
cd DocumentScanner
docker compose up -d --build
```

Open <http://localhost:8765> in your browser and allow camera access.

> Use `localhost`, not your machine's IP address. Browsers only allow camera access on
> `localhost` or over HTTPS.

## Scanning a document

1. Pick a **Camera** and type a **Session** name (letters, digits, `-` and `_`). It becomes the folder name under `scans/`.
2. Place a page under the camera. A green outline shows when the page is detected.
3. Press **Scan now** (or <kbd>Space</kbd>), or press **Start timer** to scan automatically every few seconds while you flip pages.
4. **Delete last page** removes a bad capture. If a page looks blurry, the app warns you and beeps so you can re-scan it.
5. Press **Finish** to combine all pages into one PDF (plus a `.txt` of the OCR text).

Options:

- **Auto-crop**: detect the page edges and straighten the page.
- **OCR**: make the PDF searchable and save the text. Sideways or upside-down pages are turned upright and slight tilt is straightened in the PDF.
- **Rotate saved page**: rotate each page before saving it.
- **Beep**: play a sound on each capture.

## Output

Files go to `./scans/<session>/`:

| File | Contents |
| --- | --- |
| `page-0001.jpg` ... | Cropped page images |
| `page-0001.pdf`, `page-0001.txt` | OCR output for each page |
| `<session>.pdf` | All pages combined (created by **Finish**) |
| `<session>.txt` | All OCR text combined |

## Configuration

Set these in [docker-compose.yml](docker-compose.yml):

| Variable | Default | Meaning |
| --- | --- | --- |
| `OCR_LANG` | `eng` | Tesseract language(s), e.g. `eng+fra`. Add the matching `tesseract-ocr-<lang>` package to the [Dockerfile](Dockerfile). English uses the more accurate `tessdata_best` model. |
| `PAGE_LONG_SIDE_IN` | `11` | Long side of the page in inches, used for the PDF page size (`11` = Letter, `11.7` = A4). |
| `BLUR_THRESHOLD` | `0.31` | Pages with a sharpness score below this are flagged as blurry. Scores run from about 0.15 (very blurry) to 0.45 (sharp). Raise it to warn more often. |
| `DATA_DIR` | `/data` | Where scans are stored inside the container. |

The app listens on `127.0.0.1:8765`, so only the local machine can reach it. To change the port, edit `ports` in `docker-compose.yml`.

## Running without Docker

Needs Python 3.10+, [Tesseract](https://github.com/tesseract-ocr/tesseract) (with the `osd` data for page rotation) and [Ghostscript](https://www.ghostscript.com/) on your `PATH`. `pip install` brings in OCRmyPDF.

```sh
pip install -r requirements.txt
DATA_DIR=./scans uvicorn app.main:app --port 8765
```

On Windows PowerShell, set the variable with `$env:DATA_DIR = "./scans"` first.

## Stopping

```sh
docker compose down
```
