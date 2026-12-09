"""Auth, the bearer gate and per-user project access, exercised in process against a fake database."""
import asyncio
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

import helpers.config as config_module  # noqa: E402

SETTINGS = SimpleNamespace(
    APP_NAME="mini-rag",
    APP_VERSION="1.0.0",
    JWT_SECRET="test-secret",
    JWT_ALGORITHM="HS256",
    JWT_EXPIRE_MINUTES=30,
    REFRESH_TOKEN_EXPIRE_DAYS=14,
    FILE_DEFAULT_CHUNK_SIZE=1024,
    FILE_ALLOWED_TYPES=["text/plain"],
    FILE_MAX_SIZE=10,
    RETRIEVAL_SCORE_THRESHOLD=0.42,
    ARABIC_NORMALIZE=True,
    HYBRID_SEARCH=True,
    HYBRID_LEXICAL_TOP_N=10,
    HYBRID_LEXICAL_PAGE_SIZE=200,
    HYBRID_RRF_K=60,
    HYBRID_DENSE_WEIGHT=1.0,
    HYBRID_LEXICAL_WEIGHT=1.2,
    HYBRID_MAX_LEXICAL_ONLY=1,
)

# the routes take get_settings as a FastAPI dependency, so it has to be replaced before they are imported
config_module.get_settings = lambda: SETTINGS
for _name, _module in list(sys.modules.items()):
    if _module is not None and "get_settings" in getattr(_module, "__dict__", {}):
        setattr(_module, "get_settings", lambda: SETTINGS)

import httpx  # noqa: E402
import jwt  # noqa: E402
from fastapi import FastAPI  # noqa: E402

from controllers.DataController import DataController  # noqa: E402
from models.AssetModel import AssetModel  # noqa: E402
from models.ChunkModel import ChunkModel  # noqa: E402
from models.ProjectModel import ProjectModel  # noqa: E402
from models.RefreshTokenModel import RefreshTokenModel  # noqa: E402
from models.UserModel import UserModel  # noqa: E402
from models.UserProjectModel import UserProjectModel  # noqa: E402
from routes.admin import admin_router  # noqa: E402
from routes.auth import auth_router  # noqa: E402
from routes.data import data_router  # noqa: E402
from routes.nlp import nlp_router  # noqa: E402
from utils.security import create_access_token, hash_password, verify_password  # noqa: E402

USERS = {}
PROJECTS = {}
ASSETS = []
REFRESH_ROWS = {}
USER_PROJECTS = set()   # (user_id, project_id) pairs
CHUNKS = [
    SimpleNamespace(chunk_id=1, chunk_text="في عام 1974 طوّر بول ويربوس خوارزمية الانتشار الخلفي.",
                    chunk_metadata={"heading": "ذكاء اصطناعي / الأساليب والأدوات / الشبكات العصبية"}),
    SimpleNamespace(chunk_id=2, chunk_text="ثورة يوليو في مصر عام 1952.",
                    chunk_metadata={"heading": "مصر / التاريخ"}),
]


class FakeUserRow:
    def __init__(self, user_id, email, password_hash, is_admin=False):
        self.user_id = user_id
        self.user_email = email
        self.user_password_hash = password_hash
        self.is_admin = is_admin
        self.created_at = datetime.now(timezone.utc)


class FakeUserModel:
    async def create_user(self, email, password_hash, is_admin=False):
        if email in USERS:
            return None
        row = FakeUserRow(len(USERS) + 1, email, password_hash, is_admin=is_admin)
        USERS[email] = row
        return row

    async def get_user_by_email(self, email):
        return USERS.get(email)

    async def get_user_by_id(self, user_id):
        return next((row for row in USERS.values() if row.user_id == user_id), None)

    async def list_users(self):
        return sorted(USERS.values(), key=lambda row: row.user_id)

    async def set_admin(self, user_id, is_admin=True):
        row = await self.get_user_by_id(user_id)
        if row is None:
            return 0
        row.is_admin = is_admin
        return 1


class FakeUserProjectModel:
    async def is_project_assigned(self, user_id, project_id):
        return (user_id, project_id) in USER_PROJECTS

    async def assign_project(self, user_id, project_id):
        if (user_id, project_id) in USER_PROJECTS:
            return False
        USER_PROJECTS.add((user_id, project_id))
        return True

    async def revoke_project(self, user_id, project_id):
        if (user_id, project_id) not in USER_PROJECTS:
            return 0
        USER_PROJECTS.discard((user_id, project_id))
        return 1

    async def list_projects_for_user(self, user_id):
        return sorted(project_id for uid, project_id in USER_PROJECTS if uid == user_id)

    async def list_user_ids_for_project(self, project_id):
        return sorted(uid for uid, pid in USER_PROJECTS if pid == project_id)


class FakeRefreshRow:
    def __init__(self, token_id, user_id, token_hash, expires_at):
        self.refresh_token_id = token_id
        self.user_id = user_id
        self.token_hash = token_hash
        self.issued_at = datetime.now(timezone.utc)
        self.expires_at = expires_at
        self.revoked_at = None


class FakeRefreshTokenModel:
    async def create_token(self, user_id, token_hash, expires_at):
        row = FakeRefreshRow(len(REFRESH_ROWS) + 1, user_id, token_hash, expires_at)
        REFRESH_ROWS[token_hash] = row
        return row

    async def get_by_hash(self, token_hash):
        return REFRESH_ROWS.get(token_hash)

    async def revoke_token(self, token_hash):
        row = REFRESH_ROWS.get(token_hash)
        if row is None or row.revoked_at is not None:
            return 0
        row.revoked_at = datetime.now(timezone.utc)
        return 1

    async def revoke_all_for_user(self, user_id):
        revoked = 0
        for row in REFRESH_ROWS.values():
            if row.user_id == user_id and row.revoked_at is None:
                row.revoked_at = datetime.now(timezone.utc)
                revoked += 1
        return revoked


class FakeProjectModel:
    async def get_project_or_create_one(self, project_id):
        if project_id not in PROJECTS:
            PROJECTS[project_id] = True
        return SimpleNamespace(project_id=project_id, created_at=None)

    async def get_project(self, project_id):
        if project_id not in PROJECTS:
            return None
        return SimpleNamespace(project_id=project_id, created_at=None)

    async def get_all_projects(self, page=1, page_size=10):
        project_ids = sorted(PROJECTS)
        start = (page - 1) * page_size
        page_ids = project_ids[start:start + page_size]
        total_pages = (len(project_ids) + page_size - 1) // page_size
        return [SimpleNamespace(project_id=pid, created_at=None) for pid in page_ids], total_pages


class FakeChunkModel:
    async def get_total_chunks_count(self, project_id):
        return len(CHUNKS)

    async def get_project_chunks(self, project_id, page_no=1, page_size=50):
        return CHUNKS if page_no == 1 else []

    async def delete_chunks_by_project_id(self, project_id):
        return 0


class FakeVectorDB:
    async def search_by_vector(self, collection_name, vector, top_k):
        return [
            {"score": 0.50, "chunk_id": 1,
             "payload": {"text": CHUNKS[0].chunk_text, "metadata": CHUNKS[0].chunk_metadata}},
            {"score": 0.30, "chunk_id": 2,
             "payload": {"text": CHUNKS[1].chunk_text, "metadata": CHUNKS[1].chunk_metadata}},
        ]


class FakeEmbedding:
    embedding_size = 4

    def embed_text(self, text, document_type=None):
        return [0.1] * 4


class FakeAssetModel:
    async def create_asset(self, asset):
        ASSETS.append(asset)
        asset.asset_id = len(ASSETS)
        return asset


async def _user_instance(cls, db_client=None):
    return FakeUserModel()


async def _project_instance(cls, db_client=None):
    return FakeProjectModel()


async def _chunk_instance(cls, db_client=None):
    return FakeChunkModel()


async def _asset_instance(cls, db_client=None):
    return FakeAssetModel()


async def _refresh_instance(cls, db_client=None):
    return FakeRefreshTokenModel()


async def _user_project_instance(cls, db_client=None):
    return FakeUserProjectModel()


def _accept_upload(self, file):
    return True, "file_validate_successfully"


def _fake_filepath(self, orig_file_name, project_id):
    return os.path.join(tempfile.gettempdir(), "vectorchat-test-upload.txt"), "file_test"


UserModel.create_instance = classmethod(_user_instance)
ProjectModel.create_instance = classmethod(_project_instance)
ChunkModel.create_instance = classmethod(_chunk_instance)
AssetModel.create_instance = classmethod(_asset_instance)
RefreshTokenModel.create_instance = classmethod(_refresh_instance)
UserProjectModel.create_instance = classmethod(_user_project_instance)
DataController.validate_uploaded_file = _accept_upload
DataController.generate_unique_filepath = _fake_filepath


def build_app():
    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(nlp_router)
    app.include_router(data_router)
    app.db_client = object()
    app.vectordb_client = FakeVectorDB()
    app.embedding_client = FakeEmbedding()
    app.generation_client = SimpleNamespace()
    app.template_parser = SimpleNamespace()
    return app


class AuthApiTest(unittest.TestCase):
    def setUp(self):
        USERS.clear()
        PROJECTS.clear()
        ASSETS.clear()
        REFRESH_ROWS.clear()
        USER_PROJECTS.clear()
        self.app = build_app()

    def call(self, method, url, **kwargs):
        async def go():
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                return await client.request(method, url, **kwargs)

        return asyncio.run(go())

    def register(self, email="a@example.com", password="secret123"):
        return self.call("POST", "/api/v1/auth/register", json={"email": email, "password": password})

    def login(self, email="a@example.com", password="secret123"):
        return self.call("POST", "/api/v1/auth/login", json={"email": email, "password": password})

    def token(self, email="a@example.com", password="secret123"):
        return self.login(email, password).json()["access_token"]

    def search(self, project_id, token=None, text="مين طوّر الانتشار الخلفي؟"):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return self.call("GET", f"/api/v1/nlp/index/search/{project_id}",
                         json={"text": text, "top_k": 5}, headers=headers)

    # ---------------- register / login ----------------

    def test_register_creates_a_user_and_never_returns_the_hash(self):
        response = self.register()
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["email"], "a@example.com")
        self.assertNotIn("password", str(body).lower())
        stored = USERS["a@example.com"].user_password_hash
        self.assertNotEqual(stored, "secret123")
        self.assertTrue(stored.startswith("$2b$"))
        self.assertTrue(verify_password("secret123", stored))

    def test_register_twice_is_a_conflict(self):
        self.assertEqual(self.register().status_code, 201)
        self.assertEqual(self.register().status_code, 409)
        self.assertEqual(USERS["a@example.com"].user_password_hash[:4], "$2b$")

    def test_register_validates_email_and_password_length(self):
        self.assertEqual(self.register(password="short").status_code, 422)
        self.assertEqual(self.register(email="not-an-email").status_code, 422)
        self.assertEqual(self.register(password="x" * 73).status_code, 422)

    def test_login_returns_a_token_for_the_right_password(self):
        self.register()
        response = self.login()
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["token_type"], "bearer")
        self.assertEqual(body["expires_in"], SETTINGS.JWT_EXPIRE_MINUTES * 60)
        payload = jwt.decode(body["access_token"], SETTINGS.JWT_SECRET, algorithms=[SETTINGS.JWT_ALGORITHM])
        self.assertEqual(payload["sub"], str(USERS["a@example.com"].user_id))
        self.assertEqual(payload["email"], "a@example.com")

    def test_login_rejects_a_wrong_password_and_an_unknown_email(self):
        self.register()
        self.assertEqual(self.login(password="wrongpass").status_code, 401)
        self.assertEqual(self.login(email="nobody@example.com").status_code, 401)
        # the same answer for both, so the endpoint does not reveal which emails exist
        self.assertEqual(self.login(password="wrongpass").json()["signal"],
                         self.login(email="nobody@example.com").json()["signal"])

    # ---------------- the bearer dependency ----------------

    def test_search_without_a_token_is_401(self):
        self.assertEqual(self.search(1).status_code, 401)

    def test_search_with_a_bad_token_is_401(self):
        self.assertEqual(self.search(1, token="not-a-jwt").status_code, 401)

    def test_search_with_an_expired_token_is_401(self):
        self.register()
        user = USERS["a@example.com"]
        expired = create_access_token(user_id=user.user_id, email=user.user_email, expires_minutes=-1)
        self.assertEqual(self.search(1, token=expired).status_code, 401)

    def test_token_for_a_deleted_user_is_401(self):
        self.register()
        token = self.token()
        USERS.clear()
        self.assertEqual(self.search(1, token=token).status_code, 401)

    def test_upload_without_a_token_is_401(self):
        response = self.call("POST", "/api/v1/data/upload/1",
                             files={"file": ("a.txt", b"hello", "text/plain")})
        self.assertEqual(response.status_code, 401)

    # ---------------- per-user project access ----------------

    def test_a_user_without_an_assignment_gets_project_not_found(self):
        self.register("a@example.com")
        PROJECTS[1] = True
        response = self.search(1, token=self.token())
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["signal"], "project_not_found")

    def test_an_assigned_user_can_search_that_project(self):
        self.register("a@example.com")
        PROJECTS[1] = True
        USER_PROJECTS.add((USERS["a@example.com"].user_id, 1))
        response = self.search(1, token=self.token())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 1)   # 0.30 is below 0.42

    def test_a_project_created_by_one_user_is_not_reachable_by_another(self):
        self.register("a@example.com")
        self.register("b@example.com")
        token_a, token_b = self.token("a@example.com"), self.token("b@example.com")

        upload = self.call("POST", "/api/v1/data/upload/7",
                           files={"file": ("a.txt", b"hello", "text/plain")},
                           headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(upload.status_code, 404)
        self.assertNotIn(7, PROJECTS)          # and the row was not created either
        self.assertEqual(self.search(7, token=token_b).status_code, 404)

    # ---------------- hashing helpers ----------------

    def test_password_helpers(self):
        hashed = hash_password("secret123")
        self.assertNotEqual(hashed, "secret123")
        self.assertTrue(verify_password("secret123", hashed))
        self.assertFalse(verify_password("secret124", hashed))
        self.assertFalse(verify_password("", hashed))
        self.assertFalse(verify_password("secret123", ""))


if __name__ == "__main__":
    unittest.main()
