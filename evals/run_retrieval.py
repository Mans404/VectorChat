"""Retrieval eval against a RUNNING VectorChat API.

Each question triggers one query-embedding call (tiny cost with text-embedding-3-small).
Nothing is generated and nothing is written to your data.

Usage (from the repo root, API already running and the project already indexed):
  python evals/run_retrieval.py --project-id 1 --label baseline_100_20_k2 --top-k 10
Output: prints a summary and appends one row to evals/results.csv
"""
import argparse, csv, json, os, subprocess, sys, time, urllib.request, urllib.error

sys.path.insert(0, os.path.dirname(__file__))
from metrics import first_hit_rank, summarize  # noqa: E402


def search(base_url, project_id, text, top_k, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        f"{base_url}/api/v1/nlp/index/search/{project_id}",
        data=json.dumps({"text": text, "top_k": top_k}).encode("utf-8"),
        headers=headers,
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8")).get("results", [])
    except urllib.error.HTTPError as e:
        if e.code == 404:  # API returns 404 when nothing passes the score threshold
            return []
        raise


def git_commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--project-id", type=int, required=True)
    ap.add_argument("--dataset", default=os.path.join(os.path.dirname(__file__), "dataset.jsonl"))
    ap.add_argument("--top-k", type=int, default=10)
    ap.add_argument("--label", required=True, help="short name of this configuration, e.g. chunk800_k5")
    ap.add_argument("--token", default=os.environ.get("VECTORCHAT_TOKEN", ""),
                    help="JWT access token from POST /api/v1/auth/login (or set VECTORCHAT_TOKEN)")
    ap.add_argument("--notes", default="", help="chunk size, overlap, threshold, model...")
    args = ap.parse_args()

    rows, details = [], []
    with open(args.dataset, encoding="utf-8") as f:
        items = [json.loads(l) for l in f if l.strip() and not l.lstrip().startswith("//")]
    for it in items:
        results = search(args.base_url, args.project_id, it["question"], args.top_k, token=args.token)
        texts = [r.get("text", "") for r in results]
        answerable = bool(it.get("answerable", True))
        rank = first_hit_rank(texts, it.get("gold_keys", [])) if answerable else None
        rows.append({"answerable": answerable, "rank": rank, "n_results": len(results)})
        details.append({"q": it["question"], "answerable": answerable, "rank": rank, "n_results": len(results)})

    summary = summarize(rows)
    print(json.dumps(summary, indent=2))
    misses = [d for d in details if d["answerable"] and d["rank"] is None]
    print(f"\nMisses ({len(misses)}):")
    for d in misses:
        print(" -", d["q"], "(no results)" if d["n_results"] == 0 else "(results returned, gold not in them)")

    out = os.path.join(os.path.dirname(__file__), "results.csv")
    new = not os.path.exists(out)
    with open(out, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "commit", "label", "notes", "top_k", *summary.keys()])
        w.writerow([time.strftime("%Y-%m-%d %H:%M"), git_commit(), args.label, args.notes, args.top_k, *summary.values()])
    print(f"\nAppended to {out}")


if __name__ == "__main__":
    main()
