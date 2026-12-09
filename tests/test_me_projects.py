"""The two additive routes the web UI needs: GET /api/v1/me/projects, and a POST twin of the search route.

The search GET is unchanged and is still checked here, so the two cannot drift apart unnoticed.
"""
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

from routes.me import me_router  # noqa: E402

ARABIC_QUESTION = "مين طوّر الانتشار الخلفي؟"


def build_app():
    app = harness.build_app()
    app.include_router(me_router)
    return app


class MeAndSearchTest(unittest.TestCase):
    def setUp(self):
        harness.USERS.clear()
        harness.PROJECTS.clear()
        harness.ASSETS.clear()
        harness.REFRESH_ROWS.clear()
        harness.USER_PROJECTS.clear()
        self.app = build_app()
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

    def token(self, email, password="secret123"):
        response = self.call("POST", "/api/v1/auth/login", json={"email": email, "password": password})
        return response.json()["access_token"]

    def make_admin(self, email):
        harness.USERS[email].is_admin = True

    def auth(self, token):
        return {"Authorization": f"Bearer {token}"} if token else {}

    def assign(self, email, project_id):
        harness.USER_PROJECTS.add((harness.USERS[email].user_id, project_id))

    def project_exists(self, project_id):
        harness.PROJECTS[project_id] = True

    # ---------------- GET /api/v1/me/projects ----------------

    def test_a_normal_user_gets_only_their_assigned_projects(self):
        self.project_exists(1)
        self.project_exists(2)
        self.project_exists(3)
        self.assign("a@example.com", 2)

        response = self.call("GET", "/api/v1/me/projects", headers=self.auth(self.token("a@example.com")))

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["projects"], [2])
        self.assertEqual(body["total"], 1)
        self.assertFalse(body["is_admin"])
        self.assertEqual(body["email"], "a@example.com")

    def test_a_new_user_with_no_assignment_gets_an_empty_list(self):
        self.project_exists(1)

        response = self.call("GET", "/api/v1/me/projects", headers=self.auth(self.token("b@example.com")))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["projects"], [])

    def test_an_admin_gets_every_project(self):
        for project_id in (1, 2, 3):
            self.project_exists(project_id)

        response = self.call("GET", "/api/v1/me/projects", headers=self.auth(self.token("admin@example.com")))

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["is_admin"])
        self.assertEqual(body["projects"], [1, 2, 3])

    def test_an_admin_with_no_project_rows_gets_an_empty_list(self):
        response = self.call("GET", "/api/v1/me/projects", headers=self.auth(self.token("admin@example.com")))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["projects"], [])

    def test_an_assigned_project_that_was_never_uploaded_to_is_still_listed(self):
        # an admin may hand out an id before the first upload; the list stays the same as the admin view
        self.assign("a@example.com", 7)

        response = self.call("GET", "/api/v1/me/projects", headers=self.auth(self.token("a@example.com")))

        self.assertEqual(response.json()["projects"], [7])

    def test_it_needs_a_token(self):
        self.assertEqual(self.call("GET", "/api/v1/me/projects").status_code, 401)
        self.assertEqual(
            self.call("GET", "/api/v1/me/projects", headers=self.auth("garbage")).status_code, 401
        )

    def test_one_user_never_sees_another_users_list(self):
        self.project_exists(1)
        self.assign("a@example.com", 1)

        response = self.call("GET", "/api/v1/me/projects", headers=self.auth(self.token("b@example.com")))

        self.assertEqual(response.json()["projects"], [])

    # ---------------- POST /api/v1/nlp/index/search/{project_id} ----------------

    def test_post_search_answers_like_the_get(self):
        self.project_exists(3)
        self.assign("a@example.com", 3)
        token = self.token("a@example.com")

        get_response = self.call("GET", "/api/v1/nlp/index/search/3", headers=self.auth(token),
                                 json={"text": ARABIC_QUESTION, "top_k": 5})
        post_response = self.call("POST", "/api/v1/nlp/index/search/3", headers=self.auth(token),
                                  json={"text": ARABIC_QUESTION, "top_k": 5})

        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(post_response.status_code, 200)
        self.assertEqual(post_response.json(), get_response.json())
        self.assertTrue(post_response.json()["results"])

    def test_post_search_returns_scores_and_text(self):
        self.project_exists(3)
        self.assign("a@example.com", 3)

        response = self.call("POST", "/api/v1/nlp/index/search/3",
                             headers=self.auth(self.token("a@example.com")),
                             json={"text": ARABIC_QUESTION, "top_k": 5})

        first = response.json()["results"][0]
        self.assertIn("score", first)
        self.assertIn("text", first)

    def test_post_search_is_refused_for_an_unassigned_project(self):
        self.project_exists(3)

        response = self.call("POST", "/api/v1/nlp/index/search/3",
                             headers=self.auth(self.token("a@example.com")),
                             json={"text": ARABIC_QUESTION})

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["signal"], "project_not_found")

    def test_post_search_needs_a_token(self):
        self.project_exists(3)

        response = self.call("POST", "/api/v1/nlp/index/search/3", json={"text": ARABIC_QUESTION})

        self.assertEqual(response.status_code, 401)

    def test_post_search_still_needs_the_text_field(self):
        self.project_exists(3)
        self.assign("a@example.com", 3)

        response = self.call("POST", "/api/v1/nlp/index/search/3",
                             headers=self.auth(self.token("a@example.com")), json={"top_k": 5})

        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
