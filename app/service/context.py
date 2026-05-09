from dataclasses import dataclass, field


@dataclass
class ResolutionContext:
    """Mutable state that flows through the resolver pipeline.

    Each stage reads/writes this object and returns it. The final country
    pick lives in `final` (None means the resolver abstained), and the
    associated `confidence` is in [0, 1].
    """

    raw: str
    normalized: str = ""
    tokens: list[str] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)
    matches: list[tuple] = field(default_factory=list)
    final: str | None = None
    confidence: float = 0.0


def commit_top(ctx: ResolutionContext) -> None:
    """Pick the highest-scoring country into ctx.final and compute confidence."""
    if not ctx.scores:
        return
    top_country, top_score = max(ctx.scores.items(), key=lambda kv: kv[1])
    total = sum(ctx.scores.values())
    ctx.final = top_country
    ctx.confidence = (top_score / total) if total > 0 else 0.0
