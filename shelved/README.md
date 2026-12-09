# Shelved features

The app was cut back to a basic page scanner: numbered images saved at the camera's highest
resolution, with an odd-pages pass and an even-pages pass. The full version is kept in
[full-ocr/](full-ocr/) so it can be brought back later. It is not built or run; `shelved/`
is excluded from the Docker build by [.dockerignore](../.dockerignore).

## What is shelved

| Feature | What it did | Where it lives in `full-ocr/` |
| --- | --- | --- |
| Live page outline | Sent a small preview frame to the server twice a second and drew the detected page edges over the video | `/api/detect`, `find_page()` in `app/main.py`; `detectLoop()` in `index.html` |
| Auto-crop | Found the page in the frame, then cropped it and straightened the perspective (OpenCV) | `find_page()`, `warp()` |
| Rotate saved page | Rotated each page 90°, 180° or 270° before saving | `ROTATIONS`, `do_save()` |
| Blur warning | Scored edge sharpness and warned (with a low beep) when a page looked blurry | `sharpness()`, `BLUR_THRESHOLD` |
| OCR | Ran OCRmyPDF/Tesseract in the background on each page: searchable per-page PDF plus `.txt`, pages turned upright and slight tilt removed | `ocr_page()`; Tesseract, `tessdata_best` English model and Ghostscript in `Dockerfile` |
| Finish → PDF | Combined all pages into `<session>.pdf` and all OCR text into `<session>.txt` | `do_finish()` |
| Auto-scan timer | Took a picture every N seconds, with an on-screen countdown | timer code in `index.html` |
| Settings | `OCR_LANG`, `PAGE_LONG_SIDE_IN` (PDF page size), `BLUR_THRESHOLD` | `docker-compose.yml`, `README.md` |

Pages in that version were saved as JPEG (quality 92) after cropping. They were named
`page-0001.jpg` and always numbered in order, with no odd/even passes.

## Files

- `full-ocr/app/main.py`: backend
- `full-ocr/app/static/index.html`: web page
- `full-ocr/Dockerfile`, `full-ocr/requirements.txt`, `full-ocr/docker-compose.yml`: build and settings
- `full-ocr/README.md`: user guide for that version

## Restoring it

To go back to the full version wholesale, copy the files over the current ones and rebuild:

```sh
cp -r shelved/full-ocr/. .
docker compose up -d --build
```

This replaces the basic scanner, including odd/even numbering and full-resolution saving.
To combine the two, carry features across one at a time instead. For example:

- Run `find_page()`/`warp()` on the saved image to bring back auto-crop.
- Queue `ocr_page()` after each save to bring back OCR.

Note that the basic scanner saves PNG or camera JPEG named `pgN_<session>`, while `ocr_page()`
and `do_finish()` expect `page-NNNN.jpg`.
