# Mini RAG App
### Project Video: https://drive.google.com/file/d/19y1GB8OHxjgiEwCreOuBVBjDNYgjVPxM/view?usp=sharing

Mini RAG App is a FastAPI project that builds a simple Retrieval-Augmented Generation pipeline.
It uploads documents, splits them into chunks, creates embeddings, stores vectors in PostgreSQL (pgvector, default) or Qdrant, and uses the retrieved context to answer user questions with an LLM.

## What this project does

- Uploads text and PDF files for each project
- Stores file and chunk metadata in PostgreSQL
- Splits documents into smaller chunks
- Generates embeddings for each chunk
- Saves vectors in the vector store (pgvector or Qdrant)
- Retrieves the most relevant chunks for a query
- Builds a prompt from retrieved context and generates the final answer
- Measures retrieval quality with a heading-based evaluation (see [Evaluation](#evaluation))

## Flowchart

```mermaid
flowchart TD
    A["User uploads a file"] --> B["POST /api/v1/data/upload/{project_id}"]
    B --> C["Save file on disk"]
    C --> D["Save file metadata in PostgreSQL"]
    D --> E["POST /api/v1/data/process/{project_id}"]
    E --> F["Load TXT or PDF content"]
    F --> G["Split document into chunks"]
    G --> H["Save chunks in PostgreSQL"]
    H --> I["POST /api/v1/nlp/index/push/{project_id}"]
    I --> J["Create embeddings for each chunk"]
    J --> K["Store vectors in pgvector or Qdrant"]
    L["User asks a question"] --> M["POST /api/v1/nlp/index/answer/{project_id}"]
    M --> N["Embed the query"]
    N --> O["Search top-k similar chunks in the vector store"]
    O --> P["Build prompt with retrieved context"]
    P --> Q["LLM generates the answer"]
```

## How the project works

### 1. App startup

The app starts from [src/main.py](src/main.py). On startup it loads settings, creates the PostgreSQL engine (SQLAlchemy + asyncpg), creates the generation and embedding clients, connects to the vector store (pgvector or Qdrant, set by `VECTOR_DB_BACKEND`), and loads the prompt templates.

### 2. Upload stage

The upload endpoint is [POST /api/v1/data/upload/{project_id}](src/routes/data.py).
It validates the uploaded file, saves it on disk, and stores file metadata in PostgreSQL.

### 3. Processing stage

The processing endpoint is [POST /api/v1/data/process/{project_id}](src/routes/data.py).
It loads the saved file, reads TXT or PDF content, and splits the text into chunks using recursive character chunking.

### 4. Indexing stage

The indexing endpoint is [POST /api/v1/nlp/index/push/{project_id}](src/routes/nlp.py).
It reads the stored chunks, creates embeddings, and saves the vectors in the vector store (pgvector or Qdrant).

### 5. Question answering stage

The answer endpoint is [POST /api/v1/nlp/index/answer/{project_id}](src/routes/nlp.py).
It embeds the question, finds the most relevant chunks, builds a prompt from the retrieved context, and sends it to the LLM.

Retrieval keeps the dense (embedding) order. A keyword (BM25) match can be added after the dense results, but only when it passes the gate in [src/controllers/gate.py](src/controllers/gate.py).

When nothing relevant is retrieved, the endpoint returns a short "no relevant information" message instead of calling the LLM. If the question is mostly Arabic, that message is in Arabic. English questions keep the English message.

### 6. Evaluation

<a id="evaluation"></a>

Retrieval quality is measured with [evals/run_heading_eval.py](evals/run_heading_eval.py), which sends questions to a running API and checks which section of the document comes back. Details are also in `evals/README.md`.

**How it works**

- A dataset is a `.jsonl` file. Each line has a `question`, `answerable`, an `expected_heading` (the heading path of the section that should answer it, for example `A / B / C`) and a `gold_answer`.
- Datasets: `evals/dataset_project3.jsonl` (30 questions, used to calibrate the retrieval gate) and `evals/dataset_project3_heldout.jsonl` (20 new questions on other sections, written to test generalization).
- A question is a hit at rank k when one of the top-k results comes from the expected section (strict heading match).
- Metrics: hit@1, hit@3, hit@5 (share of answerable questions with a hit within that rank) and MRR (mean of 1 / rank of the first hit).
- Unanswerable questions are scored separately. The correct result for them is an empty result list.
- Each question costs one query embedding. A second call per question collects raw scores for the threshold table (`--no-raw` skips it). Nothing is generated and nothing is written to your data.

**Measured results**

Calibration set, 30 questions, project 3 (`arabic_wiki_big.txt`, 582 chunks, chunk size 800, overlap 150):

| Setup | hit@1 | hit@3 | hit@5 | MRR |
|---|---|---|---|---|
| Baseline, dense only, threshold 0.20 | 0.769 | 0.846 | 0.923 | 0.825 |
| Hybrid, threshold 0.36 | | 0.808 | | |
| Hybrid plus gate | 0.885 | 0.962 | 1.0 | 0.931 |

The gate was tuned on these 30 questions, so these numbers are optimistic.

Held-out set, 20 questions (15 answerable, 5 unanswerable), project 3, at the shipped threshold 0.42:

| hit@1 | hit@3 | hit@5 | MRR | Unanswerable returned nothing |
|---|---|---|---|---|
| 0.933 | 1.0 | 1.0 | 0.967 | 5 of 5 |

**Threshold decision (`RETRIEVAL_SCORE_THRESHOLD` = 0.42)**

On the held-out set, the raw top scores of the answerable questions run from 0.43 to 0.67. The raw top scores of the five unanswerable questions are 0.24, 0.40, 0.22, 0.36 and 0.37. A threshold of 0.42 sits between the two groups, so all 15 answerable questions are kept and all 5 unanswerable ones return nothing. A threshold of 0.44 would drop 2 of the 15 answerable questions. A threshold only trades a rare right answer against a junk answer, and it cannot fix a chunk that never ranked.

**Reproduce**

Start the API, make sure project 3 is indexed, then run, from the repo root:

```bash
python evals/run_heading_eval.py --dataset evals/dataset_project3.jsonl --project-id 3 --label calibration
python evals/run_heading_eval.py --dataset evals/dataset_project3_heldout.jsonl --project-id 3 --label heldout20
```

The full report is saved to `evals/last_run.txt` and a summary row is appended to `evals/results_heading.csv`. Add `--dry-run` to validate a dataset without sending anything.

## Tech stack

- FastAPI
- PostgreSQL (SQLAlchemy + asyncpg) with pgvector, or Qdrant
- OpenAI and Cohere SDKs
- LangChain loaders and text splitters
- PyMuPDF for PDF reading
- Uvicorn

## Main libraries

See [src/requirements.txt](src/requirements.txt) for the full list.
The main runtime dependencies are FastAPI, SQLAlchemy with asyncpg, pgvector, Qdrant Client, LangChain, PyMuPDF, OpenAI, and Cohere.

## Configuration

The app reads its settings from [src/helpers/config.py](src/helpers/config.py) and an `.env` file.

Typical settings include:

- `POSTGRES_USERNAME`
- `POSTGRES_PASSWORD`
- `POSTGRES_HOST`
- `POSTGRES_PORT`
- `POSTGRES_MAIN_DB`
- `GENERATION_BACKEND`
- `EMBEDDING_BACKEND`
- `OPENAI_API_KEY`
- `OPENAI_API_URL`
- `COHERE_API_KEY`
- `GENERATION_MODEL_NAME`
- `EMBEDDING_MODEL_NAME`
- `EMBEDDING_MODEL_SIZE`
- `VECTOR_DB_BACKEND`
- `VECTOR_DB_PATH`
- `RETRIEVAL_SCORE_THRESHOLD` (minimum cosine similarity to keep a result; the code default is 0.20, the evaluation above used 0.42)

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r src/requirements.txt
```

## Run locally

```bash
uvicorn src.main:app --reload
```

## API endpoints

- `POST /api/v1/data/upload/{project_id}` - upload a document
- `POST /api/v1/data/process/{project_id}` - split the document into chunks
- `POST /api/v1/nlp/index/push/{project_id}` - index chunks into the vector store (pgvector or Qdrant)
- `GET /api/v1/nlp/index/info/{project_id}` - show vector collection info
- `GET /api/v1/nlp/index/search/{project_id}` - search similar chunks. The JSON body takes `text`, an optional `top_k` and an optional `score_threshold` (0.0 to 1.0). When `score_threshold` is absent, `RETRIEVAL_SCORE_THRESHOLD` applies.
- `POST /api/v1/nlp/index/answer/{project_id}` - generate an answer from retrieved context

## Project structure

```text
src/
 main.py
 controllers/    NLP controller, plus chunking.py, fusion.py, gate.py, lexical.py
 helpers/
 models/
 routes/
 stores/
 utils/          arabic.py (Arabic text normalization and language check)
evals/           heading-based retrieval evaluation and datasets
tests/           unit tests
```

- `controllers/chunking.py` splits documents into chunks.
- `controllers/lexical.py` builds the BM25 keyword index over a project's chunks.
- `controllers/fusion.py` holds the reciprocal rank fusion helper from the first hybrid version. The current retrieval path uses the gate instead, so it is not called by the controller.
- `controllers/gate.py` decides when a keyword match may be added to the dense results.
- `utils/arabic.py` normalizes Arabic text for embedding and detects whether a question is Arabic.

## Short walkthrough

If you want to explain the project in a few words, use this flow:

1. Upload a file
2. Process it into chunks
3. Create embeddings
4. Store vectors in the vector store (pgvector or Qdrant)
5. Retrieve relevant chunks
6. Generate the final answer

## Notes

- The project supports both text and PDF documents.
- Chunk size and overlap can be adjusted during processing (defaults: 800 / 150 characters).
- Retrieval fetches a wider candidate set, filters by cosine similarity (`RETRIEVAL_SCORE_THRESHOLD`), removes duplicates and returns `top_k` (default 5).
- Retrieval evals live in `evals/` (see `evals/README.md`); metric unit tests: `python -m unittest discover -s tests`.
- The answer generation step uses retrieved context, so it behaves like a classic RAG app.
