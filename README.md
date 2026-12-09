# Page Scanner

A small self-hosted web app that turns a webcam (or document camera) into a page scanner.
Each page is saved as a numbered image at the camera's highest resolution. You can scan
all the odd pages first, then turn the stack over and scan all the even pages.

> The earlier version with auto-crop, OCR and combined PDF output is shelved in
> [shelved/full-ocr/](shelved/full-ocr/). [shelved/README.md](shelved/README.md) lists what
> was removed and how to bring it back.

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

## Scanning a double-sided document

1. Pick a **Camera** and type a **Session** name (letters, digits, `-` and `_`). It becomes the folder name under `scans/`.
2. Choose **Odd pages** and scan the front of each sheet by pressing <kbd>Space</kbd> (or clicking **Take picture**). Pages are numbered 1, 3, 5, …
3. Choose **Even pages** and scan the back of each sheet. Pages are numbered 2, 4, 6, …
   - If you turned the whole stack over, the last sheet's back comes first. Tick **Even pages in reverse order**: numbering then starts at the last odd page + 1 and counts down (… 6, 4, 2).
4. **Delete last scan** removes the latest page and sets the number back so you can scan it again.

The **Next page number** box can be edited at any time. Scanning a number that is already saved replaces it.
The **Saved pages** panel shows which numbers are saved, so any gaps are easy to spot.

## Image quality

- The app asks the camera for its largest resolution.
- If the camera offers still photos larger than its video stream, the camera's own JPEG still is saved.
- Otherwise the full-resolution video frame is saved as a lossless PNG.
- The server saves the image bytes unchanged: no resizing, cropping or re-compression.

The camera's resolution is shown under the preview.

## Output

Files go to `./scans/<session>/` as `pg1_<session>.png` (or `.jpg`), `pg2_<session>.png`, and so on.

## Running without Docker

Needs Python 3.10+.

```sh
pip install -r requirements.txt
DATA_DIR=./scans uvicorn app.main:app --port 8765
```

On Windows PowerShell, set the variable with `$env:DATA_DIR = "./scans"` first.

## Stopping

```sh
docker compose down
```
