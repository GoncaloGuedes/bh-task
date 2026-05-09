import re
import unicodedata

_PUNCT = re.compile(r"[^\w\s]+", re.UNICODE)
_WS = re.compile(r"\s+")


def fold(s: str) -> str:
    """Normalise text for index/query matching.

    NFKD decomposition → strip non-ASCII bytes (drops diacritics) → casefold
    → drop punctuation → collapse whitespace.
    """
    s = unicodedata.normalize("NFKD", s)
    s = s.encode("ascii", "ignore").decode()
    s = s.casefold()
    s = _PUNCT.sub(" ", s)
    return _WS.sub(" ", s).strip()
