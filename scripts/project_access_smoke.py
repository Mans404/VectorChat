"""End-to-end check of per-user project access against a running API.

    python scripts/make_admin.py --email admin@example.com          (once, sets the flag in the database)
    python scripts/project_access_smoke.py --admin-email admin@example.com --admin-password secret123

Registers both accounts if they do not exist yet, then walks the whole rule: a fresh user is refused, the admin
assigns a project, the user gets in, the admin takes it away, the user is refused again. Also checks that a
non-admin is refused by the admin endpoints.

Pick a --project-id that already has indexed content (one you have run /api/v1/nlp/index/push for at least once).
On an empty project the assigned user's search answers 404 no_results_found, which is access granted but nothing
to retrieve, and the "can search it now" check would fail for that reason rather than for a permission problem.
Cost: three query embeddings.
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--admin-email", default="admin@example.com")
    parser.add_argument("--admin-password", default="secret123")
    parser.add_argument("--user-email", default="user@example.com")
    parser.add_argument("--user-password", default="secret123")
    parser.add_argument("--project-id", type=int, default=3)
    parser.add_argument("--other-project-id", type=int, default=None,
                        help="optional second project the user must still be refused")
    parser.add_argument("--question", default="مين طوّر خوارزمية الانتشار الخلفي؟")
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    question = {"text": args.question, "top_k": 5}
    failures = []

    def report(label, ok, detail):
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}: {detail}")
        if not ok:
            failures.append(label)

    def search(project_id, token):
        return call("GET", f"{base}/api/v1/nlp/index/search/{project_id}", question, token=token)

    def session(email, password):
        call("POST", f"{base}/api/v1/auth/register", {"email": email, "password": password})
        status, body = call("POST", f"{base}/api/v1/auth/login", {"email": email, "password": password})
        return status, body.get("access_token")

    print("1. accounts")
    status, admin_token = session(args.admin_email, args.admin_password)
    report("admin login", status == 200 and bool(admin_token), f"HTTP {status}")
    status, user_token = session(args.user_email, args.user_password)
    report("user login", status == 200 and bool(user_token), f"HTTP {status}")
    if not admin_token or not user_token:
        print("cannot continue without two tokens")
        return 1

    print("2. the admin flag")
    status, body = call("GET", f"{base}/api/v1/admin/users", token=admin_token)
    if status == 403:
        print(f"  [FAIL] admin endpoints: HTTP 403, run: python scripts/make_admin.py --email {args.admin_email}")
        return 1
    report("admin lists users", status == 200, f"HTTP {status}, {body.get('total', '?')} user(s)")
    if status != 200:
        return 1

    admin_row = next((row for row in body.get("users", []) if row.get("email", "").lower() == args.admin_email.lower()), None)
    user_row = next((row for row in body.get("users", []) if row.get("email", "").lower() == args.user_email.lower()), None)
    report("admin flag is set on the admin account", bool(admin_row and admin_row.get("is_admin")),
           f"is_admin={admin_row.get('is_admin') if admin_row else 'user not found'}")
    report("the user account is not an admin", bool(user_row and not user_row.get("is_admin")),
           f"is_admin={user_row.get('is_admin') if user_row else 'user not found'}")
    if not user_row:
        return 1
    user_id = user_row["user_id"]

    status, body = call("GET", f"{base}/api/v1/admin/users", token=user_token)
    report("a non-admin is refused by the admin endpoints", status == 403, f"HTTP {status}")

    print("3. access before any assignment")
    status, body = search(args.project_id, user_token)
    report("the user is refused the project", status == 404 and body.get("signal") == "project_not_found",
           f"HTTP {status} {body.get('signal', body)}")

    if args.other_project_id:
        status, body = search(args.other_project_id, user_token)
        report("and refused a second project too", status == 404, f"HTTP {status}")

    print("4. the admin assigns the project")
    status, body = call("POST", f"{base}/api/v1/admin/users/{user_id}/projects/{args.project_id}", token=admin_token)
    report("assign", status == 201, f"HTTP {status} {body.get('signal', body)}, "
                                    f"project_exists={body.get('project_exists')}")
    if status != 201:
        return 1

    status, body = search(args.project_id, user_token)
    results = len(body.get("results", []) or [])
    report("the user can search it now", status == 200,
           f"HTTP {status} {body.get('signal', '')}, {results} result(s)")

    status, body = call("GET", f"{base}/api/v1/admin/users/{user_id}/projects", token=admin_token)
    report("the assignment is listed", status == 200 and args.project_id in body.get("projects", []),
           f"HTTP {status}, projects={body.get('projects')}")

    status, body = search(args.project_id, admin_token)
    report("the admin reaches it without an assignment", status == 200, f"HTTP {status}")

    print("5. the admin takes it away")
    status, body = call("DELETE", f"{base}/api/v1/admin/users/{user_id}/projects/{args.project_id}", token=admin_token)
    report("revoke", status == 200 and body.get("revoked") == 1, f"HTTP {status} revoked={body.get('revoked')}")

    status, body = search(args.project_id, user_token)
    report("the user is refused again", status == 404 and body.get("signal") == "project_not_found",
           f"HTTP {status} {body.get('signal', body)}")

    print()
    if failures:
        print(f"{len(failures)} check(s) failed: {', '.join(failures)}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
