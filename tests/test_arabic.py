import os, sys, unittest
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "evals"))
from utils.arabic import normalize_arabic, is_arabic_text
from metrics import first_hit_rank, normalize
from stores.LLM.templates.template_parser import TemplateParser


class ArabicNormalizeTest(unittest.TestCase):
    def test_diacritics_and_tatweel(self):
        self.assertEqual(normalize_arabic("مُحَمَّد"), "محمد")
        self.assertEqual(normalize_arabic("محمـــد"), "محمد")

    def test_alef_variants(self):
        self.assertEqual(normalize_arabic("أحمد إبراهيم آمن ٱلله"), "احمد ابراهيم امن الله")

    def test_digits(self):
        self.assertEqual(normalize_arabic("خلال ٣٠ يوما"), "خلال 30 يوما")
        self.assertEqual(normalize_arabic("۱۲۳"), "123")

    def test_light_keeps_ya_and_ta_marbuta(self):
        self.assertEqual(normalize_arabic("الفاتورة على"), "الفاتورة على")

    def test_aggressive_folds_ya_and_ta_marbuta(self):
        self.assertEqual(normalize_arabic("الفاتورة على", aggressive=True), "الفاتوره علي")

    def test_presentation_forms(self):
        # lam-alef ligature U+FEFB -> لا
        self.assertEqual(normalize_arabic("\uFEFB"), "لا")

    def test_english_unchanged(self):
        s = "Refund policy: 30 days, keep receipt."
        self.assertEqual(normalize_arabic(s), s)
        self.assertEqual(normalize_arabic(""), "")
        self.assertEqual(normalize_arabic(None), "")


class ArabicEvalMatchTest(unittest.TestCase):
    def test_spelling_variants_still_hit(self):
        chunks = ["غير مهم", "يحق للعميل الغاء الطلب خلال ٣٠ يوما من الشراء"]
        # gold key typed with hamza and tashkeel; text has none
        self.assertEqual(first_hit_rank(chunks, ["إلغاء الطلب"]), 2)
        self.assertEqual(first_hit_rank(chunks, ["الفاتوره"]), None)
        self.assertEqual(first_hit_rank(["الفاتورة الأصلية مطلوبة"], ["الفاتوره الاصليه"]), 1)

    def test_normalize_lowercases_english(self):
        self.assertEqual(normalize("  Hello   WORLD "), "hello world")


class ArabicTemplateTest(unittest.TestCase):
    def test_arabic_footer_contains_query(self):
        tp = TemplateParser(language="ar", default_language="en")
        footer = tp.get("rag", "footer_template", {"query": "ما هي مدة الاسترجاع؟"})
        self.assertIn("ما هي مدة الاسترجاع؟", footer)
        self.assertIn("السؤال", footer)

    def test_no_context_answer_per_language(self):
        ar = TemplateParser(language="ar", default_language="en").get("rag", "no_context_answer")
        en = TemplateParser(language="en", default_language="en").get("rag", "no_context_answer")
        self.assertIn("لم أجد", ar)
        self.assertIn("could not find", en)

    def test_other_ar_templates_still_work(self):
        tp = TemplateParser(language="ar", default_language="en")
        self.assertIn("المستند 1", tp.get("rag", "retrieved_doc_prompt", {"doc_num": 1, "chunk_text": "x"}))
        self.assertTrue(tp.get("rag", "system_prompt"))


class ReplyLanguageTest(unittest.TestCase):
    def test_is_arabic_text(self):
        self.assertTrue(is_arabic_text("ما هي عاصمة كندا؟"))
        self.assertFalse(is_arabic_text("What is the capital of Canada?"))
        self.assertFalse(is_arabic_text(""))
        self.assertFalse(is_arabic_text("123 ؟"))

    def test_template_language_override(self):
        t = TemplateParser(language="en", default_language="en")
        self.assertTrue(t.get("rag", "no_context_answer").startswith("I could not"))
        self.assertTrue(t.get("rag", "no_context_answer", language="ar").startswith("لم أجد"))
        self.assertTrue(t.get("rag", "no_context_answer", language="xx").startswith("I could not"))


if __name__ == "__main__":
    unittest.main()
