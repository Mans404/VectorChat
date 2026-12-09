# VectorChat: Markdown in, markdown out

Two changes, both in this drop:

1. **Backend: `.md` / `.markdown` is an input format.** The upload gate accepts it, it is decoded as UTF-8,
   and it is chunked by its own headings, with fenced code blocks and tables kept whole.
2. **UI: the answer renders as markdown.** Headings, lists, bold, italic, inline code, fenced code, tables,
   quotes and links, sanitised, working in Arabic RTL and in English.

Nothing else changed: auth, the API client, the admin screen and every other backend behaviour are as they were.

---

## 1. Apply the backend patch

```powershell
cd "F:\My Projects\Mini_RAG_APP"
conda activate mini-rag-app

git apply --check "$env:USERPROFILE\Downloads\vectorchat-markdown-docs.patch"   # changes nothing
git apply "$env:USERPROFILE\Downloads\vectorchat-markdown-docs.patch"

python -m unittest discover -s tests -q      # expect: OK (202 tests; 180 before, 22 new)
```

Then restart uvicorn. No `pip install` and no `python scripts/migrate.py`: no new package, no schema change.

No `.env` change is needed either. `FILE_ALLOWED_TYPES` is still `["text/plain","application/pdf"]` and the
upload now also accepts a file whose extension is `.md` or `.markdown`, so it works whether the client sends
`text/markdown` (a browser) or `application/octet-stream` (curl, Postman, PowerShell). If you want the
whitelist to read honestly, you can still add the two types to `src/.env`:

```
FILE_ALLOWED_TYPES=["text/plain","application/pdf","text/markdown","text/x-markdown"]
```

### What the backend patch does

| File | Change |
| --- | --- |
| `src/models/enums/ProcessingEnum.py` | adds `MD = ".md"` and `MARKDOWN = ".markdown"` |
| `src/controllers/DataController.py` | `is_file_type_allowed()`: the MIME list as before, plus the two markdown extensions. `validate_uploaded_file()` keeps the size limit and still refuses everything else |
| `src/controllers/ProcessController.py` | `.md`/`.markdown` load through `TextLoader(encoding="utf-8")`, the extension is lower-cased, a UTF-8 BOM is stripped, and markdown files go to the markdown chunker |
| `src/controllers/chunking.py` | `parse_markdown_sections()`, `strip_front_matter()` and `chunk_markdown_structured()`, built on the same helpers the other formats use (`_prefix`, `_split_body`, `MIN_KEEP_CHARS`, the tiny-section merge) |
| `tests/test_markdown.py` | 22 new tests |

How the markdown chunker behaves:

- The document is split on its own `#`/`##`/`###` headings, and every chunk starts with its heading path
  (`الدليل / التثبيت`) and carries the same path in `metadata["heading"]`, exactly like the Wikipedia-style
  documents already did. Search results therefore point at the section, not just the file.
- Inside a section it falls back to the existing size-based splitting (paragraph, then sentence, Arabic and
  English punctuation), with the heading repeated on every piece.
- A fenced code block is **one block**: never cut, and a `#` line inside a fence is code, not a heading. A fence
  bigger than the chunk size stays whole and makes a long chunk, because a code sample cut in half is worse.
- A table is **one block**, for the same reason: a row on its own means nothing.
- YAML front matter at the top of the file is dropped (it is metadata, not answer text). A front-matter
  `title:` is not turned into a heading.
- Tiny sibling sections are still merged, as they are for every other format, and each merged block keeps its
  own heading path inline.
- The stored chunk metadata is unchanged in shape: the loader's `source` path, plus `heading`.

---

## 2. Update the UI

```powershell
Expand-Archive -Force "$env:USERPROFILE\Downloads\vectorchat-ui-markdown.zip" "F:\My Projects\Mini_RAG_APP"

cd "F:\My Projects\Mini_RAG_APP\ui"
npm install          # adds react-markdown, remark-gfm, rehype-sanitize
npm run typecheck    # expect: no output
npm test             # expect: 18 tests (11 before, 7 new)
npm run dev
```

`vectorchat-ui-markdown.patch` is the same change as a patch, if you would rather review it as a diff
(`git apply vectorchat-ui-markdown.patch` from the repo root, instead of the zip).

### What the UI change is

- `src/components/Markdown.tsx` (new): `react-markdown` + `remark-gfm` + `rehype-sanitize`. Raw HTML is never
  parsed into elements, `javascript:` URLs are stripped, every link opens in a new tab with
  `rel="noopener noreferrer"`.
- `src/pages/WorkspacePage.tsx`: the answer goes through that component instead of one `<p>`.
- `src/styles.css`: markdown styles under `.md`, all logical properties.
- `src/components/Markdown.test.tsx` (new): 7 tests over the rendered HTML.

Why `react-markdown` and not a hand-written renderer: tables, nested lists and the emphasis edge cases are
where hand-written markdown parsers go wrong, and the sanitiser has to be one that is maintained. The cost is
bundle size: the built JS goes from 170 kB to 345 kB (54 kB to 108 kB gzip), the CSS from 11.8 kB to 13.5 kB.
For a local app that is fine; if the size ever matters, a hand-written renderer for the subset the model
actually writes is the way back down.

Direction, and why it is not just the page:

- Headings, paragraphs, list containers, quotes and the table wrapper carry `dir="auto"`, so each block takes
  its direction from its own first strong character. An Arabic answer on the English UI reads RTL, and an
  English paragraph inside an Arabic answer still reads LTR.
- `pre` and `code` are forced to `dir="ltr"` with `unicode-bidi: isolate`. Without that, bidi mirroring
  reorders `return -learning_rate * gradient` and the code says something else.
- A table takes its direction from its own header row, so an English table inside an Arabic answer keeps its
  column order, and an Arabic table gets its columns right-to-left.

The retrieved source passages are still plain text. They are document excerpts, not model output: rendering
them as markdown would eat their own asterisks, numbered lines and blank lines.

---

## 3. Try it

1. Upload a `.md` file to a project (`POST /api/v1/data/upload/{project_id}`), then process it
   (`POST /api/v1/data/process/{project_id}`).
2. Ask a question that lands in a code section or a table: the source passage should carry its heading
   (`الدليل / التثبيت`) and the answer should come back with its markdown rendered.

---

## What was tested, and what was not

Tested here, against his repo at `github.com/Mans404/VectorChat` with the four earlier patches applied:

- `python -m unittest discover -s tests -q` → **OK, 202 tests** (180 before this change).
- The 22 new tests cover: front matter dropped; every chunk carries its heading path; a `#` inside a fence is
  not a heading; a fence longer than the chunk size is not cut; a 12-row table is not cut; a long section does
  not leak into its sibling; the markdown extensions are accepted with `text/markdown` and with
  `application/octet-stream`; `.docx`, `.csv` and a file with no extension are still refused; the 10 MB limit
  still applies; a real `.md` file on disk is decoded as UTF-8 (Arabic survives, which latin-1 would not do) and
  produces chunks with headings and the `source` metadata; a BOM does not hide the first heading; `.txt` still
  uses the old chunker; a BM25 search over the produced chunks returns the chunk under the right heading.
- `npm run typecheck` → clean. `npm test` → 18 tests. `npm run build` → builds.
- Screenshots of the built UI answering a markdown question in Arabic and in English.

Not tested, and cannot be from here:

- **His Postgres, his uvicorn and his real embeddings.** No database, no pgvector and no embedding calls were
  run, so the dense half of the search and the `POST /search` route were not exercised end to end with a real
  `.md` upload. The lexical half of the hybrid search was (the BM25 test above), and the upload gate and the
  chunker were tested directly, which is where the change is.
- **The screenshots** come from the real UI (a production `npm run build`, the real React app) served by a stub
  API that returns a fixed markdown answer, because his FastAPI app, Postgres and OpenAI key are not here. The
  rendering, the sanitising, the direction handling and the layout are the real thing; the answer text is not
  from his model.
- The Windows PowerShell steps themselves were not run on Windows.
