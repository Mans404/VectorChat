# Evals

1. Copy `dataset.example.jsonl` to `dataset.jsonl` and write 30-50 questions from your own documents
   (about 70% answerable, 15% needing several passages, 15% unanswerable). Write `gold_answer` yourself.
   `gold_keys` are 1-3 SHORT, unique phrases (under ~60 chars) copied from the passage that answers the question.
   A retrieved chunk counts as a hit if it contains any of them (case and whitespace ignored).
2. Index your documents, then run: `python evals/run_retrieval.py --project-id 1 --label baseline --notes "chunk 100/20 k2"`
3. Change ONE thing (chunk size, threshold, ...), re-process + re-index, run again with a new label.
4. `results.csv` is your before/after table. Treat results from a small dataset as small-sample.

Unit tests for the metric code (no network): `python -m unittest discover -s tests`
