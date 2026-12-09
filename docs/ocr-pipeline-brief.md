# Brief: page-by-page OCR to JSON

## The goal (this stage)

Turn a folder of scanned page images into **one JSON file per page**, using Tesseract and an AI
model. Each file should have a **consistent shape for its kind of page**: a page of running text,
a table of contents, an index page and a title page each get their own, predictable structure.

The tool should **look at the document itself and propose those shapes**, rather than us
hard-coding them. A person reviews and approves the shapes, and then every page is extracted
into one of them.

Merging pages, removing headers and footers, and rebuilding the index come **later**. Don't
build them now, but design the JSON so they're easy (see "Keep in mind for later").

## What already exists in this repo

- `app/` is a working scanner web app. **Do not change it.** It saves page photos to
  `scans/<session>/pgN_<session>.png` (sometimes `.jpg`).
  - `N` is the real page number. It is not zero-padded, so sort pages numerically: `pg2` comes before `pg10`.
  - Some numbers may be missing (a page skipped by mistake). Report gaps; don't fail on them.
- The images are **full-resolution, uncropped camera photos**:
  - The desk shows around the page, and the page may be slightly tilted, skewed in perspective, or turned.
  - Nothing has been cleaned up yet.
- `shelved/full-ocr/` is an earlier version of the app. Use it for reference only; don't restore it. [shelved/README.md](../shelved/README.md) explains what is there. Useful parts:
  - `find_page()` and `warp()` in `app/main.py`: OpenCV code that finds the page in a photo, then crops it and straightens it.
  - The `Dockerfile`: installs Tesseract and swaps in the more accurate `tessdata_best` English model.

## Ground rules

- Put the new tool in a new `ocr/` folder with its own `Dockerfile`. Run it with Docker. Python 3.12 matches the rest of the repo.
- Make it a command-line tool, not a web app. Read input from `scans/<session>/` and write output to `scans/<session>/ocr/`.
- Split the work into separate commands (`ocr`, `survey`, `extract`), each one re-runnable on its own.
  - A command skips pages it has already done, unless given `--force`.
  - AI calls cost money, so never re-send a page whose input hasn't changed. Keying on a hash of the input works.
- Work on a git branch and commit after each command works.
- Write `ocr/README.md` as you go: how to build, run each command, and configure.

## The AI endpoint

You'll be given an OpenAI-compatible endpoint: a base URL, a model name, and an API key.

- Use the official `openai` Python package with `base_url` set.
- Read the settings from environment variables in a `.env` file: `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL`.
  - **Never commit `.env`.** Add it to `.gitignore`.
  - Commit a `.env.example` with blank values instead.
- Set a timeout and retry with backoff on rate-limit and server errors.
- Find out early what the endpoint supports. Each answer changes the design:
  - **Image input:** if the model accepts images, send the page image along with the OCR text.
  - **Structured output:** check whether it supports `response_format` with a JSON schema. If not, ask for JSON in the prompt, then validate it yourself.

## Command 1: `ocr`, Tesseract on every page

For each page image:

1. **Prepare the image:**
   - Find the page and crop away the desk.
   - Fix perspective and tilt.
   - Turn the page upright: Tesseract's OSD can detect orientation.
   - Save the prepared image, so you can see what Tesseract saw.
2. **Run Tesseract** and keep **line-level detail**: each line's text, position (bounding box) and confidence. TSV or hOCR output gives you this.
3. **Write** `ocr/raw/pgN.json` with:
   - the page number and source filename
   - a hash of the source image
   - what was done to the image
   - the lines, with positions and confidence
   - the full text

## Command 2: `survey`, propose a JSON shape for each kind of page

1. **Classify every page.** Give the model each page's OCR text (plus a small version of the image, if supported), one page per call.
   - Ask what kind of page it is, e.g. `title`, `contents`, `body_text`, `table`, `figure`, `index`, `blank`.
   - The model may name new kinds it finds in the document.
   - Save the answers to `ocr/survey/page-types.json`.
2. **Propose a shape for each kind.** For each kind found, give the model a few example pages of that kind and ask for a **JSON Schema** that would hold everything on such a page. Ask it to:
   - Keep the text faithful: no summarising.
   - Use the same field names across kinds wherever the meaning is the same.
   - Keep it as simple as the content allows.
3. **Save the proposals** as `ocr/schemas/<kind>.schema.json`.
4. **Write `ocr/survey/report.md`** for a person to read:
   - the kinds found, with page numbers
   - each proposed schema
   - one example page filled in with it
5. **Stop.** A person reads the report, edits the schemas if needed, and marks them approved, e.g. with `"approved": true` in a small `ocr/schemas/manifest.json`. Re-running `survey` must not overwrite approved schemas.

**Every schema starts from a common envelope**, so all pages share the same top level:

```json
{
  "page": 12,
  "kind": "body_text",
  "schema_version": "body_text@1",
  "source": "pg12_scan-20261208-212524.png",
  "printed_page_number": "12",
  "header": ["THE HISTORY OF THE TOWN", "12"],
  "footer": [],
  "content": { "…": "shape depends on kind" },
  "uncertain": ["line 14: 'Mlliam' could be 'William'"],
  "warnings": []
}
```

Only `content` changes from one kind of page to another. Here is what an index page's `content` might look like:

```json
{ "entries": [ { "term": "Harbour", "refs": ["1043", "1187"], "subentries": [ { "term": "dredging of", "refs": ["1190"] } ] } ] }
```

## Command 3: `extract`, one JSON file per page

For each page:

1. Read its kind from the survey. Use `--kind` to override a wrong classification.
2. Send the model:
   - the page's OCR text, with its line positions
   - the image, if supported
   - the approved schema for that kind
3. **Validate** the answer against the schema with the `jsonschema` package. If it fails, retry once with the validation errors included, then save it with a warning.
4. **Write `ocr/pages/pgN.json`.**
   - The raw OCR text stays in `ocr/raw/pgN.json`. Never overwrite it.
   - Record the model name and a version number for your prompt.

What the model may and may not do:

- It may correct OCR errors only. It must not reword, summarise, modernise spelling, or fill in text it can't read.
- It should mark unreadable parts as `[illegible]`, and list doubtful readings in `uncertain`.

Then **spot-check results against the images**: a model can be confidently wrong.

## Keep in mind for later

These are the next stages. Don't build them yet, but make sure the JSON supports them.

- **Merging pages into one document.** The header, footer and printed page number already sit in their own fields, so dropping them is easy. Keep the order of the content.
- **Rebuilding the index from the index pages.** The numbers in the index are **record numbers, not page numbers**: internal numbers that don't refer to pages in this document.
  - Keep them exactly as printed, as text.
  - Never convert, validate or link them to page numbers.
  - Don't mistake them for the printed page number.

## Suggested order of work

1. **Build the Docker image.** Get Tesseract running on one page.
2. **Finish `ocr`** on 5–10 sample pages of different kinds, including at least one index page. Look at the cropped images and the raw JSON.
3. **Check the endpoint:** image input and structured output. Then build `survey` on those samples and read the report.
4. **Approve the schemas**, build `extract`, and compare its JSON with the page images.
5. **Run all three commands on a whole session.**

## Done when

- `ocr`, `survey` and `extract` each run in Docker on a full session folder.
- The survey report lists the kinds of page found and a proposed schema for each, and approved schemas are left alone on re-runs.
- Every page has a raw OCR file and an extracted JSON file that validates against its kind's schema, or carries a warning saying why not.
- `ocr/README.md` explains setup, the `.env` settings, each command, and how to approve schemas.

## Questions to settle early with your supervisor

- **Which scan session** to develop and test on.
- **Endpoint:** which model to use, and whether it accepts images and structured output.
- **Approving schemas:** who approves them, and how many example pages to show the model.
- **Sending scans to the AI service:** are any pages too sensitive to send?
