import re
from typing import Any

from app.service.context import ResolutionContext
from app.service.stages import (
    BaselineLookupStage,
    CountryMentionStage,
    MultiwordCityScanStage,
    NormalizationStage,
    PositionPriorStage,
    PostalCodeStage,
    Stage,
    ThresholdStage,
)


class Resolver:
    """Fluent builder for the address → country resolver pipeline.

    Stages compose left to right; each one mutates a shared `ResolutionContext`.
    Adding or removing a stage is one method call, which makes ablation studies
    and configuration changes a one-line edit.

    Example::

        resolver = (
            Resolver()
            .with_normalization()
            .with_city_scan(automaton, city_to_countries)
            .with_country_mention(alias_patterns)
            .with_postal_codes(postal_patterns)
            .with_position_prior()
            .with_threshold(0.55)
        )
        result = resolver.resolve("Nieuwendammerkade 26A-5, Amsterdam")
    """

    def __init__(self) -> None:
        self._stages: list[Stage] = []

    def add(self, stage: Stage) -> "Resolver":
        self._stages.append(stage)
        return self

    def with_normalization(self) -> "Resolver":
        return self.add(NormalizationStage())

    def with_baseline_lookup(self, city_to_country: dict[str, str]) -> "Resolver":
        return self.add(BaselineLookupStage(city_to_country))

    def with_city_scan(
        self,
        automaton: Any,
        city_to_countries: dict[str, set[str]],
        length_weighted: bool = True,
    ) -> "Resolver":
        return self.add(
            MultiwordCityScanStage(automaton, city_to_countries, length_weighted)
        )

    def with_country_mention(
        self,
        alias_patterns: dict[str, re.Pattern],
        weight: float = 5.0,
    ) -> "Resolver":
        return self.add(CountryMentionStage(alias_patterns, weight))

    def with_postal_codes(
        self,
        patterns: dict[str, re.Pattern],
        weight: float = 3.0,
    ) -> "Resolver":
        return self.add(PostalCodeStage(patterns, weight))

    def with_position_prior(self, boost: float = 0.5) -> "Resolver":
        return self.add(PositionPriorStage(boost))

    def with_threshold(self, threshold: float) -> "Resolver":
        return self.add(ThresholdStage(threshold))

    def resolve(self, address: str) -> ResolutionContext:
        ctx = ResolutionContext(raw=address)
        for stage in self._stages:
            ctx = stage.apply(ctx)
        return ctx

    @property
    def stage_names(self) -> list[str]:
        return [s.name for s in self._stages]
