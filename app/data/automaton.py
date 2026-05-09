from collections import defaultdict
from typing import Iterable

import ahocorasick

from app.data.normalize import fold

CityRow = tuple[str, str]


def build_baseline_index(cities: Iterable[CityRow]) -> dict[str, str]:
    """Lowercase city → first-seen country.

    Used by the brief's strawman baseline. First writer wins on collisions —
    deterministic but arbitrary. Production lookups should use the AC automaton.
    """
    out: dict[str, str] = {}
    for city, country in cities:
        out.setdefault(city.lower(), country)
    return out


def build_aho_automaton(
    cities: Iterable[CityRow],
) -> tuple[ahocorasick.Automaton, dict[str, set[str]]]:
    """Build an Aho-Corasick automaton over normalised city names.

    Returns the automaton plus a `normalised_city → {countries}` map, since the
    same city name can map to several countries (`Costa` ∈ {FR, IT, PT}).
    """
    city_to_countries: dict[str, set[str]] = defaultdict(set)
    for city, country in cities:
        city_to_countries[fold(city)].add(country)

    automaton: ahocorasick.Automaton = ahocorasick.Automaton()
    for normalised in city_to_countries:
        if len(normalised) >= 2:  # drop single-letter junk
            automaton.add_word(normalised, (normalised, len(normalised)))
    automaton.make_automaton()
    return automaton, dict(city_to_countries)
