# VectorChat UI

A React + Vite + TypeScript front end for the VectorChat RAG API (`src/` in this repo).

Three screens:

- **Login / register** — stores the access token and the refresh token, refreshes once on a `401` and retries the request, signs out through `/api/v1/auth/logout`.
- **Workspace** — the projects this account may use, a question box, and the answer with the retrieved passages and their scores.
- **Admin** — every user with the admin flag, every project, and assigning or revoking a project for a user. The tab only exists for an admin account.

Arabic and English, RTL for Arabic, Arabic is the default. The language switch is in the header and the choice is remembered.

## Two endpoints this UI needs

The UI calls two routes that the four patches do not provide. They are in `vectorchat-ui-backend.patch` at the repo root and they are additive: no existing route changed behaviour.

| Route | Why |
| --- | --- |
| `POST /api/v1/nlp/index/search/{project_id}` | The search route takes its arguments as a request body, and a browser cannot send a body on a `GET`. This POST takes exactly the same body and returns exactly the same response. The `GET` is untouched. |
| `GET /api/v1/me/projects` | The workspace needs the list of projects the signed-in account may use. A normal user gets their assigned ids, an admin gets every project. |

`src/routes/nlp.py` was split so both search routes call one helper (`_run_search`), which is why the two cannot drift apart.

## Run it (PowerShell, Windows)

From the repo root, with the API already running:

```powershell
cd "F:\My Projects\Mini_RAG_APP"
conda activate mini-rag-app

# one time: the two endpoints above
git apply --check "$env:USERPROFILE\Downloads\vectorchat-ui-backend.patch"
git apply "$env:USERPROFILE\Downloads\vectorchat-ui-backend.patch"
python -m unittest discover -s tests -q      # expect: OK (180 tests)
# restart uvicorn in its own window, then confirm it answers:
curl.exe -s http://127.0.0.1:8000/api/v1/   # {"app_name":"mini-rag","app_version":"1.0.0"}

# the UI
cd ui
npm install
npm run dev
```

Open <http://localhost:5173>.

Node 18 or newer. `npm install` is the only install step; nothing else is added to the Python environment.

## Where the API is

The dev server proxies `/api` to `http://127.0.0.1:8000`, so the browser only ever talks to `localhost:5173` and there is no CORS involved. If the API runs somewhere else:

```powershell
$env:VITE_API_TARGET = "http://127.0.0.1:8001"
npm run dev
```

For a built bundle served from another origin, point the app straight at the API:

```powershell
$env:VITE_API_BASE_URL = "http://127.0.0.1:8000/api"
npm run build
```

`src/main.py` already allows any origin (`allow_origins=["*"]`, `allow_credentials=False`), so a direct cross-origin call works too. Nothing was added to CORS for this UI.

## Checks

```powershell
npm run typecheck   # tsc --noEmit
npm test            # vitest: 18 tests
npm run build       # typecheck + production build into dist/
```

## Layout

```
ui/
  src/
    api/client.ts       one fetch wrapper: token storage, single-flight refresh, one retry on 401
    api/auth.ts         login, register, logout
    api/admin.ts        the five admin routes
    api/nlp.ts          answer, search, index info, /me/projects
    components/Markdown.tsx  the answer as sanitised markdown, RTL-safe
    auth/session.tsx    who is signed in, and whether the account is an admin
    i18n/strings.ts     every Arabic and English string, keyed; `en` is typed against `ar`
    i18n/language.tsx   language state, <html lang/dir>, the t() helper
    pages/              LoginPage, WorkspacePage, AdminPage
    lib/                JWT payload read, error-to-sentence mapping, date formatting
```

## The answer is rendered as markdown

`src/components/Markdown.tsx` renders the answer through `react-markdown` + `remark-gfm` (CommonMark and the
GFM extensions: tables, task lists, bare links) and `rehype-sanitize` with its GitHub default schema. Raw HTML
is never parsed into elements, `javascript:` URLs are stripped, and every link opens in a new tab with
`rel="noopener noreferrer"`.

Direction is per block, not per page: headings, paragraphs, lists, quotes and the table wrapper carry
`dir="auto"`, so an Arabic answer reads RTL on the English UI and an English paragraph inside an Arabic answer
still reads LTR. Code is the exception: `pre` and `code` are forced to `dir="ltr"` with `unicode-bidi: isolate`,
because bidi mirroring reorders `a = (b)` and changes what the code says.

The retrieved source passages are still plain text. They are document excerpts, not model output: rendering
them as markdown would eat their own asterisks, numbered lines and blank lines.

Notes on behaviour worth knowing:

- The access token lives in `localStorage`, so a reload keeps the session. The refresh token is rotated by the API; the client keeps one refresh in flight at a time, because two refreshes racing on the same token would revoke each other.
- There is no "who am I" route, so the account is identified from the `email` claim in the access token, and admin status is decided by calling `GET /api/v1/admin/projects?page_size=1`: `200` means admin, `403 admin_only` means not.
- Every question costs two query embeddings: one for `/answer`, one for `/search`. The answer route does not return the retrieved chunks, so the passages have to be fetched separately. Adding the chunks to the answer response would halve that.
