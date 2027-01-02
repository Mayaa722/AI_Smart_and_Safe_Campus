"""The fixed word list that decides when Joud's chat may offer activity cards (update spec A2 "Chat", part C).

Code chooses the cards, never the AI. This file is the whole list, so the therapist can check it in one place:
while nobody has approved it, it is listed in texts-to-approve.md as waiting for the therapist.

Rules (Maya, 2027-01-02):
- Whole words or phrases only: "calm down" or "sit down" is not "low", "boredom" is not "bored".
- A "not" just before the word cancels it: "not sad", "I'm not anxious", "مش قلقان", "مش حزينة" give nothing.
- Masculine, feminine and common Egyptian spellings are all listed.
- Panic words give no activity cards: the chat shows one button to "I'm here with you" instead (the medical help line).
"""
import re

APPROVED_BY: str | None = None  # the therapist's name, once they have checked this list

# feeling -> phrases. Checked in this order; the first feeling with a match wins. Panic comes first.
WORDS: dict[str, tuple[str, ...]] = {
    "panic": (
        "panic", "panicking", "panicky", "panic attack", "can't breathe", "cannot breathe", "cant breathe",
        "heart is racing", "my heart is pounding",
        "نوبة هلع", "هلع", "مش قادر أتنفس", "مش قادرة أتنفس", "مش قادر اتنفس", "مش قادرة اتنفس", "قلبي بيدق جامد",
    ),
    "sleep": (
        "can't sleep", "cannot sleep", "cant sleep", "couldn't sleep", "unable to sleep", "insomnia", "still awake",
        "wide awake", "trouble sleeping",
        "مش عارف أنام", "مش عارفة أنام", "مش عارف انام", "مش عارفة انام", "مش قادر أنام", "مش قادرة أنام",
        "مش قادر انام", "مش قادرة انام", "مفيش نوم", "أرق", "ارق", "صاحي لحد دلوقتي", "صاحية لحد دلوقتي",
    ),
    "anxious": (
        "anxious", "anxiety", "worried", "worrying", "nervous", "overthinking", "on edge",
        "قلقان", "قلقانة", "قلق", "متوتر", "متوترة", "خايف", "خايفة",
    ),
    "low": (
        "sad", "feel low", "feeling low", "i'm low", "im low", "feel down", "feeling down", "i'm down", "im down",
        "depressed", "unhappy", "miserable", "heartbroken",
        "حزين", "حزينة", "زعلان", "زعلانة", "مضايق", "مضايقة", "مخنوق", "مخنوقة", "مكتئب", "مكتئبة",
    ),
    "bored": (
        "bored", "lonely", "all alone", "feel alone", "feeling alone", "nothing to do",
        "زهقان", "زهقانة", "زهقت", "مليت", "ملل", "وحيد", "وحيدة", "لوحدي",
    ),
    "study": (
        "exam", "exams", "midterm", "midterms", "final exam", "deadline", "deadlines", "assignment", "assignments",
        "too much to study", "so much to study",
        "امتحان", "امتحانات", "الامتحان", "الامتحانات", "ميدترم", "تسليم", "ديدلاين", "مذاكرة", "المذاكرة",
    ),
}

# a "not" just before the word (at most one word in between: "not really sad", "مش أوي حزين" is rare; keep it simple)
NEGATIONS = ("not", "no", "never", "isn't", "aren't", "wasn't", "don't", "didn't", "مش", "مو", "ما", "مانيش", "لا")

_LETTERS = r"[\w'’]"


def _normal(text: str) -> str:
    text = text.lower().replace("’", "'").replace("ـ", "")
    return re.sub(r"[\u064B-\u0652]", "", text)  # Arabic short-vowel marks


def _patterns() -> dict[str, re.Pattern]:
    negation = "|".join(re.escape(n) for n in NEGATIONS)
    built = {}
    for feeling, phrases in WORDS.items():
        alternatives = "|".join(re.escape(_normal(p)).replace(r"\ ", r"\s+") for p in sorted(phrases, key=len, reverse=True))
        # not preceded by a "not" (with at most one short word between), and whole words on both sides
        built[feeling] = re.compile(
            rf"(?<!{_LETTERS})(?P<neg>(?:{negation})\s+(?:{_LETTERS}+\s+)?)?(?:{alternatives})(?!{_LETTERS})")
    return built


_PATTERNS = _patterns()


def _said(pattern: re.Pattern, text: str) -> bool:
    """True when at least one match is not cancelled by a "not". A phrase that itself starts with a negation
    ("can't sleep", "مش عارف أنام") is listed whole, so it is never cancelled by its own first word."""
    return any(m.group("neg") is None for m in pattern.finditer(text))


def feeling_of(message: str) -> str | None:
    """The feeling the student's own message names, or None. panic, sleep, anxious, low, bored or study."""
    text = _normal(message)
    for feeling, pattern in _PATTERNS.items():
        if _said(pattern, text):
            return feeling
    return None
