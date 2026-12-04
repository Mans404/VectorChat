# Evals

1. Copy `dataset.example.jsonl` to `dataset.jsonl` and write 30-50 questions from your own documents
   (about 70% answerable, 15% needing several passages, 15% unanswerable). Write `gold_answer` yourself.
   `gold_keys` are 1-3 SHORT, unique phrases (under ~60 chars) copied from the passage that answers the question.
   A retrieved chunk counts as a hit if it contains any of them (case and whitespace ignored).
2. Index your documents, then run: `python evals/run_retrieval.py --project-id 1 --label baseline --notes "chunk 100/20 k2"`
3. Change ONE thing (chunk size, threshold, ...), re-process + re-index, run again with a new label.
4. `results.csv` is your before/after table. Treat results from a small dataset as small-sample.

Unit tests for the metric code (no network): `python -m unittest discover -s tests`

## Heading eval for one project (Arabic documents)

`dataset_project3.jsonl` holds 30 questions on the project 3 document (`arabic_wiki_big.txt`, seven
Arabic Wikipedia articles joined into one file). 26 are answerable and carry `expected_heading`, the
heading path of the section that answers them (for example `مصر / الاقتصاد / الزراعة`); 4 are
unanswerable and should return nothing. Every expected heading was checked against the chunks the
chunker actually produces for that file.

```
python evals/run_heading_eval.py --dry-run                        # free: validates the dataset, no calls
python evals/run_heading_eval.py --project-id 3 --label batch2.1  # 30 query embeddings, well under 1 cent
```

A question is a hit when one of the top-k results is a chunk whose `metadata.heading` is that section
(strict path match after Arabic normalization; the run also prints a parent/child-tolerant hit@3, which
shows near misses where a section was split into sub-sections). Each run appends one row to
`evals/results_heading.csv`, so two runs with different labels give you the before/after table.

`--verify-headings path\to\document.txt` re-chunks a local copy of the document before running and warns
if an expected heading no longer exists (that means the dataset is stale, not that retrieval got worse).

Each result is printed with its similarity score, and every run ends with a `THRESHOLD` section: the
scores of the right sections, the top scores of the unanswerable questions, and what each candidate
`RETRIEVAL_SCORE_THRESHOLD` would keep (one row per change, with a suggested value). Use that to set the
threshold in `src/.env` from data instead of guessing. A threshold only decides when to return nothing;
it cannot recover a miss whose right chunk never ranked in the first place.

With hybrid search on, a result's `score` is a fused rank score (Reciprocal Rank Fusion), not a cosine
similarity: the cosine is reported as `dense_score` and the lexical strength as `lexical_score`. This
script reads `dense_score` when it is present, so the THRESHOLD section keeps meaning the same thing.
A chunk that only the lexical side found has no cosine and is shown as `lex 0.34` instead.
