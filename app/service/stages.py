import re
from dataclasses import dataclass
from typing import Any

from app.data.normalize import fold
from app.service.context import ResolutionContext, commit_top


class Stage:
    """Base class for pipeline stages."""

    name: str = "stage"

    def apply(self, ctx: ResolutionContext) -> ResolutionContext:
        raise NotImplementedError


@dataclass
class NormalizationStage(Stage):
    """NFKD → casefold → strip diacritics → drop punctuation. Fills `normalized` + `tokens`."""

    name: str = "normalize"

    def apply(self, ctx: ResolutionContext) -> ResolutionContext:
        ctx.normalized = fold(ctx.raw)
        ctx.tokens = ctx.normalized.split()
        return ctx


@dataclass
class BaselineLookupStage(Stage):
    """The brief's strawman: lowercase tokenise, first matching token wins.

    No normalisation. No multi-word handling. Used as the floor in the
    ablation table; not part of the production pipeline.
    """

    city_to_country: dict[str, str]
    name: str = "baseline_lookup"

    def apply(self, ctx: ResolutionContext) -> ResolutionContext:
        for raw_tok in ctx.raw.lower().split():
            tok = raw_tok.strip(".,;:!?()[]{}\"'")
            if tok in self.city_to_country:
                ctx.final = self.city_to_country[tok]
                ctx.confidence = 1.0
                return ctx
        return ctx


@dataclass
class MultiwordCityScanStage(Stage):
    """Aho-Corasick scan over the normalised city set with longest-match preference.

    Score = match length (so multi-word cities beat single-word fragments) divided
    by the number of countries that share the name (ambiguity penalty).
    """

    automaton: Any
    city_to_countries: dict[str, set[str]]
    length_weighted: bool = True
    name: str = "city_scan"

    def apply(self, ctx: ResolutionContext) -> ResolutionContext:
        if not ctx.normalized:
            return ctx
        text = f" {ctx.normalized} "
        spans: list[tuple[int, int, str]] = []
        for end_idx, (city, length) in self.automaton.iter(text):
            start_idx = end_idx - length + 1
            if text[start_idx - 1] != " " or text[end_idx + 1] != " ":
                continue
            spans.append((start_idx, end_idx, city))

        kept: list[tuple[int, int, str]] = []
        for start, end, city in sorted(spans, key=lambda s: -(s[1] - s[0])):
            if not any(not (end < ks or start > ke) for ks, ke, _ in kept):
                kept.append((start, end, city))

        for start, end, city in kept:
            countries = self.city_to_countries[city]
            base = (end - start + 1) if self.length_weighted else 1.0
            score = base / len(countries)
            for c in countries:
                ctx.scores[c] = ctx.scores.get(c, 0.0) + score
            ctx.matches.append(("city", city, tuple(sorted(countries)), start, end))

        commit_top(ctx)
        return ctx


@dataclass
class CountryMentionStage(Stage):
    """Add a fixed bonus to each country whose alias appears verbatim in the address."""

    alias_patterns: dict[str, re.Pattern]
    weight: float = 5.0
    name: str = "country_mention"

    def apply(self, ctx: ResolutionContext) -> ResolutionContext:
        for c, pat in self.alias_patterns.items():
            if pat.search(ctx.raw):
                ctx.scores[c] = ctx.scores.get(c, 0.0) + self.weight
                ctx.matches.append(("country_mention", c))
        commit_top(ctx)
        return ctx


@dataclass
class PostalCodeStage(Stage):
    """Add a fixed bonus to each country whose postal-code regex matches.

    Patterns frequently overlap: an NL `1011 AB` also satisfies the bare-4-digit
    AT/BE/LU/SI patterns. To avoid rewarding every overlapping country at once,
    we keep only the **longest** match at each span — the more specific pattern
    wins (e.g. NL "1011 AB" > AT "1011").
    """

    patterns: dict[str, re.Pattern]
    weight: float = 3.0
    name: str = "postal"

    def apply(self, ctx: ResolutionContext) -> ResolutionContext:
        all_matches: list[tuple[int, int, str]] = []
        for c, pat in self.patterns.items():
            for m in pat.finditer(ctx.raw):
                all_matches.append((m.start(), m.end(), c))

        kept: list[tuple[int, int, str]] = []
        for start, end, country in sorted(all_matches, key=lambda x: -(x[1] - x[0])):
            if not any(not (end <= ks or start >= ke) for ks, ke, _ in kept):
                kept.append((start, end, country))

        for _, _, country in kept:
            ctx.scores[country] = ctx.scores.get(country, 0.0) + self.weight
            ctx.matches.append(("postal", country))

        commit_top(ctx)
        return ctx


@dataclass
class PositionPriorStage(Stage):
    """Boost candidates whose city match sits in the last third of the address."""

    boost: float = 0.5
    name: str = "position_prior"

    def apply(self, ctx: ResolutionContext) -> ResolutionContext:
        if not ctx.normalized:
            return ctx
        n = len(ctx.normalized)
        for m in ctx.matches:
            if not (m[0] == "city" and len(m) >= 5):
                continue
            _, _, countries, start, _end = m
            if start > n * 2 / 3:
                for c in countries:
                    ctx.scores[c] = ctx.scores.get(c, 0.0) + self.boost
        commit_top(ctx)
        return ctx


@dataclass
class ThresholdStage(Stage):
    """Final gate: abstain (final = None) when confidence < threshold."""

    threshold: float = 0.55
    name: str = "threshold"

    def apply(self, ctx: ResolutionContext) -> ResolutionContext:
        if ctx.final is not None and ctx.confidence < self.threshold:
            ctx.final = None
        return ctx
