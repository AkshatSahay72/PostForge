import re

from app.renderer.schemas import RenderConfig

_DIGIT_TRANSLATION = str.maketrans("०१२३४५६७८९੦੧੨੩੪੫੬੭੮੯", "01234567890123456789")
_NUM_PATTERN = re.compile(r"(?<![A-Za-z])\d+")
_CURRENCY_PATTERN = re.compile(r"(?:[₹$€£%]|\brs\.?\b|\binr\b)", re.IGNORECASE)

# Un-grounded superlatives & claim words across en / hinglish / hi / pa
_CLAIM_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, re.IGNORECASE)
    for pat in (
        r"\bbest\b",
        r"\bcheapest\b",
        r"\bnumber\s+one\b",
        r"\bno\.?\s*1\b",
        r"#1\b",
        r"\bguaranteed\b",
        r"\bpure\b",
        r"\bcertified\b",
        r"\bsince\b",
        r"\boldest\b",
        r"\baward(?:ed|-winning)?\b",
        r"\bfamous\b",
        r"\boriginal\b",
        r"\bauthentic\b",
        r"\bsabse\s+sasta\b",
        r"\bsabse\s+accha\b",
        r"\basli\b",
        r"\bshuddh\b",
        r"सर्वश्रेष्ठ",
        r"सबसे\s+सस्ता",
        r"शुद्ध",
        r"ਅਸਲੀ",
        r"ਸ਼ੁੱਧ",
        r"ਸਭ\s+ਤੋਂ\s+ਸਸਤਾ",
    )
)

_SAFE_CAPITALIZED_WORDS = {
    "i", "we", "our", "you", "your", "us", "the", "a", "an", "and", "or", "for", "at", "in", "on", "to", "with", "from", "by", "of",
    "new", "fresh", "stock", "arrived", "arrivals", "today", "now", "open", "closed", "visit", "call", "order", "shop", "store",
    "counter", "morning", "evening", "weekend", "daily", "local", "quality", "special", "offer", "deal", "sale", "inside",
    "limited", "time", "welcome", "thank", "thanks", "grateful", "ready", "items", "products", "product", "batch", "big",
    "delivery", "pickup", "service", "book", "booking", "hours", "update", "behind", "scenes", "working", "great", "prices",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "oct", "nov", "dec",
    "diwali", "holi", "lohri", "baisakhi", "rakhi", "navratri", "eid", "christmas", "india", "punjab",
    "naya", "aaj", "dukaan", "khula", "taza", "maal", "shukriya", "dhanyawad", "gaya", "hai", "humari", "apni",
}


def extract_numeric_and_currency_tokens(text: str) -> tuple[set[str], set[str]]:
    normalized = text.translate(_DIGIT_TRANSLATION)
    numbers = set(_NUM_PATTERN.findall(normalized))
    symbols = {m.lower().rstrip(".") for m in _CURRENCY_PATTERN.findall(normalized)}
    return numbers, symbols


def strip_unallowed_numbers(text: str, allowed_nums: set[str], allowed_syms: set[str]) -> str:
    if not text:
        return text
    out_words: list[str] = []
    for tok in text.split():
        nums, syms = extract_numeric_and_currency_tokens(tok)
        if (nums - allowed_nums) or (syms - allowed_syms):
            continue
        out_words.append(tok)
    return " ".join(out_words).strip()


def _check_ungrounded_claims(text: str, allowed_lower: str, field_name: str) -> None:
    for pat in _CLAIM_PATTERNS:
        for m in pat.finditer(text):
            matched = m.group(0).lower()
            if matched not in allowed_lower:
                raise ValueError(
                    f"Do not invent unverified claim '{m.group(0)}' in '{field_name}'; use only confirmed shop facts or user input."
                )


def _check_ungrounded_proper_nouns(text: str, allowed_lower: str, field_name: str) -> None:
    # Check non-sentence-initial capitalized Latin words in normal prose (skipping all-Title-Case headlines/chips)
    sentences = re.split(r"[.!?\n]+", text)
    for sent in sentences:
        words = re.findall(r"[A-Za-z][A-Za-z'-]*", sent)
        if len(words) >= 2 and all(w[0].isupper() for w in words):
            continue  # Title-cased headline / badge / chip
        for idx, w in enumerate(words):
            if idx == 0:
                continue  # sentence start
            if w.isupper() and len(w) <= 4:
                continue  # short badge/acronym like NEW / CTA
            if w[0].isupper() and len(w) >= 3:
                wl = w.lower()
                if wl in _SAFE_CAPITALIZED_WORDS:
                    continue
                if wl not in allowed_lower:
                    raise ValueError(
                        f"Do not invent unverified name or place '{w}' in '{field_name}'; use only confirmed facts or user input."
                    )


def validate_grounded_copy(
    cfg: RenderConfig,
    captions: list[str] | None,
    allowed_source_text: str,
    *,
    strict_claims_and_names: bool = True,
) -> None:
    """Ensure NO output slot or caption invents digits, %, currency, claims, or names not in allowed_source_text."""
    input_nums, input_syms = extract_numeric_and_currency_tokens(allowed_source_text)
    allowed_lower = allowed_source_text.lower()

    fields_to_check: list[tuple[str, str]] = []
    for fname in ("headline", "subline", "badge_text", "price", "cta", "hook", "story_line", "closing", "signoff", "story_caption"):
        val = getattr(cfg, fname, None)
        if val:
            fields_to_check.append((fname, val))
    for i, chip in enumerate(getattr(cfg, "detail_chips", None) or []):
        if chip:
            fields_to_check.append((f"detail_chips[{i}]", chip))
    for item in cfg.texts:
        if item.text:
            fields_to_check.append((item.zone, item.text))
    for i, cap in enumerate(captions or []):
        if cap:
            fields_to_check.append((f"captions[{i}]", cap))

    for fname, val in fields_to_check:
        out_nums, out_syms = extract_numeric_and_currency_tokens(val)
        if (out_nums - input_nums) or (out_syms - input_syms):
            raise ValueError(
                f"Do not invent numbers, prices, or discounts in '{fname}' that were not in the user's input or confirmed facts."
            )
        if strict_claims_and_names:
            _check_ungrounded_claims(val, allowed_lower, fname)
            # Only check proper nouns on copy slots (not hashtags in captions)
            if not fname.startswith("captions"):
                _check_ungrounded_proper_nouns(val, allowed_lower, fname)
