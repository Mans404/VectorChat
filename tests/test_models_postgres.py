"""The data models talk to Postgres only: no bson / pymongo / motor, and project ids are integers."""
import asyncio
import os
import sys
import types
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

import models.BaseDataModel as base_model_module  # noqa: E402

# BaseDataModel reads the app settings on construction; the tests do not need a real .env
base_model_module.get_settings = lambda: types.SimpleNamespace(RETRIEVAL_SCORE_THRESHOLD=0.42)

from sqlalchemy.dialects import postgresql  # noqa: E402

from models.AssetModel import AssetModel, _as_int_id  # noqa: E402
from models.ChunkModel import ChunkModel  # noqa: E402


class FakeResult:
    def __init__(self, value=None):
        self.value = value
        self.rowcount = 0

    def scalar_one_or_none(self):
        return self.value

    def scalar_one(self):
        return self.value

    def scalars(self):
        return self

    def all(self):
        return self.value or []


class FakeSession:
    def __init__(self):
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        return FakeResult(None)

    async def commit(self):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def begin(self):
        return self


def fake_client():
    sessions = []

    def client():
        session = FakeSession()
        sessions.append(session)
        return session

    client.sessions = sessions
    return client


def bound_values(statement):
    return list(statement.compile(dialect=postgresql.dialect()).params.values())


class NoMongoDependencyTest(unittest.TestCase):
    def test_models_import_without_bson_or_pymongo(self):
        for name in ("bson", "pymongo", "motor", "pydantic_mongo"):
            self.assertNotIn(name, sys.modules)

    def test_requirements_dropped_the_mongo_packages(self):
        path = os.path.join(ROOT, "src", "requirements.txt")
        with open(path, encoding="utf-8") as f:
            lines = [line.strip().lower() for line in f if line.strip() and not line.strip().startswith("#")]
        for gone in ("motor", "pymongo", "pydantic-mongo"):
            self.assertFalse([line for line in lines if line.split("=")[0].split(">")[0].split("[")[0].strip() == gone],
                             f"{gone} is still in requirements.txt")
        self.assertTrue([line for line in lines if line.startswith("sqlalchemy")])
        self.assertTrue([line for line in lines if line.startswith("asyncpg")])


class IntegerIdTest(unittest.TestCase):
    def test_as_int_id(self):
        self.assertEqual(_as_int_id("3"), 3)
        self.assertEqual(_as_int_id(3), 3)

    def test_chunk_queries_use_the_integer_project_id(self):
        client = fake_client()
        chunks = ChunkModel(db_client=client)
        asyncio.run(chunks.get_project_chunks(project_id=3, page_no=1, page_size=10))
        asyncio.run(chunks.get_total_chunks_count(project_id=3))
        asyncio.run(chunks.delete_chunks_by_project_id(project_id=3))
        self.assertEqual(len(client.sessions), 3)
        for session in client.sessions:
            values = bound_values(session.statements[0])
            self.assertIn(3, values)

    def test_get_chunk_uses_the_integer_primary_key(self):
        client = fake_client()
        asyncio.run(ChunkModel(db_client=client).get_chunk("7"))
        values = bound_values(client.sessions[0].statements[0])
        self.assertIn(7, values)

    def test_asset_queries_accept_a_numeric_string(self):
        client = fake_client()
        assets = AssetModel(db_client=client)
        asyncio.run(assets.get_asset_record(asset_project_id="3", asset_name="a.txt"))
        asyncio.run(assets.get_all_project_assets(asset_project_id="3", asset_type="file"))
        self.assertEqual(len(client.sessions), 2)
        for session in client.sessions:
            self.assertIn(3, bound_values(session.statements[0]))


if __name__ == "__main__":
    unittest.main()
