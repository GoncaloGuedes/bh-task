import json
import re
from pathlib import Path
from typing import Iterator

CityRow = tuple[str, str]


def iter_cities(path: Path) -> Iterator[CityRow]:
    """Yield (city, country) pairs from a JSON-lines `cities.jsonl`."""
    with path.open(encoding="utf-8") as f:
        for line in f:
            obj = json.loads(line)
            yield obj["city"], obj["country"]


def load_cities(path: Path) -> list[CityRow]:
    return list(iter_cities(path))


def load_aliases(path: Path) -> dict[str, list[str]]:
    """Load `country_aliases.json`: ISO-2 → list of native/EN/ASCII names."""
    return json.loads(path.read_text(encoding="utf-8"))


def load_postal_patterns(path: Path) -> dict[str, re.Pattern]:
    """Load `postal_patterns.json` and compile each regex."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {c: re.compile(p, re.IGNORECASE) for c, p in raw.items()}


def build_alias_patterns(aliases: dict[str, list[str]]) -> dict[str, re.Pattern]:
    """One regex per country matching any of its aliases as a whole word, case-insensitive."""
    out: dict[str, re.Pattern] = {}
    for c, names in aliases.items():
        cleaned = sorted({n.strip() for n in names if n.strip()}, key=len, reverse=True)
        joined = "|".join(re.escape(n) for n in cleaned)
        out[c] = re.compile(rf"(?<!\w)(?:{joined})(?!\w)", re.IGNORECASE)
    return out
