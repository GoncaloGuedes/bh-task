import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException

from app import __version__
from app.api.countries import country_name
from app.api.schemas import (
    CandidateScore,
    HealthResponse,
    ResolveRequest,
    ResolveResponse,
)
from app.service.factory import DEFAULT_THRESHOLD, build_default_resolver

logger = logging.getLogger("resolver")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

REPO_ROOT = Path(__file__).resolve().parents[2]
CITIES_PATH = Path(os.environ.get("CITIES_PATH", REPO_ROOT / "data" / "dataset" / "cities.jsonl"))
ALIASES_PATH = Path(os.environ.get("ALIASES_PATH", REPO_ROOT / "data" / "aliases" / "country_aliases.json"))
POSTAL_PATH = Path(os.environ.get("POSTAL_PATH", REPO_ROOT / "data" / "postal_patterns.json"))
_threshold_env = os.environ.get("RESOLVER_THRESHOLD")
THRESHOLD = float(_threshold_env) if _threshold_env else DEFAULT_THRESHOLD


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("loading resolver: cities=%s aliases=%s postal=%s threshold=%s",
                CITIES_PATH, ALIASES_PATH, POSTAL_PATH, THRESHOLD)
    resolver = build_default_resolver(CITIES_PATH, ALIASES_PATH, POSTAL_PATH, threshold=THRESHOLD)
    # Touch the AC stage so we can report its index size on /health
    city_scan = next((s for s in resolver._stages if getattr(s, "name", "") == "city_scan"), None)
    cities = len(getattr(city_scan, "city_to_countries", {}) or {}) if city_scan else 0
    countries = len({c for cs in (getattr(city_scan, "city_to_countries", {}) or {}).values() for c in cs}) if city_scan else 0
    app.state.resolver = resolver
    app.state.cities = cities
    app.state.countries = countries
    logger.info("resolver ready: %d cities, %d countries", cities, countries)
    yield


app = FastAPI(
    title="Address → Country Resolver",
    version=__version__,
    description="Identifies the country of a free-form postal address.",
    lifespan=lifespan,
)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        version=__version__,
        countries=app.state.countries,
        cities=app.state.cities,
    )


@app.post("/resolve", response_model=ResolveResponse)
def resolve(req: ResolveRequest) -> ResolveResponse:
    resolver = getattr(app.state, "resolver", None)
    if resolver is None:
        raise HTTPException(status_code=503, detail="resolver not initialised")

    ctx = resolver.resolve(req.address)
    candidates = sorted(
        (CandidateScore(country_code=c, score=round(s, 4)) for c, s in ctx.scores.items()),
        key=lambda c: -c.score,
    )
    return ResolveResponse(
        country_code=ctx.final,
        country_name=country_name(ctx.final),
        candidates=candidates,
    )
