# Brief: page images to JSON

## What to build

Build a new command-line program. You give it a folder of scanned page images, and it writes
**one JSON file per page** holding the text from that page. It has two modes:

- **OCR only:** Tesseract reads the text. Free, runs offline, no AI.
- **OCR + AI:** Tesseract reads the text, then an AI model corrects it and structures it.

In OCR + AI mode, each JSON file should have a **consistent shape for its kind of page**: a page
of running text, a table of contents, an index page and a title page each get their own,
predictable structure. The program should **look at the documents itself and propose those
shapes**, rather than us hard-coding them. A person reviews and approves the shapes, and then
every page is extracted into one of them.

Merging pages into one document, removing headers and footers, and rebuilding the index come
**later**. Don't build them now, but design the JSON so they're easy (see "Keep in mind for later").

## The input

- **A folder of page images**, one image per page, PNG or JPEG.
- **How pages are numbered:** the filename holds the page number, e.g. `pg12_mybook.png`. Default pattern: `pg<number>_<anything>.<png|jpg|jpeg>`.
  - Numbers aren't zero-padded, so sort numerically: `pg2` comes before `pg10`.
  - Let the user change the pattern with an option (a regular expression with a group for the number). Without a number, fall back to natural filename order.
  - Some numbers may be missing (a page skipped when scanning). Report gaps; don't fail on them.
- **What the images look like:** full-resolution, uncropped photos from a camera above a desk, e.g. 3264×2448.
  - The desk shows around the page.
  - The page may be slightly tilted, skewed in perspective, or turned sideways or upside down.
  - Nothing has been cleaned up.
- **Never change or delete the input images.**

Ask your supervisor for a sample folder to develop with.

## Ground rules

- **Language and running it:** Python 3.12, run in Docker. Commit a `Dockerfile` and a `docker-compose.yml` (or a documented `docker run` line) that mounts the input folder.
- **Where output goes:** to an output folder the user names (default: `<input folder>/ocr/`).
- **Commands:** split the work into separate commands (`ocr`, `survey`, `extract`), each one re-runnable on its own.
  - A command skips pages it has already done, unless given `--force`.
  - AI calls cost money, so never re-send a page whose input hasn't changed. Keying on a hash of the input works.
  - Let every command run on a subset with `--pages 1-10,15`.
- **Version control:** use git from the start and commit after each command works.
- **README:** write it as you go. Cover how to build, run each command, configure, and read the JSON.

## Command 1: `ocr`, Tesseract on every page (OCR-only mode ends here)

For each page image:

1. **Prepare the image:**
   - **Find the page and crop away the desk.** With OpenCV, a page lighter than the desk can be found with a threshold plus contour detection. Fall back to edge detection (Canny) when the contrast is low.
   - **Fix perspective and tilt** with a perspective warp from the page's four corners.
   - **Turn the page upright.** Tesseract's OSD can detect orientation; install the `osd` data.
   - **Save the prepared image**, so you can see what Tesseract saw.
   - If the page can't be found, OCR the whole photo and record a warning.
2. **Run Tesseract** and keep **line-level detail**: each line's text, position (bounding box) and confidence. TSV or hOCR output gives you this.
   - Use the `tessdata_best` English model, which is more accurate than the default.
   - Avoid aggressive "cleaning" filters. In an earlier project, unpaper erased small marks such as a lone "1".
3. **Write `raw/pgN.json`** with:
   - the page number and source filename
   - a hash of the source image
   - what was done to the image (cropped, rotation, deskew angle)
   - the lines, with positions and confidence
   - the full text
   - any warnings

## The AI endpoint (for OCR + AI mode)

You'll be given an OpenAI-compatible endpoint: a base URL, a model name, and an API key.

- Use the official `openai` Python package with `base_url` set.
- Read the settings from environment variables in a `.env` file: `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL`.
  - **Never commit `.env`.** Add it to `.gitignore`.
  - Commit a `.env.example` with blank values instead.
- Set a timeout and retry with backoff on rate-limit and server errors.
- Find out early what the endpoint supports. Each answer changes the design:
  - **Image input:** if the model accepts images, send the prepared page image along with the OCR text.
  - **Structured output:** check whether it supports `response_format` with a JSON schema. If not, ask for JSON in the prompt, then validate it yourself.

## Command 2: `survey`, propose a JSON shape for each kind of page

1. **Classify every page.** Give the model each page's OCR text (plus a small version of the image, if supported), one page per call.
   - Ask what kind of page it is, e.g. `title`, `contents`, `body_text`, `table`, `figure`, `index`, `blank`.
   - The model may name new kinds it finds in the documents.
   - Save the answers to `survey/page-types.json`.
2. **Propose a shape for each kind.** For each kind found, give the model a few example pages of that kind and ask for a **JSON Schema** that would hold everything on such a page. Ask it to:
   - Keep the text faithful: no summarising.
   - Use the same field names across kinds wherever the meaning is the same.
   - Keep it as simple as the content allows.
3. **Save the proposals** as `schemas/<kind>.schema.json`.
4. **Write `survey/report.md`** for a person to read:
   - the kinds found, with page numbers
   - each proposed schema
   - one example page filled in with it
5. **Stop.** A person reads the report, edits the schemas if needed, and marks them approved, e.g. with `"approved": true` in a small `schemas/manifest.json`. Re-running `survey` must not overwrite approved schemas.

**Every schema starts from a common envelope**, so all pages share the same top level:

```json
{
  "page": 12,
  "kind": "body_text",
  "schema_version": "body_text@1",
  "source": "pg12_mybook.png",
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
4. **Write `pages/pgN.json`.**
   - The raw OCR stays in `raw/pgN.json`. Never overwrite it.
   - Record the model name and a version number for your prompt.

What the model may and may not do:

- It may correct OCR errors only. It must not reword, summarise, modernise spelling, or fill in text it can't read.
- It should mark unreadable parts as `[illegible]`, and list doubtful readings in `uncertain`.

Then **spot-check results against the images**: a model can be confidently wrong.

## Keep in mind for later

These are the next stages. Don't build them yet, but make sure the JSON supports them.

- **Merging pages into one document.** The header, footer and printed page number already sit in their own fields, so dropping them is easy. Keep the order of the content.
- **Rebuilding the index from the index pages.** The numbers in the index are **record numbers, not page numbers**: internal numbers that don't refer to pages in the document.
  - Keep them exactly as printed, as text.
  - Never convert, validate or link them to page numbers.
  - Don't mistake them for the printed page number.

## Suggested order of work

1. **Set up the project:** git, the Docker image, and Tesseract running on one image.
2. **Finish `ocr`** on 5–10 sample pages of different kinds, including at least one index page. Look at the prepared images and the raw JSON.
3. **Check the endpoint:** image input and structured output. Then build `survey` on those samples and read the report.
4. **Approve the schemas**, build `extract`, and compare its JSON with the page images.
5. **Run all three commands on a whole folder.**

## Done when

- `ocr`, `survey` and `extract` each run in Docker on a full folder of page images.
- OCR-only mode works with no API key at all.
- The survey report lists the kinds of page found and a proposed schema for each, and approved schemas are left alone on re-runs.
- Every page has a raw OCR file and, in OCR + AI mode, an extracted JSON file that validates against its kind's schema, or carries a warning saying why not.
- The README explains setup, the `.env` settings, each command, and how to approve schemas.

## Questions to settle early with your supervisor

- **Sample folder:** which one to develop and test on.
- **Endpoint:** which model to use, and whether it accepts images and structured output.
- **Approving schemas:** who approves them, and how many example pages to show the model.
- **Sending scans to the AI service:** are any pages too sensitive to send?
