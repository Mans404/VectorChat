"""End-to-end auth check against a running API: register, login, no token, bad token, refresh, logout.

    python scripts/auth_smoke.py --email you@example.com --password secret123 --project-id 3

Creates two accounts (yours and a throwaway second one). Documents are no longer shared: a fresh account has no
projects, so the second user must get 404 project_not_found on the project. Assignments are covered by
scripts/project_access_smoke.py.
Cost: one query embedding.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request


def call(method, url, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8")
        try:
            return error.code, json.loads(raw or "{}")
        except ValueError:
            return error.code, {"raw": raw}


def second_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local}+second@{domain or 'example.com'}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--email", default="dev@example.com")
    parser.add_argument("--password", default="secret123")
    parser.add_argument("--project-id", type=int, default=3)
    parser.add_argument("--question", default="مين طوّر خوارزمية الانتشار الخلفي؟")
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    search_url = f"{base}/api/v1/nlp/index/search/{args.project_id}"
    question = {"text": args.question, "top_k": 5}
    failures = []

    def report(label, ok, detail):
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}: {detail}")
        if not ok:
            failures.append(label)

    print("1. accounts")
    status, body = call("POST", f"{base}/api/v1/auth/register", {"email": args.email, "password": args.password})
    report("register owner", status in (201, 409), f"HTTP {status} {body.get('signal', body)}")

    status, body = call("POST", f"{base}/api/v1/auth/login", {"email": args.email, "password": args.password})
    owner_token = body.get("access_token")
    report("login owner", status == 200 and bool(owner_token), f"HTTP {status}, token {'yes' if owner_token else 'no'}")

    other = second_email(args.email)
    status, body = call("POST", f"{base}/api/v1/auth/register", {"email": other, "password": args.password})
    report("register second user", status in (201, 409), f"{other}: HTTP {status} {body.get('signal', body)}")

    status, body = call("POST", f"{base}/api/v1/auth/login", {"email": other, "password": args.password})
    other_token = body.get("access_token")
    report("login second user", status == 200 and bool(other_token), f"HTTP {status}")

    print("2. the bearer dependency")
    status, _ = call("GET", search_url, question)
    report("search with no token", status == 401, f"HTTP {status}")

    status, _ = call("GET", search_url, question, token="not-a-real-token")
    report("search with a bad token", status == 401, f"HTTP {status}")

    status, body = call("POST", f"{base}/api/v1/auth/login", {"email": args.email, "password": "wrong-password"})
    report("login with a wrong password", status == 401, f"HTTP {status}")

    print("3. project access")
    status, body = call("GET", search_url, question, token=owner_token)
    kept = len(body.get("results", []) or [])
    report("first user searches the project (200 if assigned or admin, else 404)",
           status in (200, 404), f"HTTP {status}, {kept} result(s)")

    status, body = call("GET", search_url, question, token=other_token)
    report("a fresh account with no assignment gets project_not_found",
           status == 404 and body.get("signal") == "project_not_found",
           f"HTTP {status} {body.get('signal', body)}")

    print("4. refresh tokens and logout")
    _, body = call("POST", f"{base}/api/v1/auth/login", {"email": args.email, "password": args.password})
    session_one = body.get("refresh_token")
    _, body = call("POST", f"{base}/api/v1/auth/login", {"email": args.email, "password": args.password})
    session_two = body.get("refresh_token")
    report("login returns a refresh token", bool(session_one) and bool(session_two),
           "two sessions opened")

    status, body = call("POST", f"{base}/api/v1/auth/refresh", {"refresh_token": session_one})
    rotated = body.get("refresh_token")
    report("refresh returns a new pair", status == 200 and bool(rotated) and rotated != session_one,
           f"HTTP {status}, token rotated: {bool(rotated) and rotated != session_one}")

    status, body = call("POST", f"{base}/api/v1/auth/refresh", {"refresh_token": session_one})
    report("the rotated token cannot be used twice", status == 401,
           f"HTTP {status} {body.get('signal', body)}")

    status, body = call("POST", f"{base}/api/v1/auth/logout", {"refresh_token": rotated})
    report("logout revokes the token", status == 200, f"HTTP {status} {body.get('signal', body)}")

    status, body = call("POST", f"{base}/api/v1/auth/refresh", {"refresh_token": rotated})
    report("a logged-out token cannot be refreshed", status == 401, f"HTTP {status}")

    status, body = call("POST", f"{base}/api/v1/auth/refresh", {"refresh_token": session_two})
    report("the other session is untouched", status == 200, f"HTTP {status}")

    status, body = call("POST", f"{base}/api/v1/auth/logout-all")
    report("logout-all needs a token", status == 401, f"HTTP {status}")

    print()
    if failures:
        print(f"{len(failures)} check(s) failed: {', '.join(failures)}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
