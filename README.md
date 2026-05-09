<p align="center">
  <img src="docs/assets/bullhorn-logo.png" alt="Bullhorn" width="320" />
</p>

<h1 align="center">Address → Country Resolver</h1>

<p align="center">
  <em>Bullhorn — Junior AI Engineer Task</em>
</p>

<p align="center">
  <em>By Gonçalo Guedes</em>
</p>

---

## Overview

HTTP service that takes a free-form postal address and returns the country it belongs to.

Example:

```http
POST /resolve
Content-Type: application/json

{ "address": "Nieuwendammerkade 26A-5, Amsterdam" }
```

```json
{"country_name": "Netherlands" }
```

---

## Why this README starts with questions

The task is open-ended. Before writing any code, the most useful thing to do is to **surface the missing requirements** so we don't spend hours optimising the wrong thing.

Each question below materially changes the architecture, and none of them can be answered by reading the brief alone.

---

## Open Questions

### 1. Quality bar — precision vs recall

- What target **precision** and **recall** do we need? 95/95? 99/80? 80/99?
- Is there an acceptable **abstain rate**? Is it OK for the service to respond `country: null` when it is unsure, or must it always commit to a country?
- **Cost of a wrong answer vs. cost of no answer.** In Bullhorn's context, an address misclassified as the wrong country could route a candidate to the wrong jurisdiction, tax/data-protection regime, or recruiter. That suggests **precision over recall**, with abstention preferred to a guess. Needs confirmation.

### 2. Throughput, latency, SLA

- Expected **request rate**? 1 RPS, 100 RPS, 10 k RPS? Drives whether we need a single in-process dictionary, a Redis-backed index, or sharding.
- **Latency target**? A 50 ms p99 budget rules out heavy ML. A 500 ms budget opens the door to a small transformer-based parser.
- **Synchronous request/response**, or **batch**? Batch endpoints amortise normalisation.
- **Hardware.** Will this run on-premises or in the cloud? CPU, GPU, or edge devices? This affects our choice of algorithms and data structures.

### 3. Input contract

- **Encoding guarantees.** UTF-8 from upstream, or do we need to defend against Latin-1 / Windows-1252?
- **PII / logging.** Addresses are personal data. What can we log? GDPR-relevant given the EU-heavy dataset.
- **Length bounds.** Max input length we should accept before rejecting with `413`?

### 4. Failure modes & UX

- When the city is genuinely ambiguous (e.g. "Paris" with no other signal — could be FR, US-TX, US-KY, CA-ON …), do we:
  - (a) return the most populous match,
  - (b) return all candidates,
  - (c) abstain?
- Are downstream consumers prepared to handle `country: null`, or do they expect a non-null string at all times?

### 5. Operations

- **Auth model.** Open service behind an internal LB, or does it need API keys / mTLS / OIDC?
- **Rate limiting.** Do we need to protect against abuse, or is this an internal service with trusted clients?
- **Index updates.** Rebuild image and redeploy, or hot reload via an admin endpoint?
- **Observability stack.** What does Bullhorn already use — Datadog, Prometheus, OpenTelemetry?

---

## Working Assumptions

These are the assumptions we will run with until any of the questions above are answered differently. They are intentionally captured in one place so reviewers can challenge them.

| # | Assumption | Why | What changes if wrong |
|---|------------|-----|------------------------|
| A1 | Precision is more valuable than recall. Abstain when unsure. | CRM/ATS misroute is more painful than a missing answer. | If recall is king, lower the abstention threshold and add fuzzy matching. |
| A2 | p99 latency target = 50 ms on one CPU core, < 200 MB RAM. | Reasonable for an in-process FastAPI service. | If sub-10 ms is required, switch to a different programming language and use lower-level caches and indexes. |
| A3 | Throughput target = 200 RPS. | Stateless in-memory service trivially scales by replica count. | If a single pod must handle 10 k RPS, switch to Rust/Go or a shared cache. |
| A4 | v1 covers the 15 countries in the provided dataset. | Matches the data we have; extending coverage is a documented data drop. | If global coverage is required, bake in GeoNames `cities500` (~200 k cities, ~5 MB). |
| A5 | Input = single UTF-8 string, ≤ 512 chars, city always present. | Per the task brief. | If we receive pre-segmented input, expose a second endpoint that skips parsing. |
| A6 | Raw addresses are PII; never logged at `INFO`. Only a hashed fingerprint and the resolved country. | GDPR. Defensive default. | If the business needs raw-address logs for debugging, gate behind a flag with a retention policy. |
| A7 | No external network calls at request time. | Per the task brief. | N/A. |

---

## Exploratory Data Analysis

Before committing to a solution we need to understand the data we are dealing with. Numbers like the size of the city index, the share of multi-word city names, how often the same name maps to multiple countries, how often the country is actually written in the address, or how often a postal code is present, all directly shape which heuristics are worth building and which are dead ends. Designing the resolver without first looking at the data risks optimising the wrong thing.

The full analysis lives in [`notebooks/01_eda.ipynb`](notebooks/01_eda.ipynb), with embedded outputs and charts. The findings below summarise what came out of it.

### Findings

**Dataset shape**

- 595 k labelled addresses, 77 k city → ISO-2 mappings, 15 distinct countries on both sides.
- 75 k duplicate addresses (~12.6 %). Any train/holdout split must dedupe first to avoid leakage that inflates accuracy.

**Class imbalance is severe**

- FR alone is 43 % of the address dataset (257 k), followed by NL (15 %), DE (9 %), PL (7 %).
- The tail (RO, LU, AT, SE) has between 272 and 3 100 rows.
- Implication: any aggregate accuracy figure is dominated by FR. We must report **per-country** precision and recall, not just a micro-averaged number, otherwise the long tail can be silently broken.

**City-name ambiguity is real but smaller than expected**

- After normalisation (NFKD + casefold + strip diacritics), only ~0.5 % of city names map to more than one country. The rest are unambiguous.
- The collisions that exist are nasty though: `costa` [FR, IT, PT], `halle` [BE, DE, NL], `bystre` [CZ, PL, SK], `barca` [IT, PT, SK].
- Implication: a city hit alone is a strong-enough signal in the vast majority of cases, but we still need a deterministic tiebreaker for the ambiguous slice.

**Multi-word city names are common**

- 25.7 % of cities in the index are multi-word (e.g. *Polling in Tirol*, *São João da Madeira*, *Quinta de Santa Maria*). Some are 4–9 words long.
- Implication: the naive whitespace-tokenise-and-lookup approach in the brief is structurally broken on a quarter of the index. We need n-gram / longest-match scanning, ideally via an Aho-Corasick automaton.

**Address text is messy**

- 33 % of addresses are entirely UPPERCASE, 33 % entirely lowercase, the rest mixed.
- 60 % of addresses contain **no comma at all** (e.g. `"Mitterweg Angath"`, `"Lochbödele Landeck Austria"`). We cannot rely on punctuation to segment street / city / country.
- 30 % of addresses contain non-ASCII characters. The share is much higher in some countries: CZ 85 %, SK 80 %, EE 78 %, SE 71 %, PL 66 %, SI/DE/AT/FR 33–39 %.
- Implication: normalisation (NFKD + casefold + strip diacritics) is mandatory. Punctuation- or casing-based parsing is unreliable. Anything that compares strings with `==` is going to fail.

**Country mention is a weak primary signal**

- Only 29 % of addresses contain their own country name in any language (`"France"`, `"Nederland"`, `"Österreich"`, `"Belgique"`, `"AT"`, …).
- The rate is roughly uniform across countries (28–31 %), so this is not a per-country quirk — it is a property of the dataset itself.
- Implication: when a country is mentioned, it is a very strong signal. But we cannot require it: 71 % of rows have nothing of the kind. Country mention is a confirmer, not a primary input.

**Postal codes are weaker than they look**

- Only 21 % of addresses match their own country's postal-code pattern.
- DE matches in 2.2 %, IT in 0.3 %, EE and RO in 0 %. These countries' rows in the dataset simply do not contain postcodes.
- The patterns themselves overlap heavily: a 5-digit number satisfies the regex for FR, DE, IT, EE, LU, SE *and* SK simultaneously. A 4-digit one matches AT, BE, LU, SI.
- Implication: postal codes alone almost never disambiguate a country. They are useful as a tiebreaker when combined with a city hit, never as a primary signal.

**The naive city lookup is already a strong baseline**

- Multi-word n-gram scan (1- to 4-grams) against the normalised city set produces ≥ 1 hit on **93.9 %** of addresses, and includes a city from the labelled country on **91.8 %** of them.
- Per-country: PT, RO, SE, PL, CZ all clear 99 %. FR sits at 91 %, BE at 89 %.
- **EE is an outlier at 31 %** — Estonian addresses contain administrative units (`Küla`, `Vald`, `Linnaosa`) that are not present in `cities.jsonl`. This looks like a coverage gap in the data, not a method failure, and will need a targeted fix (richer Estonian city/locality list).

**The hard slice**

- Addresses with no comma, no postal code, no country mention, and a single short token that happens to be ambiguous (e.g. `"Mosen Wünschendorf/Elster"`, or rows where the labelled city is simply not in the index) are where the resolver will struggle. They are a small fraction but they are the right place to spend time on confidence calibration and abstention.

### What this means for the design

1. **Primary signal**: multi-word city scan over a normalised index. Already gets us to ~92 % on a 30 k random sample, before any tiebreaker.
2. **Tiebreakers** (invoked only when the city scan does not point to a single country): country mention first, then postal-code pattern. Each adds points to a per-country score; the highest score wins; ties below a confidence threshold abstain.
3. **Normalisation pipeline**: NFKD → casefold → strip diacritics → collapse punctuation → tokenise. Applied identically to the index and to the input.
4. **EE coverage gap**: documented as a known limitation; needs a dataset patch before Estonian support can be called production-ready.
5. **Evaluation**: dedupe addresses, stratified holdout by country, report per-country precision and recall plus an overall confusion matrix. Headline numbers must be the **macro** average, not the micro one.

---

## Solution Plan

The plan is to **start from the task's recommendation and add improvements one at a time**, measuring the lift each addition produces against the same eval set. This makes the design defensible: every component justifies itself with numbers, not with intuition.

### Baseline

The naive method described in the task, implemented exactly as stated:

> *"Index each city to its corresponding country. Given an address, split it into tokens and search for each token in the index; when a match is found, return the corresponding country."*

- Lowercase the address.
- Whitespace tokenise.
- For each token, look it up in the city index.
- Return the country of the **first** match. If nothing matches, return `null`.

We expect this to do badly. EDA already tells us why:

- **25 % of cities are multi-word** → token-level lookup loses them entirely.
- **30 % of addresses contain non-ASCII characters** → exact-match against an unnormalised index fails on diacritics.
- **First-match wins** → when a street name happens to be a city name elsewhere (`"Berlin Street, Amsterdam"`), the wrong country is returned.
- **No tiebreaker, no confidence** → ambiguous cities (`"Halle"` ∈ {BE, DE, NL}) resolve arbitrarily.

The baseline is not there to win — it is there to set the floor and to expose concrete failure cases that drive the next steps.

### Improvements (incremental)

Each step is added on top of the previous one. After each step we re-run the full eval suite (see below) and record the per-country and macro lift. If a step does not produce a meaningful lift, it is dropped.

| # | Step | What it fixes | Why this order |
|---|------|---------------|----------------|
| 1 | **Unicode normalisation** (NFKD → casefold → strip diacritics → collapse punctuation) | The 30 % non-ASCII rows; mixed casing; punctuation noise. | Mandatory pre-processing for everything that follows. |
| 2 | **Multi-word city scan** via Aho-Corasick over the normalised city index, with longest-match preference (1- to 4-grams). | The 25 % multi-word cities the baseline drops; arbitrary first-match. | Replaces the baseline lookup. Single biggest expected lift. |
| 3 | **Length-weighted city score**: a 5-token city match is stronger evidence than a 1-token one. | `"São João da Madeira"` outweighs an accidental `"São"`. | Cheap tweak; turns the city scan into a ranked signal. |
| 4 | **Country-mention tiebreaker**: alias map per ISO-2 (English + native names + ISO codes). | The ambiguous-city slice (`Halle`, `Costa`, `Bystre` …); confirmation when present. | Free precision boost. |
| 5 | **Postal-code regex tiebreaker** (per-country pattern). | The remaining ambiguous slice when a postal code is present. | Combines with city signal to disambiguate; weak alone. |
| 6 | **Position prior**: cities tend to appear toward the end of an address, before the postal code; street names appear earlier. | Street-name / city-name collisions (`"Berlin Street"`). | Cheap, weak, but disambiguates a known failure mode. |
| 7 | **Confidence score + abstention threshold**: combine the per-country score into a confidence in [0, 1]; below a threshold return `country: null`. | The hard slice we cannot resolve confidently. Aligns with assumption A1 (precision over recall). | The threshold is tuned on the dev split, locked before final eval. |

**Explicitly out of scope for v1:**

- **Fuzzy / phonetic matching** for typos (`"Amstedam"` → `"Amsterdam"`, `"Port"` → `"Porto"`). The cost in false positives is high (`"Port"` is one edit away from `Porto`, `Pori`, `Portel`, `Portbou`, …) and the lift on this dataset, where typos are not common, is unlikely to be worth it. Documented as future work.
- **Learned scoring weights** (e.g. logistic regression over features). The hand-tuned scalar weights are simple to inspect and to tune on the dev slice; a learned model adds complexity and an ML-ops surface that the 3-4 hour budget does not justify. Documented as future work.

### Evaluation methodology

Eval data preparation, done **once**, before any algorithm runs:

1. **Dedupe** the 595 k addresses (75 k duplicates removed).
2. **Stratified split by country** (preserves the long tail: RO has only 272 rows): 90 % dev, 10 % eval. The eval split is locked and touched only once at the end.
3. Save the artifacts under `data/eval/` so every iteration runs on the same rows.

Eval is run in **four modes**, all on the same eval split:

| Mode | What we strip from the address before scoring | What it tests |
|------|------------------------------------------------|---------------|
| **A — As-is** | Nothing. | Best-case behaviour with all signals present. |
| **B — Country-stripped** | Remove every country alias (English, native, ISO codes). | Forces the resolver to work without the easy 29 %. Matches the brief's example *"Nieuwendammerkade 26A-5, Amsterdam"*. |
| **C — Postal-stripped** | Remove every per-country postal-code pattern. | Isolates the contribution of the postal signal. |
| **D — Both stripped** | Country + postal removed. | Worst case: city signal alone. |

The drop from A to D measures how much the resolver leans on the easy signals. A small drop = robust. A large drop = fragile.

Metrics reported per mode:

- **Per-country precision, recall, F1.**
- **Macro-averaged F1** as the headline number (never micro — FR alone is 43 % of rows and would dominate it).
- **Abstention rate** and **accuracy on non-abstained predictions** (precision conditional on commit).
- **Confusion matrix** for failure analysis (we expect BE↔NL↔FR and CZ↔SK confusions).
- **Calibration curve**: predicted-confidence buckets vs observed accuracy. Tells us whether the abstention threshold sits in the right place.

Also reported per mode: a **slice analysis** by `has_comma`, `has_country_mention`, `has_postal_code`, address length bucket. Not for the headline; for understanding which sub-population of addresses is breaking.

### Ablation table — measured on the dev sample

Each row adds one stage to the previous one. Numbers are macro F1 on a stratified 10 k dev sample, four modes per row.

```
config                              A_F1   B_F1   C_F1   D_F1   abstain
naive baseline                      0.832  0.830  0.832  0.830   0%
+ normalisation (no decision)       0.000  0.000  0.000  0.000   100%
+ AC multi-word city scan           0.974  0.969  0.974  0.969   ~0%
+ length-weighted scoring           0.976  0.971  0.976  0.971   ~0%
+ country-mention tiebreaker        0.984  0.971  0.984  0.971   ~0%
+ postal-code tiebreaker            0.985  0.971  0.984  0.971   ~0%
+ position prior                    0.986  0.974  0.984  0.972   ~0%
+ threshold = 0.55 (precision-tuned)0.946  0.927  0.985  0.974   ~7%  (tuned to keep acc-on-commit ≥ 0.99 in mode D)
```

The single biggest lift is the AC multi-word scan over the normalised index (+0.14 over the strawman). Country mention contributes ~0.013 in mode A, zero in mode D by construction (the country has been stripped). Postal code is a small tiebreaker. Position prior is marginal.

The naive baseline is significantly stronger than first predicted (~0.83, not ~0.45) because most addresses contain at least one ASCII city token that lowercase-equals an entry in the city set; first-match-wins finds it. The 25 % multi-word cities show up in *recall* but enough single-token signal exists for the strawman to fluke through. The lift over baseline is still ~14 macro F1 points and far more robust under stripping.

### Threshold choice — precision over recall (assumption A1)

Threshold tuned on dev to the **lowest value that still keeps `acc-on-commit ≥ 0.99` in mode D**. Result: **t = 0.55**.

### Results on the locked eval split (52 017 rows)

```
mode                   F1     accuracy   acc-on-commit   abstain
A — as-is              0.936   0.820     0.9991          18.0 %
B — country stripped   0.917   0.797     0.9986          20.1 %
C — postal stripped    0.987   0.984     0.9992           1.5 %
D — both stripped      0.979   0.980     0.9987           1.9 %
```

**99.87–99.92 %** of committed predictions are correct across all modes. In the realistic worst-case (mode D, no country, no postal — the brief's own example shape), the resolver still resolves 98 % of inputs and is wrong on only 1.3 ‰ of the ones it commits to.

Per-country F1 in mode D ranges from **0.873** (LU, the weakest, abstains aggressively to keep precision = 0.99) up to **1.000** (EE, RO, SE). LU's small support (150 rows) and proximity to FR/BE/DE on postcode and city overlap make it the long-tail challenge. EE was flagged in EDA as a worry (low city-hit rate) but in practice scores 1.000 — country mention and postcode patterns rescue it.

The mode-A abstain rate (18 %) is higher than mode D (1.9 %) because more candidates score in mode A, the top/total ratio dilutes, and the threshold rejects. This is a known scoring artefact, not a real precision problem; the acc-on-commit number stays at 99.9 % in both modes. A future tweak (additive confidence boost when multiple signals agree) would reduce the dilution.

### Latency

5 000-call benchmark on a single CPU core, full pipeline:

```
mean   p50    p95    p99    p99.9   max
15.6   14.9   24.1   28.3   71.4    161.6   (microseconds)
```

A2 budget = 50 ms p99. Achieved 28 µs. **~1700 × under budget.** A single core can sustain ~30 k RPS — the 200 RPS target (A3) is trivially met by one pod.

---

## Service

The resolver pipeline is exposed as an HTTP service in `app/`. The directory layout follows the **request / business / data** separation from the brief:

```
app/
  api/            # request layer — FastAPI app, routes, schemas, country-code helpers
    main.py
    schemas.py
    countries.py
  service/        # business layer — pipeline & stages, threshold default
    resolver.py        # builder: Resolver().with_normalization()...
    stages.py          # NormalizationStage, MultiwordCityScanStage, ...
    context.py         # ResolutionContext + commit_top()
    factory.py         # build_default_resolver(...) — wires everything together
  data/           # data layer — load + index
    loaders.py         # cities, aliases, postal patterns
    automaton.py       # build Aho-Corasick over cities
    normalize.py       # fold(): NFKD → casefold → strip diacritics
data/             # on-disk artifacts (not code)
  dataset/cities.jsonl
  aliases/country_aliases.json
  postal_patterns.json
tests/
Dockerfile
pyproject.toml
```

The boundary between layers is enforced by import direction: `api → service → data`. No layer ever reaches across or upward. Replacing FastAPI with another HTTP framework, or the AC automaton with a different index, is a single-file change.

### Why FastAPI

- **Type-driven validation.** Pydantic models (`ResolveRequest`, `ResolveResponse`) catch malformed input *before* it reaches business logic. `min_length=1`, `max_length=512` on the address field is enforced by the framework: a 600-character payload returns `422`, not a stack trace. This is also where assumption A5 (≤ 512 chars) is enforced.
- **Free OpenAPI / Swagger.** `GET /docs` is auto-generated from the schemas. Reviewers, integrators and the Bullhorn QA team get an interactive contract at zero documentation cost.
- **ASGI / uvicorn.** Single-process throughput is plenty for the 200 RPS target (A3); adding workers is a `--workers N` flag if needed. The pipeline itself is sub-millisecond, so we are not CPU-bound until we exceed ~30 k RPS per core.
- **Lifespan hooks.** The whole point of this service is that the index lives in memory and is shared across requests. FastAPI's `lifespan` context lets us load `cities.jsonl`, build the Aho-Corasick automaton, and compile the alias/postal regexes **once at startup**, store them on `app.state`, and reuse them for every request. A per-request build would be a 1 s cold path; a startup build is a one-time 1 s.
- **TestClient.** The same FastAPI app can be exercised in-process by `pytest` via `fastapi.testclient.TestClient`, so the integration tests run without spinning up a real server.

### Why a fluent builder for the pipeline

`Resolver().with_normalization().with_city_scan(...).with_country_mention(...)…` is verbose on purpose. Each `with_*` call wires one stage; removing one is one line. This made the ablation study cheap (the notebook drives the same code with different stage stacks), and it makes future iteration cheap: adding fuzzy matching is a new `with_fuzzy_fallback(...)` method, not a refactor of the resolver.

The shared `ResolutionContext` is a dataclass that flows through the pipeline. Every stage either fills metadata (`normalized`, `tokens`) or adds to a `scores: dict[ISO2, float]`. The final stage (`ThresholdStage`) decides commit or abstain. This is intentionally simple — no dependency graph, no side effects, no orchestration framework.

### Endpoints

- `POST /resolve` — body `{"address": "..."}` → `{country_code, country_name, candidates[]}`.
- `GET /health` — service status, index size, and version. Used by the Docker `HEALTHCHECK` and intended for k8s liveness/readiness probes.
- `GET /docs` — auto-generated Swagger UI.
- `GET /openapi.json` — raw OpenAPI 3 spec, for client generation.

### Run locally (uv)

```bash
# install deps and run the service
uv run --with fastapi --with "uvicorn[standard]" --with pydantic --with pyahocorasick \
    uvicorn app.api.main:app --reload --port 8000

# in another shell
curl -s -X POST http://localhost:8000/resolve \
    -H 'Content-Type: application/json' \
    -d '{"address":"Nieuwendammerkade 26A-5, Amsterdam"}'
# → {"country_code":"NL","country_name":"Netherlands","candidates":[...]}

open http://localhost:8000/docs
```

### Run via Docker

```bash
docker build -t bh-resolver .
docker run --rm -p 8000:8000 bh-resolver
```

The image bakes in `data/dataset/cities.jsonl`, `data/aliases/country_aliases.json` and `data/postal_patterns.json`. Override their paths or the abstention threshold via env:

```bash
docker run --rm -p 8000:8000 \
    -e CITIES_PATH=/custom/cities.jsonl \
    -e ALIASES_PATH=/custom/aliases.json \
    -e POSTAL_PATH=/custom/postal_patterns.json \
    -e RESOLVER_THRESHOLD=0.5 \
    -v $(pwd)/custom:/custom:ro \
    bh-resolver
```

#### Why a multi-stage Docker build

The `Dockerfile` has two stages:

1. **`builder`** — `python:3.11-slim` with `gcc` installed so `pip install pyahocorasick` can compile the C extension. Dependencies are installed into `/root/.local` via `pip install --user`, which is a self-contained tree we can copy elsewhere.
2. **`runtime`** — also `python:3.11-slim`, but **without** `gcc` and the rest of the build toolchain. We `COPY --from=builder /root/.local /root/.local` to bring the wheels in, and the application source on top.

Reasons:

- **Smaller, safer image.** The runtime image does not ship a compiler, headers, or `apt` build dependencies. Smaller surface = fewer CVEs, faster pulls, smaller blast radius.
- **Deterministic builds.** All compilation happens in the builder stage; the runtime image is purely a copy step. If the builder fails, the runtime is never produced.
- **Fast rebuilds.** Docker layer caching means a code-only change re-runs only the runtime `COPY app /srv/app` layer; dependencies are cached in the builder layer until `pyproject.toml` changes.
- **Same Python.** Both stages use `python:3.11-slim` so the wheels built in the builder are guaranteed to load in the runtime — no ABI mismatch.

Other choices in the Dockerfile worth flagging:

- **`HEALTHCHECK`** hits `/health` every 30 s — Docker / k8s mark the container unhealthy if the loader never finished or crashed.
- **`PYTHONDONTWRITEBYTECODE` + `PYTHONUNBUFFERED`** — the first avoids `.pyc` clutter in a container that is destroyed on restart; the second makes logs flush immediately, which is what observability stacks expect.
- **`EXPOSE 8000`** is documentation, not enforcement. Map an explicit `-p host:8000` at run time.
- **No data volume by default.** The data files are baked into the image so a `docker run` is self-contained. Production deployments that need to swap data in without a rebuild can mount `/srv/data` as a volume and point the env vars at it.

### Tests

```bash
uv run --with fastapi --with "uvicorn[standard]" --with pydantic \
       --with pyahocorasick --with pytest --with httpx \
       pytest tests/ -v
```

Currently 17 tests covering: normalisation, full resolver pipeline (8 cases including the brief's example with and without country, multi-word and diacritic cities, postal-code disambiguation, ambiguous-no-signal abstention), and HTTP integration (health + 4 resolve scenarios + input validation).

### Updating data to support more countries

1. Append rows to `data/dataset/cities.jsonl` in the format `{"city": "...", "country": "XX"}` (ISO 3166-1 alpha-2).
2. Add the country's postal-code regex to `data/postal_patterns.json`.
3. Add native-language country names (and ASCII variants of accented forms) to `data/aliases/country_aliases.json`.
4. Add a human-readable name to `app/api/countries.py::ISO2_TO_NAME`.
5. Restart the container.

No code changes are required — every component reads the data files at startup.

---

## Production deployment notes

- **Stateless.** Every request is resolved from in-memory indexes built at startup; horizontal scaling is just adding pods behind a load balancer.
- **Memory.** ~80 MB resident on the provided 77 k-city dataset, dominated by the Aho-Corasick automaton.
- **Cold start.** ~1 s on a modern CPU (Python startup + `cities.jsonl` parse + AC build). Acceptable for k8s rolling updates; not for serverless.
- **Logging.** Per assumption A6, raw addresses are not logged at INFO. Only resolved country + confidence are emitted. Switch to DEBUG if a temporary debug session is approved.
- **Observability.** A `/metrics` endpoint (Prometheus) is the obvious next step; `/health` is already there for liveness/readiness probes.
- **Threshold.** `RESOLVER_THRESHOLD=0.55` is the precision-tuned default. Operators can lower it to commit more often (recall-oriented) or raise it for stricter precision.
- **Out of scope for this prototype:** auth (assumed behind an internal LB), rate-limiting, request signing, request-id propagation, per-country sharded deployment.
