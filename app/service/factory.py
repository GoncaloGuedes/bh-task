"""Build a fully-configured production resolver from on-disk data files."""

from pathlib import Path

from app.data.automaton import build_aho_automaton
from app.data.loaders import (
    build_alias_patterns,
    load_aliases,
    load_cities,
    load_postal_patterns,
)
from app.service.resolver import Resolver

DEFAULT_THRESHOLD = 0.55


def build_default_resolver(
    cities_path: Path,
    aliases_path: Path,
    postal_path: Path,
    threshold: float = DEFAULT_THRESHOLD,
) -> Resolver:
    """Production resolver: normalize → city scan → country mention → postal → position → threshold.

    The threshold default (0.55) is the value tuned on the dev split that keeps
    `accuracy-on-commit ≥ 0.99` in mode D (worst case) on the eval set. Lower it
    to commit more often at the cost of precision.
    """
    cities = load_cities(cities_path)
    aliases = load_aliases(aliases_path)
    postal_patterns = load_postal_patterns(postal_path)
    alias_patterns = build_alias_patterns(aliases)
    automaton, city_to_countries = build_aho_automaton(cities)

    return (
        Resolver()
        .with_normalization()
        .with_city_scan(automaton, city_to_countries, length_weighted=True)
        .with_country_mention(alias_patterns)
        .with_postal_codes(postal_patterns)
        .with_position_prior()
        .with_threshold(threshold)
    )
