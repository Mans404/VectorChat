import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from controllers.chunking import chunk_text_structured, parse_sections, MIN_KEEP_CHARS

SENT = "التعلّم العميق فرع من تعلّم الآلة يستخدم شبكات عصبية متعددة الطبقات. "
LONG = (SENT * 30).strip()          # ~2000 chars, one section
MID = "نظرية التحكم فرع من الهندسة والرياضيات يدرس سلوك الأنظمة الديناميكية وكيفية التحكم فيها عبر التغذية الراجعة. " * 2

DOC = f"""الذكاء الاصطناعي

مقدمة قصيرة عن الذكاء الاصطناعي وتاريخه وأهم تطبيقاته في الحياة اليومية والصناعة والتعليم والصحة.

== التعلم ==

=== التعلّم العميق ===

{LONG}

=== ثورة التعلّم العميق ===

{SENT.strip()}

=== شبكات أخرى ===

{SENT.strip()} {SENT.strip()}

== نظرية التحكم ==

{MID}
"""


class StructuredChunkingTest(unittest.TestCase):
    def setUp(self):
        self.chunks = chunk_text_structured(DOC, 800, 150)

    def test_no_heading_markers_in_text(self):
        for text, _ in self.chunks:
            self.assertNotIn("===", text)
            self.assertNotIn("==", text)

    def test_no_heading_only_chunks(self):
        for text, heading in self.chunks:
            body = text.replace(heading, "", 1).strip()
            self.assertGreaterEqual(len(body), MIN_KEEP_CHARS, text)

    def test_every_chunk_starts_with_its_heading_path(self):
        for text, heading in self.chunks:
            if heading:
                self.assertTrue(text.startswith(heading), (heading, text[:60]))

    def test_long_section_split_with_heading_on_each_piece(self):
        deep = [c for c in self.chunks if c[1] == "الذكاء الاصطناعي / التعلم / التعلّم العميق"]
        self.assertGreaterEqual(len(deep), 3)
        for text, _ in deep:
            self.assertLessEqual(len(text), int(800 * 1.25) + 5)

    def test_does_not_cross_into_unrelated_section(self):
        for text, heading in self.chunks:
            if "التعلم /" in heading:
                self.assertNotIn("نظرية التحكم فرع", text)
            if heading.endswith("نظرية التحكم"):
                self.assertNotIn("التعلّم العميق فرع", text)

    def test_tiny_siblings_merged_not_alone(self):
        # "ثورة التعلّم العميق" (1 sentence) and "شبكات أخرى" are tiny siblings and get merged together
        merged = [c for c in self.chunks if "ثورة التعلّم العميق" in c[0] and "شبكات أخرى" in c[0]]
        self.assertEqual(len(merged), 1)
        self.assertFalse(any(t.strip().endswith("ثورة التعلّم العميق") for t, _ in self.chunks))

    def test_preamble_without_heading(self):
        first = self.chunks[0]
        self.assertIn("مقدمة قصيرة", first[0])
        self.assertEqual(first[1], "الذكاء الاصطناعي")

    def test_heading_only_parent_does_not_become_chunk(self):
        self.assertFalse(any(t.strip() == "التعلم" for t, _ in self.chunks))

    def test_all_text_preserved(self):
        joined = " ".join(t for t, _ in self.chunks)
        self.assertIn("نظرية التحكم فرع من الهندسة", joined)
        self.assertIn("مقدمة قصيرة عن الذكاء الاصطناعي", joined)

    def test_plain_titles_without_markers(self):
        txt = "التحديات الرئيسية\n\n" + ("أول تحدٍّ هو خصوصية بيانات الطلاب وحماية معلوماتهم الشخصية. " * 4) + "\n\nالتقييم المستمر\n\n" + ("تتيح الأنظمة الذكية تقييم الطالب بشكل مستمر بدل امتحان واحد في نهاية الفصل. " * 4)
        secs = parse_sections(txt)
        self.assertEqual([s["path"] for s in secs], [["التحديات الرئيسية"], ["التقييم المستمر"]])

    def test_markdown_headings_and_english(self):
        txt = "# Refund\n\n" + ("Items can be returned within 30 days with a receipt. " * 6) + "\n\n## Exceptions\n\n" + ("Sale items cannot be returned or exchanged at all. " * 6)
        ch = chunk_text_structured(txt, 800, 150)
        self.assertEqual([h for _, h in ch], ["Refund", "Refund / Exceptions"])

    def test_no_headings_fallback_and_empty(self):
        txt = ("جملة عادية بدون عناوين تتكرر كثيرا. " * 80).strip()
        ch = chunk_text_structured(txt, 800, 150)
        self.assertGreater(len(ch), 1)
        self.assertTrue(all(h == "" for _, h in ch))
        self.assertTrue(all(len(t) <= 1000 for t, _ in ch))
        self.assertEqual(chunk_text_structured("", 800, 150), [])
        self.assertEqual(chunk_text_structured("   \n\n ", 800, 150), [])

    def test_pieces_do_not_start_with_punctuation(self):
        for text, heading in self.chunks:
            body = text[len(heading):].lstrip() if heading else text
            self.assertNotIn(body[:1], ".!?؟؛،,;")

    def test_bad_overlap_does_not_crash(self):
        self.assertTrue(chunk_text_structured(LONG, 300, 500))


ART1 = "الشبكة العصبية الاصطناعية"
ART2 = "التعلم العميق"
BODY1 = "الشبكة العصبية الاصطناعية نموذج حسابي مستوحى من الدماغ البشري يتكون من وحدات مترابطة تسمى العصبونات. " * 2
BODY2 = "التعلم العميق فرع من تعلم الآلة يستخدم شبكات عصبية متعددة الطبقات لاستخراج السمات من البيانات. " * 2
MULTI = f"""{ART1}

{BODY1}

== التاريخ ==

{BODY1}

== مراجع ==

{ART2}

{BODY2}

=== البنية ===

{BODY2}

== وصلات خارجية ==

موقع رسمي
موقع آخر
"""


class ConcatenatedArticlesTest(unittest.TestCase):
    def setUp(self):
        self.chunks = chunk_text_structured(MULTI, 800, 150)

    def test_next_article_title_is_new_top_level_heading(self):
        art2 = [c for c in self.chunks if c[0].startswith(ART2)]
        self.assertTrue(art2)
        self.assertTrue(all(not h.startswith(ART1) for _, h in art2))
        self.assertTrue(any(h == ART2 for _, h in art2))
        self.assertTrue(any(h == ART2 + " / البنية" for _, h in art2))

    def test_article_two_never_under_references_heading(self):
        for text, heading in self.chunks:
            self.assertNotIn("مراجع", heading)
            self.assertNotIn("وصلات خارجية", heading)
            self.assertNotIn("موقع رسمي", text)

    def test_no_chunk_mixes_the_two_articles(self):
        for text, _ in self.chunks:
            self.assertFalse("نموذج حسابي" in text and "فرع من تعلم الآلة" in text)

    def test_bullets_and_numbers_are_not_titles(self):
        txt = "== أ ==\n\n" + ("نص طويل عن الموضوع الأول يشرح كل شيء بالتفصيل الكافي هنا. " * 3) + "\n\n- عنصر قصير\n\n" + ("نص طويل آخر عن الموضوع نفسه يكمل الشرح بالتفصيل الكافي هنا. " * 3)
        secs = parse_sections(txt)
        self.assertEqual(len(secs), 1)

    def test_reference_sections_can_be_kept(self):
        import controllers.chunking as ck
        ck.DROP_REFERENCE_SECTIONS = False
        try:
            kept = chunk_text_structured(MULTI, 800, 150)
        finally:
            ck.DROP_REFERENCE_SECTIONS = True
        self.assertTrue(any("موقع رسمي" in t for t, _ in kept))


if __name__ == "__main__":
    unittest.main()
