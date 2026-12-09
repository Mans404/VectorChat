"""Markdown as an input format: .md/.markdown uploads, UTF-8 decoding, and heading-aware chunking that
never cuts a fenced code block or a table."""
import os
import sys
import tempfile
import types
import unittest
import importlib

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

import controllers.BaseController as base_controller_module  # noqa: E402
import controllers.DataController  # noqa: E402,F401  (the package re-exports the class; the module is below)
data_controller_module = sys.modules["controllers.DataController"]  # noqa: E402

from controllers.chunking import (  # noqa: E402
    MIN_KEEP_CHARS,
    chunk_markdown_structured,
    chunk_text_structured,
    parse_markdown_sections,
    strip_front_matter,
)
from controllers.lexical import BM25Index  # noqa: E402
from controllers.ProcessController import ProcessController  # noqa: E402
from controllers.ProjectController import ProjectController as ProjectControllerClass  # noqa: E402

SETTINGS = types.SimpleNamespace(
    FILE_ALLOWED_TYPES=["text/plain", "application/pdf"],
    FILE_MAX_SIZE=10,
)

MD_DOC = """---
title: دليل التشغيل
tags: [docs, setup]
---

# الدليل

مقدمة قصيرة تشرح الغرض من هذا المستند وكيفية استخدامه في المشروع الحالي بشكل عام ومختصر.

## التثبيت

```bash
# هذا تعليق داخل كود وليس عنوانا
pip install fastapi
uvicorn main:app --reload
```

## الجدول

| الأمر | الوصف |
| --- | --- |
| pip | مدير الحزم |
| venv | بيئة معزولة |

## الخلاصة

نص الخلاصة النهائي الذي يلخص كل ما سبق في جملة أو جملتين واضحتين للمستخدم النهائي.
"""

LONG_FENCE = "```python\n" + "\n".join(f"print('line {i}')" for i in range(1, 41)) + "\n```\n"

TABLE_ROWS = "\n".join(f"| صف {i} | قيمة {i} |" for i in range(1, 13))
LONG_TABLE = f"| العمود | القيمة |\n| --- | --- |\n{TABLE_ROWS}\n"

LONG_ARABIC = "التعلّم العميق فرع من تعلّم الآلة يستخدم شبكات عصبية متعددة الطبقات. " * 12


def fake_upload(filename, content_type, size=1024):
    return types.SimpleNamespace(filename=filename, content_type=content_type, size=size)


class SettingsIsolatedTest(unittest.TestCase):
    """The controllers read the app settings on construction, and other test modules install their own
    stub process-wide: this patches them for the length of one test and puts the previous stub back."""

    def setUp(self):
        self._previous_get_settings = base_controller_module.get_settings
        base_controller_module.get_settings = lambda: SETTINGS
        self.addCleanup(setattr, base_controller_module, "get_settings", self._previous_get_settings)


class MarkdownChunkingTest(unittest.TestCase):
    def setUp(self):
        self.chunks = chunk_markdown_structured(MD_DOC, 800, 150)

    def test_front_matter_is_dropped(self):
        self.assertNotIn("tags: [docs, setup]", strip_front_matter(MD_DOC))
        self.assertNotIn("title: دليل التشغيل", " ".join(text for text, _ in self.chunks))

    def test_every_chunk_carries_its_heading_path(self):
        headings = [heading for _, heading in self.chunks]
        self.assertIn("الدليل", headings)
        self.assertIn("الدليل / التثبيت", headings)
        for text, heading in self.chunks:
            self.assertTrue(text.startswith(heading), (heading, text[:60]))

    def test_heading_lines_are_not_left_in_the_text(self):
        for text, _ in self.chunks:
            self.assertNotIn("## التثبيت", text)
            self.assertNotIn("# الدليل", text)

    def test_comment_inside_a_fence_is_not_a_heading(self):
        paths = [s["path"] for s in parse_markdown_sections(MD_DOC)]
        self.assertFalse([p for p in paths if any("تعليق" in t for t in p)], paths)

    def test_fenced_code_block_is_kept_whole(self):
        fence_chunks = [text for text, _ in self.chunks if "pip install fastapi" in text]
        self.assertEqual(len(fence_chunks), 1, fence_chunks)
        self.assertIn("```bash", fence_chunks[0])
        self.assertIn("uvicorn main:app --reload", fence_chunks[0])

    def test_a_fence_longer_than_the_chunk_size_is_not_cut(self):
        doc = f"# القسم\n\nنص تمهيدي قصير يشرح الكود التالي قبل عرضه بالكامل على القارئ.\n\n{LONG_FENCE}"
        chunks = chunk_markdown_structured(doc, 300, 50)
        holding = [text for text, _ in chunks if "print('line 1')" in text]
        self.assertEqual(len(holding), 1, chunks)
        self.assertIn("print('line 40')", holding[0])
        self.assertEqual(holding[0].count("```"), 2)

    def test_a_table_is_never_cut(self):
        doc = f"# الجدول\n\nجدول يوضح الصفوف والقيم في هذا القسم من المستند بشكل كامل وواضح.\n\n{LONG_TABLE}"
        chunks = chunk_markdown_structured(doc, 300, 50)
        holding = [text for text, _ in chunks if "| صف 1 |" in text]
        self.assertEqual(len(holding), 1, chunks)
        self.assertIn("| صف 12 |", holding[0])
        self.assertEqual(holding[0].count("| --- | --- |"), 1)

    def test_a_long_section_stays_out_of_its_siblings(self):
        doc = (
            "# الباب\n\n"
            f"## الأول\n\n{LONG_ARABIC}\n\n"
            f"## الثاني\n\n{LONG_ARABIC.replace('العميق', 'الضحل')}\n"
        )
        for text, heading in chunk_markdown_structured(doc, 800, 150):
            if heading == "الباب / الأول":
                self.assertNotIn("الضحل", text)

    def test_a_merged_tiny_section_keeps_its_own_heading_inline(self):
        # tiny sibling sections are merged into one chunk by the shared rules, and each block then carries
        # the heading path it came from, exactly as the other formats do
        merged = [text for text, _ in self.chunks if "نص الخلاصة النهائي" in text]
        self.assertEqual(len(merged), 1, merged)
        self.assertIn("الدليل / الخلاصة\n\nنص الخلاصة النهائي", merged[0])

    def test_no_heading_only_chunk(self):
        for text, heading in self.chunks:
            body = text.replace(heading, "", 1).strip()
            self.assertGreaterEqual(len(body), MIN_KEEP_CHARS, text)

    def test_empty_document(self):
        self.assertEqual(chunk_markdown_structured("", 800, 150), [])
        self.assertEqual(chunk_markdown_structured(None, 800, 150), [])


class MarkdownSearchTest(unittest.TestCase):
    """The chunks a .md file produces are the units search ranks: a query has to land on the right one."""

    def setUp(self):
        chunks = chunk_markdown_structured(MD_DOC, 800, 150)
        self.index = BM25Index(
            [(i, text, {"heading": heading}) for i, (text, heading) in enumerate(chunks, start=1)]
        )

    def test_search_returns_the_chunk_with_the_right_heading(self):
        hits = self.index.search("كيف أثبت fastapi؟")
        self.assertTrue(hits, "no hit for a term that is in the document")
        best = self.index.as_result(hits[0][0])
        self.assertEqual(best["metadata"]["heading"], "الدليل / التثبيت")
        self.assertIn("pip install fastapi", best["text"])

    def test_a_term_from_the_table_finds_the_table_chunk(self):
        best = self.index.as_result(self.index.search("venv بيئة معزولة")[0][0])
        self.assertIn("| venv |", best["text"])


class MarkdownUploadTest(SettingsIsolatedTest):
    def setUp(self):
        super().setUp()
        # test_auth.py replaces DataController.validate_uploaded_file process-wide so that its fake uploads
        # pass the type gate. Reload the module so this test checks the real validation.
        previous_class = data_controller_module.DataController
        module = importlib.reload(data_controller_module)
        self.addCleanup(setattr, data_controller_module, "DataController", previous_class)
        self.controller = module.DataController()

    def test_markdown_content_type_is_accepted(self):
        for name in ("notes.md", "notes.markdown", "NOTES.MD"):
            ok, signal = self.controller.validate_uploaded_file(fake_upload(name, "text/markdown"))
            self.assertTrue(ok, (name, signal))

    def test_markdown_is_accepted_even_when_the_client_sends_octet_stream(self):
        # curl, Postman and PowerShell do not send text/markdown for a .md file
        ok, _ = self.controller.validate_uploaded_file(fake_upload("notes.md", "application/octet-stream"))
        self.assertTrue(ok)

    def test_other_types_are_still_refused(self):
        refused = [
            ("notes.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            ("notes.csv", "text/csv"),
            ("notes.md.docx", "application/msword"),
            ("notes", "application/octet-stream"),
        ]
        for name, content_type in refused:
            ok, signal = self.controller.validate_uploaded_file(fake_upload(name, content_type))
            self.assertFalse(ok, name)
            self.assertEqual(signal, "file_type_not_supported")

    def test_the_size_limit_still_applies_to_markdown(self):
        ok, signal = self.controller.validate_uploaded_file(
            fake_upload("big.md", "text/markdown", size=11 * 1048576)
        )
        self.assertFalse(ok)
        self.assertEqual(signal, "file_size_exceeded")


class MarkdownProcessingTest(SettingsIsolatedTest):
    """A real .md file on disk, through the same loader and chunker the /process route uses."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = self.tmp.name

        previous = ProjectControllerClass.get_project_path
        ProjectControllerClass.get_project_path = lambda _self, project_id: self.folder
        self.addCleanup(setattr, ProjectControllerClass, "get_project_path", previous)

        self.controller = ProcessController(project_id=1)

    def write(self, name, text, encoding="utf-8"):
        with open(os.path.join(self.folder, name), "w", encoding=encoding) as handle:
            handle.write(text)
        return name

    def test_md_file_is_read_as_utf8_and_keeps_its_headings(self):
        file_id = self.write("guide.md", MD_DOC)
        content = self.controller.get_file_content(file_id=file_id)
        self.assertIsNotNone(content)

        chunks = self.controller.process_file_content(file_content=content, file_id=file_id,
                                                      chunk_size=800, overlap_size=150)
        headings = [chunk.metadata.get("heading") for chunk in chunks]
        self.assertIn("الدليل / التثبيت", headings)
        self.assertTrue(any("pip install fastapi" in chunk.page_content for chunk in chunks))
        # the Arabic survived the round trip, which latin-1 would not have done
        self.assertTrue(any("الخلاصة" in chunk.page_content for chunk in chunks))
        # the source file is still recorded the way it is for every other format
        self.assertEqual(chunks[0].metadata.get("source"), os.path.join(self.folder, file_id))

    def test_markdown_extension_uses_the_markdown_chunker(self):
        file_id = self.write("guide.markdown", MD_DOC)
        chunks = self.controller.process_file_content(
            file_content=self.controller.get_file_content(file_id=file_id), file_id=file_id,
        )
        expected = chunk_markdown_structured(MD_DOC, 800, 150)
        self.assertEqual([c.page_content for c in chunks], [text for text, _ in expected])

    def test_a_utf8_bom_does_not_hide_the_first_heading(self):
        file_id = self.write("bom.md", "\ufeff" + MD_DOC)
        chunks = self.controller.process_file_content(
            file_content=self.controller.get_file_content(file_id=file_id), file_id=file_id,
        )
        self.assertEqual(chunks[0].metadata.get("heading"), "الدليل")

    def test_plain_text_still_uses_the_existing_chunker(self):
        text = "الذكاء الاصطناعي\n\n" + ("التعلّم العميق فرع من تعلّم الآلة. " * 20)
        file_id = self.write("notes.txt", text)
        chunks = self.controller.process_file_content(
            file_content=self.controller.get_file_content(file_id=file_id), file_id=file_id,
        )
        expected = chunk_text_structured(text, 800, 150)
        self.assertEqual([c.page_content for c in chunks], [chunk for chunk, _ in expected])

    def test_an_unsupported_extension_has_no_loader(self):
        file_id = self.write("notes.csv", "a,b\n1,2\n")
        self.assertIsNone(self.controller.get_file_loader(file_id=file_id))


if __name__ == "__main__":
    unittest.main()
