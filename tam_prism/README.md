# TAM Prism: auditable, AI-assisted market sizing

TAM Prism turns a broad market question into a defensible, reproducible TAM. Every input carries a
source, date, scope and evidence class; every number is computed in plain Python; AI only helps with
interpretation, classification, research planning and explanation.

Built from *TAM Prism Architecture & UX Blueprint V1*: seven guided panels, Low/Base/High plus an
independent benchmark, one-way sensitivity, a validation release gate and a one-page export.

## Run

```
pip install -r requirements.txt
streamlit run app.py
```

Optional:
- `CENSUS_API_KEY` (free: https://api.census.gov/data/key_signup.html) enables live US establishment counts.
  Without it the app reports the gap and you can import the figure manually. The Census connector is
  written against the documented CBP variables but has not been exercised against the live API in this build.
- Ollama (local, free): `ollama pull llama3.2`. Used only for parsing, classification and explanations.
  The app works fully without it.

Deep links: `?step=1` … `?step=7` open a given panel.

## The journey (5-minute demo)

1. **Market Explorer**: type or paste a brief, click *Interpret*. Service and buyer industry are separate fields; geography, base year, currency and TAM/SAM/SOM are explicit.
2. **AI Research**: each required input is a task with its best source, status and quality. *Refresh research* pulls live World Bank CPI (and FX for non-USD). Inspect any value; import your own with URL/date.
3. **Segmentation**: mutually exclusive segments, overlap monitor, population reconciliation, contribution donut.
4. **Calculation**: the formula shown is generated from the same method spec Python executes. Reproduce one line of the math.
5. **Scenarios**: edit drivers (Low/Base/High), watch the totals move instantly; compare the independent benchmark; see sensitivity and a delta explanation.
6. **Validation**: blockers vs reviews, four-component evidence score, release gate. Acknowledge reviews, then publish.
7. **Executive Insights**: 30-second view; PDF/CSV exports unlock once a base TAM is calculated (draft until published).

## Data honesty

* The bundled demo pack (IT outsourcing for California healthcare SMEs) uses **synthetic numbers copied from the blueprint mockups**. They are flagged ILLUSTRATIVE everywhere, including exports. Replace them via AI Research → *Import / edit*, or *Start blank market*.
* Live data: World Bank Open Data (CPI inflation, exchange rate), with URL, data year and retrieval date. These are macro context only and are not service-spend benchmarks.
* A missing input stays missing; it is never treated as zero. A benchmark with no source is shown as *Benchmark unavailable*.

## Structure

```
app.py                  Streamlit shell (navy rail, 7 panels)
config/                 methods, industries, geographies, source routes (add sectors here)
domain/                 calculations, scenarios, sensitivity, segmentation, validation, evidence, model
intelligence/           market parser, classifier, method selector, research planner, optional LLM
research/               adapters (World Bank, Census), evidence registry (SQLite), cache
reporting/              structured payload, one-page PDF/HTML brief, CSV ledger and source register
ui/                     one module per panel + theme
tests/                  formulas, units, overlap, release gate, AI isolation
```

Run the tests with `python -m pytest -q`.

## Extending

* **New service/industry**: add an entry to `config/industries.json` (keywords, NAICS/NACE/ISIC, default method).
* **New method**: add a spec to `config/methodologies.json` (terms, units, scenario keys). The engine, formula text, table columns, scenarios and sensitivity all derive from it.
* **New geography/source**: add to `config/geographies.json` and `config/source_routes.json`; add an adapter under `research/adapters/`.

## Limits (stated, not hidden)

* Low/Base/High are assumption sets, not statistical confidence intervals.
* The evidence score is an explainable triage aid, not a probability that the TAM is correct.
* Top-down and volume methods are implemented generically but ship with no demo data.
* Not implemented (backlog in the blueprint): second-method reconciliation waterfall, geography comparison, collaborative review, Monte Carlo, TAM Tool MCP connector.
