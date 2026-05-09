from pydantic import BaseModel, Field


class ResolveRequest(BaseModel):
    address: str = Field(min_length=1, max_length=512, description="Free-form address string.")


class CandidateScore(BaseModel):
    country_code: str = Field(description="ISO 3166-1 alpha-2.")
    score: float


class ResolveResponse(BaseModel):
    country_code: str | None = Field(description="ISO 3166-1 alpha-2, or null when the resolver abstains.")
    country_name: str | None = Field(description="Human-readable country name, or null on abstain.")
    candidates: list[CandidateScore] = Field(default_factory=list, description="All scored candidates, descending.")


class HealthResponse(BaseModel):
    status: str
    version: str
    countries: int
    cities: int
