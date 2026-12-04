"""Arabic text normalization. Dependency-free so evals and tests can import it.

Use for MATCHING / EMBEDDING only. Keep the original text for display.
Only Arabic characters are touched, so English and numbers-in-English text pass through unchanged
(except Arabic-Indic digits, which become ASCII digits).
"""
import re
import unicodedata

_DIACRITICS = re.compile("[\u064B-\u065F\u0670\u06D6-\u06ED]")  # tashkeel, dagger alef, Quranic marks
_TATWEEL = "\u0640"
_ALEF_VARIANTS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا"})
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_PRESENTATION_FORMS = re.compile("[\uFB50-\uFDFF\uFE70-\uFEFF]+")
_AGGRESSIVE = str.maketrans({"ى": "ي", "ة": "ه"})
_SPACES = re.compile(r"[ \t\u00a0]+")


def normalize_arabic(text: str, aggressive: bool = False) -> str:
    """Light normalization: presentation forms -> base letters, remove diacritics and tatweel,
    unify alef forms (أ إ آ ٱ -> ا), Arabic-Indic digits -> ASCII.
    aggressive=True also folds ى -> ي and ة -> ه (lossy: use for keyword/eval matching only)."""
    if not text:
        return text or ""
    text = _PRESENTATION_FORMS.sub(lambda m: unicodedata.normalize("NFKC", m.group(0)), text)
    text = _DIACRITICS.sub("", text)
    text = text.replace(_TATWEEL, "")
    text = text.translate(_ALEF_VARIANTS).translate(_DIGITS)
    if aggressive:
        text = text.translate(_AGGRESSIVE)
    return _SPACES.sub(" ", text)


def is_arabic_text(text: str, min_ratio: float = 0.5) -> bool:
    """True when most letters in `text` are Arabic (used to pick the reply language)."""
    letters = [c for c in (text or "") if c.isalpha()]
    if not letters:
        return False
    arabic = sum(1 for c in letters if "\u0600" <= c <= "\u06ff" or "\u0750" <= c <= "\u077f")
    return arabic / len(letters) >= min_ratio
