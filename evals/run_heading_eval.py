"""Heading-based retrieval eval for ONE indexed project, against a RUNNING VectorChat API.

Every question costs one query embedding (fractions of a cent with text-embedding-3-small).
Nothing is generated, nothing is written to your data.

The dataset (evals/dataset_project3.jsonl) stores, for each question, the heading path of the section
that should answer it (e.g. "مصر / الاقتصاد / الزراعة"). A question counts as a hit when one of the
top-k results is a chunk from that section. Answerable and unanswerable questions are scored separately.

Usage (repo root, API running, project already indexed):
  python evals/run_heading_eval.py --project-id 3 --label batch2.1_800_150
  python evals/run_heading_eval.py --dry-run          # validate the dataset only, no network, no cost
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
from metrics import (  # noqa: E402
    best_threshold,
    heading_match,
    heading_rank,
    summarize,
    sweep_rows,
    threshold_sweep,
)

HERE = os.path.dirname(os.path.abspath(__file__))
_LINES = []


def say(msg=""):
    """Print, and keep the line for last_run.txt (Windows consoles often cannot render Arabic)."""
    print(msg)
    _LINES.append(str(msg))


def flush_report():
    path = os.path.join(HERE, "last_run.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(_LINES) + "\n")
    say(f"\nFull report saved to {path} (open it in Notepad if the Arabic looks garbled above)")


def _get(url, body, headers):
    req = urllib.request.Request(url, data=body, headers=headers or {}, method="GET")
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.loads(resp.read().decode("utf-8")).get("results") or []


def search(base_url, project_id, text, top_k, score_threshold=None, token=None):
    """One search call. Returns the results list ([] when the API answers 404 = nothing passed the threshold).
    score_threshold=None uses the server's RETRIEVAL_SCORE_THRESHOLD; 0.0 asks for the raw top results."""
    url = f"{base_url.rstrip('/')}/api/v1/nlp/index/search/{project_id}"
    payload = {"text": text, "top_k": top_k}
    if score_threshold is not None:
        payload["score_threshold"] = score_threshold
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        return _get(url, body, headers)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return []
        if e.code in (400, 422):
            # some servers/proxies drop a GET body: retry with query parameters
            q = urllib.parse.urlencode(payload)
            return _get(f"{url}?{q}", None, None)
        raise


def similarity(result, hybrid):
    """The cosine similarity of a result. With hybrid search on, a lexical rescue carries no cosine (it
    is reported as lexical_score instead), so "score" is only used when hybrid is off."""
    if hybrid:
        value = result.get("dense_score")
        return float(value) if value is not None else None
    return float(result.get("score") or 0.0)


def load_dataset(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip() and not line.lstrip().startswith("//")]


def validate(items):
    """Cheap sanity checks that catch a broken dataset before spending anything."""
    problems = []
    seen = set()
    for i, it in enumerate(items, start=1):
        if not it.get("question"):
            problems.append(f"item {i}: empty question")
        elif it["question"] in seen:
            problems.append(f"item {i}: duplicate question")
        seen.add(it.get("question"))
        if it.get("answerable", True) and not it.get("expected_heading"):
            problems.append(f"item {i}: answerable but no expected_heading")
        if not it.get("answerable", True) and it.get("expected_heading"):
            problems.append(f"item {i}: unanswerable but has expected_heading")
    return problems


def verify_headings(items, file_path, chunk_size=800, overlap=150):
    """Re-chunk a local copy of the document and check every expected heading still exists."""
    sys.path.insert(0, os.path.join(HERE, "..", "src"))
    from controllers.chunking import chunk_text_structured  # noqa: E402

    with open(file_path, encoding="utf-8") as f:
        chunks = chunk_text_structured(f.read(), chunk_size, overlap)
    known = {h for _, h in chunks}
    missing = sorted({it["expected_heading"] for it in items
                      if it.get("expected_heading") and it["expected_heading"] not in known})
    say(f"\nHeading check against {file_path}: {len(known)} distinct headings in {len(chunks)} chunks")
    if missing:
        say(f"{len(missing)} expected heading(s) not found (dataset is stale for this file):")
        for h in missing:
            say("  -", h)
    else:
        say("All expected headings exist in this file.")
    return missing


def git_commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--project-id", type=int, default=3)
    ap.add_argument("--dataset", default=os.path.join(HERE, "dataset_project3.jsonl"))
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--label", default="project3", help="short name of this run, e.g. batch2.1_800_150")
    ap.add_argument("--notes", default="")
    ap.add_argument("--threshold-note", default="read from src/.env",
                    help="what the app currently uses, printed in the report")
    ap.add_argument("--token", default=os.environ.get("VECTORCHAT_TOKEN", ""),
                    help="JWT access token from POST /api/v1/auth/login (or set VECTORCHAT_TOKEN)")
    ap.add_argument("--no-raw", action="store_true",
                    help="skip the second (raw score) call per question: halves the cost, but no threshold sweep")
    ap.add_argument("--dry-run", action="store_true", help="validate the dataset only: no network, no cost")
    ap.add_argument("--verify-headings", metavar="FILE",
                    help="re-chunk a local copy of the document and check the expected headings still exist")
    args = ap.parse_args()

    items = load_dataset(args.dataset)
    problems = validate(items)
    if problems:
        say("Dataset problems:")
        for p in problems:
            say("  -", p)
        return 1

    n_ans = sum(1 for it in items if it.get("answerable", True))
    say(f"{len(items)} questions ({n_ans} answerable, {len(items) - n_ans} unanswerable) from {args.dataset}")
    if args.verify_headings:
        verify_headings(items, args.verify_headings)
    if args.dry_run:
        say("Dry run: dataset is valid, nothing was sent. Remove --dry-run to run it "
            f"(cost: {len(items) * (1 if args.no_raw else 2)} query embeddings, well under 1 cent).")
        flush_report()
        return 0

    rows, details, sweep_items = [], [], []
    say(f"\nproject {args.project_id} @ {args.base_url}, top_k={args.top_k}\n")
    for n, it in enumerate(items, start=1):
        results = search(args.base_url, args.project_id, it["question"], args.top_k, token=args.token)
        headings = [(r.get("metadata") or {}).get("heading") for r in results]
        hybrid = any("dense_score" in r for r in results)
        scores = [similarity(r, hybrid) for r in results]
        dense_only_scores = [s for s in scores if s is not None]
        top_score = max(dense_only_scores) if dense_only_scores else None
        answerable = bool(it.get("answerable", True))
        expected = it.get("expected_heading")
        rank = heading_rank(headings, expected) if answerable else None
        rank_lenient = heading_rank(headings, expected, tolerant=True) if answerable else None
        hit_score = None
        hit_lexical = None
        if answerable:
            matching = [scores[i] for i, h in enumerate(headings)
                        if heading_match(h, expected) and scores[i] is not None]
            hit_score = max(matching) if matching else None
            rescued = [float(r.get("lexical_score") or 0.0) for h, r in zip(headings, results)
                       if heading_match(h, expected) and r.get("dense_score") is None]
            hit_lexical = max(rescued) if rescued else None
        raw_ok, raw_top, raw_hit = False, None, None
        if not args.no_raw:
            # same question again with score_threshold=0: true cosine scores whatever the server is set to
            raw = search(args.base_url, args.project_id, it["question"], args.top_k,
                         score_threshold=0.0, token=args.token)
            raw_headings = [(r.get("metadata") or {}).get("heading") for r in raw]
            raw_scores = [similarity(r, any("dense_score" in r for r in raw)) for r in raw]
            known = [s for s in raw_scores if s is not None]
            raw_ok = bool(known)
            raw_top = max(known) if known else None
            if answerable:
                match = [s for h, s in zip(raw_headings, raw_scores) if heading_match(h, expected) and s is not None]
                raw_hit = max(match) if match else None
        sweep_items.append({"answerable": answerable, "raw_ok": raw_ok, "raw_top": raw_top, "raw_hit": raw_hit,
                            "lexical_hit": bool(answerable and hit_lexical is not None)})
        rows.append({"answerable": answerable, "rank": rank, "n_results": len(results),
                     "hit_score": hit_score, "top_score": top_score})
        details.append({"n": n, "question": it["question"], "answerable": answerable,
                        "expected": expected, "rank": rank, "rank_lenient": rank_lenient,
                        "n_results": len(results), "headings": headings, "scores": scores, "hybrid": hybrid,
                        "hit_score": hit_score, "top_score": top_score})
        if answerable:
            if rank:
                verdict = f"hit@{rank}"
            elif rank_lenient:
                verdict = f"hit@{rank_lenient}(parent)"
            else:
                verdict = "MISS"
            shown_score = f" ({hit_score:.2f})" if hit_score is not None else ""
            if hit_score is None and hit_lexical is not None:
                shown_score = f" (lex {hit_lexical:.2f})"      # found by the lexical side, no cosine
            say(f"{n:>2}. {verdict:<14} {expected}{shown_score}")
            if not rank:
                say(f"    Q: {it['question']}")
                shown = []
                for result, heading, score in zip(results[:3], headings[:3], scores[:3]):
                    label = heading or "(no heading)"
                    if score is None:
                        shown.append(f"{label} lex {(result.get('lexical_score') or 0):.2f}")
                    else:
                        shown.append(f"{label} {score:.2f}")
                shown = shown or ["(no results)"]
                say("    top: " + " | ".join(shown))
        else:
            status = "empty (ok)" if not results else f"returned {len(results)}"
            say(f"{n:>2}. {status:<14} (unanswerable)")

    summary = summarize(rows, ks=(1, 3, 5))
    lenient = [d for d in details if d["answerable"] and d["rank_lenient"]]
    hit3_lenient = round(sum(1 for d in lenient if d["rank_lenient"] <= 3) / n_ans, 4) if n_ans else None
    summary["hit@3_parent_or_child"] = hit3_lenient

    say("\nSUMMARY (strict heading match)")
    say(f"  hit@1 {summary['hit@1']}   hit@3 {summary['hit@3']}   hit@5 {summary['hit@5']}   MRR {summary['mrr']}")
    say(f"  hit@3 counting parent/child sections too: {hit3_lenient}")
    say(f"  unanswerable that returned nothing: {summary['correct_empty_on_unanswerable']}")
    say(f"  answerable that returned nothing (threshold too high?): {summary['wrongly_empty_on_answerable']}")

    misses = [d for d in details if d["answerable"] and not d["rank"]]
    if misses:
        say(f"\nMisses ({len(misses)}):")
        for d in misses:
            why = "no results above threshold" if d["n_results"] == 0 else "wrong sections returned"
            say(f"  - {d['question']}  [{why}]  expected: {d['expected']}")

    sweep_in, supported = sweep_rows(sweep_items)
    say("\nTHRESHOLD (server RETRIEVAL_SCORE_THRESHOLD is " + str(args.threshold_note) + ")")
    if not supported:
        why = ("skipped (--no-raw)" if args.no_raw else
               "at least one raw call returned no scores (is the server running the new score_threshold code?)")
        say("  No threshold sweep: it needs raw scores, and they are not available: " + why + ".")
        say("  The results above reflect the server's own threshold only; nothing here suggests a new value.")
    else:
        sweep = threshold_sweep(sweep_in)
        best = best_threshold(sweep)
        say("  (sweep uses raw scores from a second call with score_threshold=0, so it is valid at every threshold;")
        say("   the per-question results above are from the server's normal threshold)")
        known = [r for r in sweep_in if r["answerable"] and r["hit_score"] is not None]
        unknown = [r for r in sweep_in if r["answerable"] and r["hit_score"] is None]
        real = [r["hit_score"] for r in known if r["hit_score"] < 90]
        if real:
            say(f"  right section found in top-{args.top_k}: {len(known)}/{n_ans} "
                f"(cosine {min(real):.2f} to {max(real):.2f})")
        if unknown:
            say(f"  right section never in the raw top-{args.top_k}: {len(unknown)} (lost at every threshold)")
        for d, r in zip(items, sweep_in):
            if not d.get("answerable", True):
                top = f"{r['top_score']:.2f}" if r["top_score"] is not None else "no results"
                say(f"  unanswerable raw top score: {top}  {d['question']}")
        say("\n  threshold  hits kept  junk kept  margin   (one row per change)")
        previous = None
        for c in sweep:
            key = (c["hits_kept"], c["junk_kept"])
            if key == previous:
                continue
            previous = key
            mark = "  <== suggested" if c["threshold"] == best["threshold"] else ""
            say(f"  {c['threshold']:>9.2f}  {c['hits_kept']:>9}/{c['n_answerable']}  "
                f"{c['junk_kept']:>8}/{c['n_unanswerable']}  {c['margin']:>6.2f}{mark}")
        say(f"\n  suggested RETRIEVAL_SCORE_THRESHOLD = {best['threshold']:.2f} "
            f"(keeps {best['hits_kept']}/{best['n_answerable']} hits, {best['junk_kept']}/{best['n_unanswerable']} junk)")
        say("  measured on this dataset only; several thresholds can tie, the lowest is suggested. A threshold cannot "
            "recover a miss whose right chunk never ranked, it only stops junk answers")

    flush_report()

    out = os.path.join(HERE, "results_heading.csv")
    new = not os.path.exists(out)
    with open(out, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "commit", "label", "notes", "project_id", "top_k", *summary.keys()])
        w.writerow([time.strftime("%Y-%m-%d %H:%M"), git_commit(), args.label, args.notes,
                    args.project_id, args.top_k, *summary.values()])
    say(f"\nAppended to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
