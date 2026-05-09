from pathlib import Path

import pytest

from app.data.automaton import build_aho_automaton
from app.data.loaders import build_alias_patterns, load_aliases, load_postal_patterns
from app.service.resolver import Resolver

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA = REPO_ROOT / "data"


# Tiny fixture-only dataset. Lets unit tests run without loading 77k cities.
FIXTURE_CITIES = [
    ("Amsterdam", "NL"),
    ("Lisboa", "PT"),
    ("Lisbon", "PT"),
    ("Porto", "PT"),
    ("Paris", "FR"),
    ("Berlin", "DE"),
    ("Halle", "BE"),
    ("Halle", "DE"),
    ("Halle", "NL"),
    ("Polling in Tirol", "AT"),
    ("São João da Madeira", "PT"),
]


@pytest.fixture(scope="session")
def fixture_resolver() -> Resolver:
    automaton, city_to_countries = build_aho_automaton(FIXTURE_CITIES)
    aliases = load_aliases(DATA / "aliases" / "country_aliases.json")
    alias_patterns = build_alias_patterns(aliases)
    postal_patterns = load_postal_patterns(DATA / "postal_patterns.json")
    return (
        Resolver()
        .with_normalization()
        .with_city_scan(automaton, city_to_countries)
        .with_country_mention(alias_patterns)
        .with_postal_codes(postal_patterns)
        .with_position_prior()
        .with_threshold(0.4)
    )
