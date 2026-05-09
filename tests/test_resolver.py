def test_brief_example_with_country(fixture_resolver):
    r = fixture_resolver.resolve("Nieuwendammerkade 26A-5, Amsterdam, Netherlands")
    assert r.final == "NL"
    assert r.confidence > 0.9


def test_brief_example_without_country(fixture_resolver):
    r = fixture_resolver.resolve("Nieuwendammerkade 26A-5, Amsterdam")
    assert r.final == "NL"


def test_native_country_name(fixture_resolver):
    r = fixture_resolver.resolve("Mariahilfer Straße 1, Wien, ÖSTERREICH")
    assert r.final == "AT"


def test_multi_word_city(fixture_resolver):
    r = fixture_resolver.resolve("Hauptstrasse 5, Polling in Tirol")
    assert r.final == "AT"


def test_diacritic_city(fixture_resolver):
    r = fixture_resolver.resolve("Rua A 10, São João da Madeira")
    assert r.final == "PT"


def test_postal_code_disambiguates(fixture_resolver):
    # Halle ∈ {BE, DE, NL}; PT-format postal "1250-096" pins it nowhere relevant,
    # but a NL-format "1011 AB" should boost NL.
    r = fixture_resolver.resolve("Hoofdstraat 5, 1011 AB Halle")
    assert r.final == "NL"


def test_ambiguous_no_signal_abstains(fixture_resolver):
    # Just "Halle" alone — three candidates, no tiebreaker → confidence below threshold.
    r = fixture_resolver.resolve("Halle")
    assert r.final is None


def test_unknown_city_abstains(fixture_resolver):
    # Token-only known to no city in our fixture. Resolver should abstain.
    r = fixture_resolver.resolve("Some Random Street Name 12")
    assert r.final is None
