"""Per-user project access: an admin hands out projects, and everyone else sees 404 until they get one."""
import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:                                     # `python -m unittest discover -s tests`
    import test_auth as harness
except ImportError:                      # `python -m unittest discover` from the repo root
    from tests import test_auth as harness

import httpx  # noqa: E402


class ProjectAccessTest(unittest.TestCase):
    def setUp(self):
        harness.USERS.clear()
        harness.PROJECTS.clear()
        harness.ASSETS.clear()
        harness.REFRESH_ROWS.clear()
        harness.USER_PROJECTS.clear()
        self.app = harness.build_app()
        self.register("admin@example.com")
        self.register("a@example.com")
        self.register("b@example.com")
        self.make_admin("admin@example.com")

    # ---------------- helpers ----------------

    def call(self, method, url, **kwargs):
        async def go():
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                return await client.request(method, url, **kwargs)

        return asyncio.run(go())

    def register(self, email, password="secret123"):
        return self.call("POST", "/api/v1/auth/register", json={"email": email, "password": password})

    def login(self, email, password="secret123"):
        return self.call("POST", "/api/v1/auth/login", json={"email": email, "password": password})

    def token(self, email, password="secret123"):
        return self.login(email, password).json()["access_token"]

    def make_admin(self, email):
        harness.USERS[email].is_admin = True

    def user_id(self, email):
        return harness.USERS[email].user_id

    def auth(self, token):
        return {"Authorization": f"Bearer {token}"} if token else {}

    def search(self, project_id, token, text="مين طوّر الانتشار الخلفي؟"):
        return self.call("GET", f"/api/v1/nlp/index/search/{project_id}",
                         json={"text": text, "top_k": 5}, headers=self.auth(token))

    def info(self, project_id, token):
        return self.call("GET", f"/api/v1/nlp/index/info/{project_id}", headers=self.auth(token))

    def push(self, project_id, token):
        return self.call("POST", f"/api/v1/nlp/index/push/{project_id}", json={"do_reset": 0},
                         headers=self.auth(token))

    def answer(self, project_id, token):
        return self.call("POST", f"/api/v1/nlp/index/answer/{project_id}",
                         json={"text": "مين طوّر الانتشار الخلفي؟", "top_k": 5}, headers=self.auth(token))

    def process(self, project_id, token):
        return self.call("POST", f"/api/v1/data/process/{project_id}",
                         json={"chunk_size": 100, "overlap_size": 10, "do_reset": 0}, headers=self.auth(token))

    def upload(self, project_id, token):
        return self.call("POST", f"/api/v1/data/upload/{project_id}",
                         files={"file": ("a.txt", b"hello", "text/plain")}, headers=self.auth(token))

    def assign(self, user_id, project_id, token=None):
        token = token or self.token("admin@example.com")
        return self.call("POST", f"/api/v1/admin/users/{user_id}/projects/{project_id}", headers=self.auth(token))

    def revoke(self, user_id, project_id, token=None):
        token = token or self.token("admin@example.com")
        return self.call("DELETE", f"/api/v1/admin/users/{user_id}/projects/{project_id}", headers=self.auth(token))

    def user_projects(self, user_id, token=None):
        token = token or self.token("admin@example.com")
        return self.call("GET", f"/api/v1/admin/users/{user_id}/projects", headers=self.auth(token))

    # ---------------- a new user has nothing ----------------

    def test_a_new_user_gets_project_not_found_on_every_project_route(self):
        harness.PROJECTS[1] = True
        token = self.token("a@example.com")
        calls = {
            "search": self.search(1, token),
            "info": self.info(1, token),
            "push": self.push(1, token),
            "answer": self.answer(1, token),
            "process": self.process(1, token),
            "upload": self.upload(1, token),
        }
        for label, response in calls.items():
            self.assertEqual(response.status_code, 404, label)
            self.assertEqual(response.json()["signal"], "project_not_found", label)

    def test_an_unassigned_project_answers_exactly_like_a_missing_one(self):
        harness.PROJECTS[1] = True                     # 1 exists, 99 does not
        token = self.token("a@example.com")
        existing, missing = self.search(1, token), self.search(99, token)
        self.assertEqual(existing.status_code, missing.status_code)
        self.assertEqual(existing.json(), missing.json())

    def test_a_refused_project_is_not_created_as_a_side_effect(self):
        token = self.token("a@example.com")
        self.assertEqual(self.upload(4, token).status_code, 404)
        self.assertEqual(self.search(4, token).status_code, 404)
        self.assertNotIn(4, harness.PROJECTS)

    # ---------------- assignment gives access ----------------

    def test_admin_assigns_a_project_and_then_the_user_can_search_it(self):
        harness.PROJECTS[1] = True
        user_id, token = self.user_id("a@example.com"), self.token("a@example.com")
        self.assertEqual(self.search(1, token).status_code, 404)

        response = self.assign(user_id, 1)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["signal"], "project_assigned")
        self.assertFalse(response.json()["already_assigned"])

        allowed = self.search(1, token)
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(len(allowed.json()["results"]), 1)   # 0.30 is below 0.42

    def test_revoking_the_assignment_takes_access_away(self):
        harness.PROJECTS[1] = True
        user_id, token = self.user_id("a@example.com"), self.token("a@example.com")
        self.assign(user_id, 1)
        self.assertEqual(self.search(1, token).status_code, 200)

        response = self.revoke(user_id, 1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["signal"], "project_assignment_removed")
        self.assertEqual(response.json()["revoked"], 1)

        self.assertEqual(self.search(1, token).status_code, 404)

    def test_access_is_per_project_not_all_or_nothing(self):
        harness.PROJECTS[1] = True
        harness.PROJECTS[2] = True
        user_id, token = self.user_id("a@example.com"), self.token("a@example.com")
        self.assign(user_id, 1)

        self.assertEqual(self.search(1, token).status_code, 200)
        self.assertEqual(self.search(2, token).status_code, 404)

    def test_one_users_assignment_does_not_open_the_project_for_another(self):
        harness.PROJECTS[1] = True
        self.assign(self.user_id("a@example.com"), 1)
        self.assertEqual(self.search(1, self.token("a@example.com")).status_code, 200)
        self.assertEqual(self.search(1, self.token("b@example.com")).status_code, 404)

    def test_an_assignment_does_not_replace_the_bearer_gate(self):
        harness.PROJECTS[1] = True
        self.assign(self.user_id("a@example.com"), 1)
        self.assertEqual(self.search(1, None).status_code, 401)

    def test_an_assigned_user_can_upload_to_that_project(self):
        user_id, token = self.user_id("a@example.com"), self.token("a@example.com")
        self.assign(user_id, 3)
        response = self.upload(3, token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["signal"], "file_upload_success")
        self.assertIn(3, harness.PROJECTS)

    # ---------------- admins ----------------

    def test_an_admin_reaches_any_project_without_an_assignment(self):
        harness.PROJECTS[1] = True
        admin_token = self.token("admin@example.com")
        self.assertEqual(self.user_projects(self.user_id("admin@example.com")).json()["total"], 0)

        response = self.search(1, admin_token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 1)

    def test_an_admin_can_upload_to_a_project_that_does_not_exist_yet(self):
        response = self.upload(11, self.token("admin@example.com"))
        self.assertEqual(response.status_code, 200)
        self.assertIn(11, harness.PROJECTS)

    def test_admin_endpoints_need_a_token(self):
        for method, url in (
            ("GET", "/api/v1/admin/users"),
            ("GET", "/api/v1/admin/projects"),
            ("GET", "/api/v1/admin/users/1/projects"),
            ("POST", "/api/v1/admin/users/1/projects/1"),
            ("DELETE", "/api/v1/admin/users/1/projects/1"),
        ):
            self.assertEqual(self.call(method, url).status_code, 401, url)

    def test_a_non_admin_gets_403_on_every_admin_endpoint(self):
        user_id, token = self.user_id("a@example.com"), self.token("a@example.com")
        for method, url in (
            ("GET", "/api/v1/admin/users"),
            ("GET", "/api/v1/admin/projects"),
            ("GET", f"/api/v1/admin/users/{user_id}/projects"),
            ("POST", f"/api/v1/admin/users/{user_id}/projects/1"),
            ("DELETE", f"/api/v1/admin/users/{user_id}/projects/1"),
        ):
            response = self.call(method, url, headers=self.auth(token))
            self.assertEqual(response.status_code, 403, url)
            self.assertEqual(response.json()["detail"], "admin_only", url)
        # and the refused call changed nothing
        self.assertEqual(harness.USER_PROJECTS, set())

    def test_the_admin_user_list_shows_the_flag_and_never_a_hash(self):
        response = self.call("GET", "/api/v1/admin/users", headers=self.auth(self.token("admin@example.com")))
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["total"], 3)
        by_email = {row["email"]: row for row in body["users"]}
        self.assertTrue(by_email["admin@example.com"]["is_admin"])
        self.assertFalse(by_email["a@example.com"]["is_admin"])
        self.assertNotIn("password", str(body).lower())
        self.assertNotIn("$2b$", str(body))

    def test_the_admin_project_list_shows_existing_projects(self):
        harness.PROJECTS[1] = True
        harness.PROJECTS[2] = True
        response = self.call("GET", "/api/v1/admin/projects", headers=self.auth(self.token("admin@example.com")))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["project_id"] for row in response.json()["projects"]], [1, 2])

    def test_the_admin_lists_one_users_assignments(self):
        user_id = self.user_id("a@example.com")
        self.assertEqual(self.user_projects(user_id).json()["projects"], [])
        self.assign(user_id, 2)
        self.assign(user_id, 1)
        body = self.user_projects(user_id).json()
        self.assertEqual(body["projects"], [1, 2])
        self.assertEqual(body["total"], 2)
        self.assertEqual(body["email"], "a@example.com")

    def test_assigning_twice_is_idempotent(self):
        user_id = self.user_id("a@example.com")
        self.assertFalse(self.assign(user_id, 1).json()["already_assigned"])
        second = self.assign(user_id, 1)
        self.assertEqual(second.status_code, 201)
        self.assertTrue(second.json()["already_assigned"])
        self.assertEqual(harness.USER_PROJECTS, {(user_id, 1)})

    def test_assigning_to_an_unknown_user_is_404(self):
        response = self.assign(999, 1)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["signal"], "user_not_found")
        self.assertEqual(harness.USER_PROJECTS, set())

    def test_assigning_says_whether_the_project_exists_yet(self):
        user_id = self.user_id("a@example.com")
        self.assertFalse(self.assign(user_id, 5).json()["project_exists"])
        harness.PROJECTS[5] = True
        self.assertTrue(self.assign(user_id, 5).json()["project_exists"])

    def test_revoking_something_that_was_never_assigned_is_harmless(self):
        response = self.revoke(self.user_id("a@example.com"), 1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["revoked"], 0)

    def test_revoking_for_an_unknown_user_is_404(self):
        response = self.revoke(999, 1)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["signal"], "user_not_found")

    # ---------------- the auth paths still work ----------------

    def test_refresh_keeps_working_and_the_new_token_sees_the_assignment(self):
        harness.PROJECTS[1] = True
        user_id = self.user_id("a@example.com")
        self.assign(user_id, 1)

        body = self.login("a@example.com").json()
        refreshed = self.call("POST", "/api/v1/auth/refresh", json={"refresh_token": body["refresh_token"]})
        self.assertEqual(refreshed.status_code, 200)
        self.assertNotEqual(refreshed.json()["refresh_token"], body["refresh_token"])
        self.assertEqual(self.search(1, refreshed.json()["access_token"]).status_code, 200)

    def test_logout_all_still_revokes_every_session(self):
        body = self.login("a@example.com").json()
        response = self.call("POST", "/api/v1/auth/logout-all", headers=self.auth(body["access_token"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.call("POST", "/api/v1/auth/refresh",
                                   json={"refresh_token": body["refresh_token"]}).status_code, 401)


if __name__ == "__main__":
    unittest.main()
