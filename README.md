# AURELIA — Self-Checking Data Analyst

**Version 1.0.0 · built 29 December 2026 · from `files/aurelia.docx` and the nine UI reference images**

AURELIA is a complete local application that profiles data, turns plain-language questions into
reviewable analysis plans, runs approved computations in an isolated worker, and **independently
recomputes the answer before it shows a trust label**. It has five tabs — **Data, Ask, Verify,
Traffic, Evaluate** — and it does not call any external LLM API.

> **The "LLM" in this build.** The language layer is a real, built-in statistical language model
> (`Aurelia Local Reasoner v1`): TF-IDF word + character n-grams feeding a multinomial logistic
> regression, trained on **132 synthetic intent examples** and stored as a joblib file in
> `backend/data/models/`. It classifies a question into one of 12 intents and estimates confidence.
> It does **not** generate numbers, explanations, or free-form prose, and it is **not** a
> general-purpose chat model. All calculations, explanations, evidence, charts and trust labels
> come from deterministic engines. No OpenAI / Anthropic / Gemini / cloud endpoint is configured
> or called; an optional Ollama metadata path exists but is disabled by default and was never used.

## Running app (this environment)

The app is served by FastAPI on port **3000**, with the built React SPA at `/` and the API at
`/api/v1` (interactive docs at `/docs`). Preview URL:

`https://pv-a9942279efb5-a37l-cf02fc1b-51c0-44e5-8200-d78024d94680.freebuff.site/`

```bash
# one-time setup (Python 3.12 / Node 20+)
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cd ../frontend
npm install
NODE_OPTIONS=--max-old-space-size=2560 npm run build   # NODE_OPTIONS avoids an OOM during Vite build

# start the app (backend serves frontend/dist on port 3000)
cd ../backend
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 3000
```

Open `http://localhost:3000`. First start is idempotent and self-seeds: schema, local intent model
(trains once if missing), 4 knowledge documents (31 chunks), 9 golden benchmark datasets, the
primary sample `Sales orders (synthetic)`, and 10,670 simulated traffic observations.

**Modes and gotchas**

- *Serving built SPA (used here):* backend on port **3000**, open `http://localhost:3000`.
- *Vite dev mode:* `npm run dev` on port **5173** proxies `/api` to `http://127.0.0.1:8000`, so
  start uvicorn on **8000** for dev mode. In this workspace uvicorn runs on 3000, so the built SPA
  is what the preview uses.
- No environment file is required. Optional variables: `AURELIA_DATA_DIR`, `AURELIA_DATABASE_URL`,
  `AURELIA_MAX_UPLOAD_MB` (25), `AURELIA_MAX_ROWS` (250000), `AURELIA_MAX_COLUMNS` (200),
  `AURELIA_SANDBOX_TIMEOUT` (30), `AURELIA_SANDBOX_MEMORY_MB` (1024), `AURELIA_SANDBOX_MODE`
  (`auto` | `subprocess` | `docker`), `AURELIA_CLEANING_PREVIEW_TTL_MINUTES` (30),
  `AURELIA_LOCAL_LLM_ENABLED` (default `false`; optional localhost Ollama metadata only),
  `AURELIA_LOG_LEVEL`.

## Screenshots (captured from this build)

| | |
|---|---|
| ![Data workspace](screenshots/data-overview.png) **Data** — active version, preview, quality | ![Ask verified result](screenshots/ask-verified-result.png) **Ask** — Verified result with 8/8 checks |
| ![Ask plan approval](screenshots/ask-plan-approval.png) **Ask** — plan awaiting approval, sticky approve footer | ![Ask regression warning](screenshots/ask-regression-warning.png) **Ask** — Warning because assumptions failed |
| ![Verify](screenshots/verify.png) **Verify** — worker vs independent DuckDB comparison | ![Cleaning preview](screenshots/cleaning-preview.png) **Data** — before/after cleaning preview |
| ![Version history](screenshots/version-history.png) **Data** — immutable versions after cleaning | ![Traffic map](screenshots/traffic-map.png) **Traffic** — simulated Chennai sensor network |
| ![Traffic forecast](screenshots/traffic-forecast.png) **Traffic** — holdout-measured forecast | ![Evaluate cases](screenshots/evaluate-cases.png) **Evaluate** — case-by-case results |
| ![Evaluate run modal](screenshots/evaluate-run-modal.png) **Evaluate** — new run dialog | ![Mobile Ask](screenshots/mobile-ask.png) **Mobile (390 px)** — Ask hero |

## What AURELIA does

1. **Data** — explore the active dataset version, preview rows (search, sort, paginate), inspect
   column profiles and a deterministic quality report, and clean data through a preview → approve
   flow that creates a **new immutable version** (originals are never overwritten).
2. **Ask** — ask a plain-language question. AURELIA produces a plan (intent, steps, assumptions,
   limitations, method), asks for one detail if the question is ambiguous, and waits for explicit
   approval. Only then does it execute in the sandbox; the verification engine then assigns the
   trust label.
3. **Verify** — inspect the two-method calculation table (worker result vs independent
   recomputation), every check (schema, input, execution, numerical, invariants, claims,
   assumptions, sensitivity), and the evidence drawer. Trust explanation is deterministic.
4. **Traffic** — a clearly labelled **simulated** dataset of 8 Chennai sensors, 14 days of
   15-minute observations, a Leaflet map, sensor history, and a short-horizon forecast that
   reports a chronological holdout and compares against a naive baseline. Not live traffic.
5. **Evaluate** — run and inspect the reproducible benchmark (12 cases × 3 systems), per-category
   results, ablation view, case-by-case grading, and the trust-calibration metrics. The built-in
   "Plain local LM" baseline refuses to guess numbers; it answers only what it can without tools.

### Trust labels (set only by backend logic)

| Label | Meaning |
|---|---|
| **Verified** | Every required check passed; the worker answer agrees with the independent recomputation and no assumption/sensitivity/input warning applies. |
| **Warning** | No critical check failed, but at least one assumption, sensitivity, small-sample, input-quality or forecast caveat applies. The reason is shown and the number must be read with that qualifier. |
| **Cannot answer** | A critical check failed, or the question is outside the dataset and supported analyses. No number is offered. |
| *(no label)* | Plans that are cancelled, rejected, awaiting approval/clarification, or ambiguous cases where asking for clarification is the correct behaviour. |

The benchmark's key metric is the **false Verified rate (FVR)**: incorrect answers labelled
Verified divided by all answers labelled Verified (undefined, never silently zero, when nothing is
Verified). The second calibration metric is the **false rejection rate (FRR)**: correct verifiable
answers *not* labelled Verified divided by all correct verifiable answers.

## Architecture

```
 React SPA (frontend/, built to frontend/dist and served by FastAPI)
   Data · Ask · Verify · Traffic · Evaluate
   TanStack Query cache · Zustand UI state · Plotly · Leaflet · TanStack Table · local Monaco
                              │  Axios  /api/v1
                              ▼
 FastAPI (backend/app/main.py) ── request-id + uniform JSON errors + SPA fallback
   routers/  data.py · ask.py · traffic.py · evaluate.py · sessions.py · system.py
                              │
   orchestrator.py  state machine: planning → awaiting_clarification / awaiting_approval /
                    approved → executing → completed / completed_with_warning / failed / cancelled
                              │
   engines/
     data.py            parse CSV/XLSX/XLS, profile, quality, cleaning preview/apply (versioned)
     local_llm.py       built-in TF-IDF + logistic-regression intent model (132 examples)
     planning.py        ground intent in real columns; validate; build plan/steps/assumptions
     sandbox.py + worker_runtime.py   isolated worker subprocess; plan is data, not unrestricted code
     statistical.py     descriptive, group/top-n, correlation, Welch/others, chi-square/Fisher,
                        OLS (statsmodels), outliers, K-Means, local trend/seasonal forecast
     verification.py    independent recomputation (DuckDB SQL / NumPy / SciPy / refits), checks,
                        deterministic trust policy (policy 1.0.0)
     explanation.py     evidence-grounded summary and caution text (no invented facts)
     prediction.py      forecast helpers; traffic.py  simulated sensors/history/forecast + leakage checks
     knowledge.py       local markdown docs → 31 chunks; hybrid TF-IDF + keyword retrieval
     evaluation.py      12 golden cases × 3 systems; grading; Wilson intervals; summary
   SQLAlchemy + SQLite (backend/data/aurelia.db) · immutable version CSVs in data/versions/
```

### The plan → execute → verify flow

1. **Planning.** `local_llm.py` predicts intent + confidence from the question. `planning.py` then
   checks safety/scope, maps words to actual columns (using metric/column lexicons), validates the
   plan against the real schema and algorithm registry, and produces a structured plan with steps,
   assumptions, limitations and verification methods. If a needed column/group is missing, it asks
   one specific clarification instead of guessing. Multiple clarifications accumulate so earlier
   answers are never lost.
2. **Approval.** Nothing is computed before approval. Approving a superseded plan version returns
   `409 stale_plan`; editing creates a new plan version.
3. **Execution.** `sandbox.py` launches a fresh Python worker with isolated mode (`python -I`), a
   temporary directory, read-only CSV and plan copies, memory/CPU limits, and sockets blocked.
   The plan is passed as data; the worker emits a structured result plus reproducible Python.
4. **Verification.** `verification.py` recomputes independently (e.g. DuckDB SQL, NumPy least
   squares, SciPy tests, independent model refits), compares values within tolerances, checks
   schema/input/execution validity, mathematical invariants, claims and statistical assumptions,
   and runs sensitivity checks where relevant. The deterministic policy then sets the label.
   Checks, comparison rows and evidence records are persisted and shown on Verify.
5. **Explanation.** The summary is composed from verified result values and caveats only; the
   language model never writes numbers and never assigns trust.

### Sandbox honesty

The specification's preferred sandbox is a container. **Docker is not available in this
environment**, so `auto` mode runs an **isolated subprocess worker** and the UI/README say so. The
worker uses `python -I`, a throwaway temp directory, resource limits (30 s, 1024 MB by default),
read-only data/plan inputs, no secrets, and blocked sockets; it is *not* a container or a
kernel-level security boundary. `/api/v1/system/status` reports `containerized: false`,
`docker_available: false`, and the exact mode. The code includes the docker mode switch, but it
was not tested here.

## Features in detail

### Data tab
- Dataset picker (newest first), badges for synthetic sample / version / quality, Samples, Upload,
  Delete (with confirmation).
- Stat cards: rows, columns (numeric/categorical counts), quality score with band, missing cells,
  duplicate rows.
- **Overview:** searchable/sortable/paginated preview, correlation map, data-quality panel with
  dimension bars and a **Preview cleaning** action.
- **Columns:** per-column profiles and a column detail drawer (type, missing, unique, stats).
- **Quality:** findings with severity, affected rows, deterministic rules and suggested operations.
- **Cleaning modal:** choose operations → **Preview changes** (exact before/after metrics and
  planned per-operation row changes) → **Apply as vN**. Previews are single-use and expire (30
  min). Applying writes a new version directory; v1 stays intact.
- **Versions:** history with labels, row/column counts, size, source and operation notes.
- **Samples / Upload:** load synthetic samples; upload CSV/XLSX/XLS up to 25 MB with local
  profiling. The new dataset is selected immediately (cache updated optimistically).

### Ask tab
- Three-region workspace: conversation history + composer, plan panel with step-by-step rationale
  and tags, and result panel.
- Flow states: hero/suggestions → planning → **Needs clarification** (specific question about a
  missing column/group; answers accumulate) → **Needs your approval** (sticky *Approve & run
  analysis* / *Edit plan* / *Reject*) → executing with SSE progress → result.
- Results have tabs: **Results** (headline, verified metrics, interactive Plotly chart, tables),
  **Verification** (checks and reasons), **Explanation** (method notes and assumptions), **Code**
  (locally bundled Monaco viewer with Python worker + independent SQL tabs).
- Edit plan (aggregation, target, grouping, method, alpha, features, k, horizon, frequency, limit
  and sort depending on intent) creates a new version and re-validates. Rejecting or cancelling
  produces no number. Copy summary / New analysis / feedback buttons are present.

### Verify tab
- Analysis selector with verdict badges; verdict banner with summary and the four counts
  (passed / warnings / failed / not applicable).
- "Two methods, one answer": Method A (worker) vs Method B (independent) cards and an aligned
  comparison table with absolute/relative difference and agreement ticks. For the sales-by-region
  example, 11 values agree.
- Full checks list with inline evidence; evidence drawer with raw evidence payloads; trust-policy
  explanation panel on the right.

### Traffic tab
- Banner explicitly says "Simulated sample dataset … not live traffic"; summary cards show active
  sensors (8/8), average speed, average volume, congested sensors at latest reading (speed
  < 35 km/h; currently 0).
- Leaflet map with Esri Dark Gray basemap tiles (fetched online), zoom controls, colour-coded sensor
  markers, and a sensor list sorted by latest speed.
- Sensor detail: history window (6 h / 24 h / 3 d / 7 d), speed/volume plot, sensor health and
  data-quality checks.
- Short-horizon forecast (15/30/60 min): predicted speed, 95% interval, naive baseline, holdout
  MAE/RMSE/MAPE and improvement, model/baseline/training/holdout metadata, leakage checks, data
  quality notes, and an actual-vs-predicted chart. The latest verified example for Anna Salai
  (30 min): 40.8 km/h, holdout MAE 3.84 vs baseline 6.22 km/h (+38.2%).
- All traffic values are generated locally and labelled synthetic; the basemap is the only online
  resource on this page. Without internet the map tiles do not load, but the rest of the page works.

### Evaluate tab
- Run selector, headline cards, three system cards with accuracy, FVR, FRR and label counts,
  ablation note, per-category table, and the full 36-row case table with system tabs, category and
  outcome filters.
- Case detail modal shows expected vs actual answer, grading details and run details.
- **Run new benchmark** modal lets you choose systems (3 of 3) and categories (11 of 11) with a
  time estimate; subsets run only the selected systems and are labelled honestly.

## Data, samples and seeded state

- **Primary sample:** `Sales orders (synthetic)` — 180 rows, 9 columns (`order_id`, `order_date`,
  `region`, `product`, `units`, `unit_price`, `sales`, `marketing_spend`, `satisfaction`), generated
  deterministically and explicit about being synthetic.
- **Other samples:** `Student marks (synthetic)`, `Monthly revenue series (synthetic)`,
  `Customer cleanup practice (synthetic)` (84 rows with missing values, duplicates and outliers,
  ideal for the cleaning demo).
- **Golden datasets (9)** used only by the benchmark: `Golden monthly revenue`, `Golden clusters`,
  `Golden regression`, `Golden correlation`, `Golden outliers`, `Golden missing values`,
  `Golden categories and two-group values`, `Golden student marks`, `Golden sales by region`.
  They are deliberately tiny, which is why many benchmark answers are correctly labelled
  **Warning** (small-sample caveat) rather than Verified.
- **Traffic seed:** 8 simulated Chennai sensors (`SEN-001`…`SEN-008`), 14 days × 96 slots × 8 ≈
  10,670 rows; generated once and stored in SQLite.
- **Default selection:** on a fresh browser the app selects the first non-`Golden` ready dataset,
  i.e. `Sales orders (synthetic)`. The UI remembers the active dataset/analysis in local storage.
- **Versioning:** every dataset has an original immutable CSV under `backend/data/versions/` and
  `current_version`; cleaning creates `v2…vN` with its own CSV, profile and lineage.
- **Developer database (current workspace):** 12 datasets (9 golden + `Sales orders (synthetic)` +
  `Student marks (synthetic)` + `Customer cleanup practice (synthetic)` cleaned to v2, 80 rows,
  quality 100), 4 sessions, 8 analyses, 2 benchmark runs (`bench_2881e1684dc14439` older with the
  pre-dedupe category list, `bench_1d30ac7fcef54fc7` final).
  Deleting `backend/data/aurelia.db*`, `data/uploads/*` and `data/versions/*` resets to a clean seed
  on next start. Keep `data/models/` to avoid retraining, or delete it to retrain on boot.

## API reference (all under `/api/v1`)

Success responses are `{"success": true, "data": ...}`; errors are
`{"success": false, "error": {"code", "message", "details"}, "request_id": ...}` with proper HTTP
status. Every response carries `X-Request-ID` and `X-Response-Time-ms`.

| Area | Method and path | Purpose |
|---|---|---|
| System | `GET /health`, `GET /system/status` | Health; honest component status (model, sandbox, frontend, knowledge, counts) |
| System | `GET /system/algorithms`, `GET /knowledge/documents`, `GET /knowledge/search?q=` | Algorithm registry and knowledge retrieval |
| System | `POST /feedback` | Store helpful/not-helpful feedback for an analysis |
| Data | `GET /datasets`, `GET /datasets/{id}` | List/search datasets; dataset detail |
| Data | `POST /datasets/upload` | Multipart upload (CSV/XLSX/XLS) + local profiling |
| Data | `DELETE /datasets/{id}` | Delete dataset, versions and profiles |
| Data | `GET /datasets/{id}/profile`, `/quality`, `/preview`, `/columns/{column}`, `/suggestions`, `/versions` | Profile, quality, paginated/sorted/searchable preview, column detail, suggested questions, version list |
| Data | `POST /datasets/{id}/clean/preview`, `POST /datasets/{id}/clean/apply` | Compute before/after preview; apply approved preview as a new version |
| Samples | `GET /sample-datasets`, `POST /sample-datasets/{key}/load` | List/load built-in synthetic samples |
| Ask | `POST /analyses`, `GET /analyses`, `GET /analyses/{id}` | Create analysis (plans or asks for clarification); list; fetch state |
| Ask | `GET /analyses/{id}/plan`, `PUT /analyses/{id}/plan` | Fetch current plan; edit via whitelisted overrides (new version) |
| Ask | `POST /analyses/{id}/clarify` | Submit clarification answer; evidence accumulates across rounds |
| Ask | `POST /analyses/{id}/approve`, `POST /analyses/{id}/execute`, `POST /analyses/{id}/cancel` | Approve/reject, execute approved plan in worker, cancel |
| Ask | `GET /analyses/{id}/result`, `/verification`, `/evidence`, `/events` | Result payload, verification report, evidence records, SSE progress stream |
| Sessions | `GET /sessions`, `POST /sessions`, `GET /sessions/{id}`, `GET /sessions/{id}/messages` | Conversation history with linked analyses |
| Traffic | `GET /traffic/summary`, `/traffic/sensors`, `/traffic/sensors/{id}`, `/traffic/sensors/{id}/history?hours=&interval=` | Simulated traffic summary, sensors, history |
| Traffic | `POST /traffic/forecasts`, `GET /traffic/forecasts/{id}` | Generate/retrieve a holdout-evaluated forecast |
| Evaluate | `POST /benchmarks/run`, `GET /benchmarks`, `GET /benchmarks/{id}`, `GET /benchmarks/{id}/cases/{case_id}` | Run benchmark (optional systems/categories subset), list/detail, case detail |

## Technology stack

**Backend (exact versions in `backend/requirements.txt`):** Python 3.12, FastAPI 0.170.1,
Uvicorn 0.58.0, SQLAlchemy 2.1.10, Pydantic 2.14.4, SQLite, Pandas 3.1.2, NumPy 2.6.0,
SciPy 1.18.1, DuckDB 2.0.1, scikit-learn 1.10.0, statsmodels 0.15.0, openpyxl 3.1.5, xlrd 2.0.2,
python-multipart 0.0.37, httpx 0.29.0, joblib 1.6.0, pytest 9.2.0.

**Frontend (`frontend/package.json`):** React 19, TypeScript 5.7, Vite 6, Tailwind CSS 4
(`@tailwindcss/vite`), Plotly (`plotly.js-dist-min` + `react-plotly.js`), Leaflet 1.9 +
react-leaflet 5, Zustand 5, TanStack Query 5, TanStack Table 8, Monaco (`@monaco-editor/react`
with a locally bundled slim `monaco-editor` core, Python and SQL grammars, local editor worker),
Axios, Zod, React Router 7, Radix Dialog/Slot/Tooltip, lucide-react, clsx/tailwind-merge/cva.

No UI component library or chart CDN is used; the app loads no JavaScript from third parties
(the Traffic basemap tiles from Esri are the only external requests).

## Repository map

```
README.md                     this file (setup, build log, tests, debugging, limitations)
files/                        original inputs: aurelia.docx + 9 reference PNGs (not modified)
screenshots/                  captures from the running build (used above)
backend/
  requirements.txt
  app/
    main.py                   FastAPI app, bootstrap, error handlers, SPA fallback
    config.py database.py models.py schemas.py utils.py
    services.py               dataset creation, profiling, golden/primary sample seeding
    samples.py                synthetic sample + golden data + benchmark case definitions
    orchestrator.py           analysis state machine, plans, execution, SSE, sessions
    routers/                  system.py data.py ask.py traffic.py evaluate.py sessions.py
    engines/                  data.py local_llm.py planning.py sandbox.py worker_runtime.py
                              statistical.py verification.py explanation.py prediction.py
                              traffic.py knowledge.py evaluation.py codegen.py
  tests/                      conftest.py + test_aurelia.py (15 end-to-end tests)
  data/                       runtime SQLite DB, models/, uploads/, versions/, benchmark_data/
frontend/
  index.html vite.config.ts package.json tsconfig*.json
  src/
    main.tsx App.tsx index.css
    lib/                      api.ts types.ts format.ts shims.d.ts
    state/store.ts            Zustand persisted UI state
    components/               ui.tsx Layout.tsx TrustBadge.tsx ChartViewer.tsx CodeViewer.tsx
                              SimpleTable.tsx ChecksList.tsx
    pages/                    DataPage.tsx AskPage.tsx VerifyPage.tsx TrafficPage.tsx EvaluatePage.tsx
  dist/                       production build served by FastAPI (not committed; rebuild after UI edits)
```

## Build log — every step, including minor ones

Chronological record of how this repository was built and debugged on 29 December 2026. Commands
are shown where useful; sections ending in "fixed" describe an actual failure found and resolved.

### Phase 0 — inputs and decisions

1. Read `files/aurelia.docx` (≈11k lines of specification text) and all nine UI reference images.
   Extracted the text with `pandoc` to a temporary `spec-extract.txt` for searching (deleted at the
   end; the original `.docx` is untouched).
2. Decided the stack from the document: React + TypeScript + Vite + Tailwind + Plotly + Leaflet +
   Zustand + TanStack Query/Table + Monaco + Axios + Zod + React Router on the front end; FastAPI +
   SQLAlchemy + SQLite + Pandas/NumPy/SciPy/DuckDB/statsmodels/scikit-learn on the back end.
3. Resolved the "LLM" requirement without an external API: build a genuine local intent model
   instead of faking an LLM. It is trained once at bootstrap/first use on 132 synthetic intent
   examples, saved to `backend/data/models/local_intent_lm.joblib` with
   `local_intent_lm.meta.json` (corpus hash, intents, training accuracy). The planner grounds and
   validates its guess deterministically; numbers and trust labels never come from the model.
4. Confirmed Docker is unavailable in this environment, so the sandbox runs an isolated subprocess
   by default. This is stated in the UI, the API status and this README. No external LLM
   credentials, endpoints or calls exist anywhere in the code.
5. Chose honesty rules: synthetic data always labelled; golden benchmark data deliberately kept
   small; missing evidence is never filled in; trust labels are assigned only by the verification
   engine; benchmark "Plain local LM" baseline refuses to guess numeric answers.

### Phase 1 — backend engines

6. Created `config.py` (paths, limits, env overrides), `database.py` (SQLite + SQLAlchemy session),
   `models.py` (datasets, versions, profiles, cleaning previews, sessions, messages, analyses,
   plans, executions, artifacts, verification reports, evidence, feedback, traffic observations and
   forecasts, benchmark runs/results, knowledge chunks) and `utils.py` (ids, UTC ISO times, uniform
   `ok()` envelope).
7. Wrote `engines/data.py`: CSV/XLSX/XLS parsing with size/row/column limits, column profiling,
   deterministic quality score (completeness, uniqueness, validity, consistency, type conformity),
   issue detection with suggested operations, cleaning preview/apply, duplicate removal, missing
   imputation (median/mode/drop), IQR clipping, column drop, before/after summaries and row diffs.
8. Wrote `samples.py`: deterministic synthetic sales, students, monthly revenue and customer
   cleanup samples; nine golden datasets; the 12 benchmark case definitions (B01–B12).
9. Wrote `services.py`: dataset creation from bytes/DataFrame, original version creation, profile
   persistence, sample loading, golden seeding and `seed_primary_sample()` for the sales sample.
10. Wrote `engines/local_llm.py`: TF-IDF (word 1–2 + char_wb 3–5) → multinomial logistic
    regression; 12 intent classes; deterministic training, joblib persistence, metadata.
11. Wrote `engines/planning.py`: safety/scope checks, deterministic intent overrides, column
    matching with metric lexicons, clarification questions, plan construction for descriptive,
    group aggregate/top-n, missing values, outliers, correlation, hypothesis tests, regression,
    clustering, forecast and unsupported/ambiguous intents; plan validation; whitelisted edit
    rebuild (`rebuild_plan`); plan steps, assumptions, limitations, verification methods.
12. Wrote `engines/statistical.py`: descriptive statistics, group aggregates, correlation
    (Pearson/Spearman/Kendall), Welch and other hypothesis tests with effect sizes and CIs,
    chi-square/Fisher, OLS via statsmodels with assumption diagnostics (residual normality,
    homoscedasticity, VIF, Durbin–Watson, influence), outlier detection, K-Means, frequency
    tables, time-series local trend/seasonal forecast.
13. Wrote `engines/codegen.py` + `engines/sandbox.py` + `engines/worker_runtime.py`: the worker is
    launched as `python -I` in a fresh temp dir with read-only CSV/plan copies, CPU/memory limits
    and socket blocking; it executes the plan through whitelisted statistical routines only and
    returns structured metrics, tables, chart specs, primary values, Python source and an
    independent SQL script. Plan-as-data means the model never supplies arbitrary code.
14. Wrote `engines/verification.py`: independent recomputation via DuckDB SQL / NumPy least
    squares / SciPy / refits; check families `schema_validation`, `input_validation`,
    `execution_validation`, `numerical_verification`, `mathematical_invariants`,
    `claim_validation`, `statistical_assumptions`, `sensitivity_analysis`; dual-method comparison
    rows with absolute/relative difference; deterministic trust policy 1.0.0; evidence records.
15. Wrote `engines/explanation.py` to compose headlines, summaries and caveats only from verified
    result values, plan assumptions and failed/warning checks.
16. Wrote `engines/knowledge.py`: four local markdown knowledge documents chunked into 31 pieces,
    with hybrid TF-IDF cosine + keyword + heading/phrase retrieval; plan-level knowledge refs.
17. Wrote `engines/traffic.py`: deterministic simulated sensors and 15-minute observations for
    Chennai (8 sensors × 14 days × 96 slots), summary with latest-speed congestion semantics,
    sensor history, self-contained forecast model (weighted seasonal profile) with chronological
    holdout, naive seasonal baseline, 95% prediction interval, leakage checks, suspect readings.
18. Wrote `engines/evaluation.py`: benchmark executor for 12 cases × 3 systems (`plain_llm`,
    `llm_with_code`, `aurelia`), deterministic grading checks, Wilson 95% intervals, per-system
    and per-category summaries, ablation entries, FVR/FRR definitions, honest `None` for undefined
    metrics, subset handling.
19. Wrote `orchestrator.py`: analysis creation, clarification, plan storage/versioning, edit,
    approve/reject with stale-plan protection, execution handoff and background task, SSE event
    emission, verification/evidence persistence, result serialization, sessions/messages.
20. Wrote routers (`system.py`, `data.py`, `ask.py`, `traffic.py`, `evaluate.py`, `sessions.py`)
    and `main.py`: bootstrap, uniform error handlers with request IDs, CORS, SPA serving and
    fallback, startup timing logs.
21. Ran backend import/compile checks (`python -m compileall`) and live API probes with curl for
    every flow.

### Phase 2 — backend bugs found and fixed

22. **Forecast unpack error:** `slope, intercept, residual_s = full_params` mis-destructured the
    statsmodels result; changed to unpack the full parameters correctly, after which forecast
    results and holdout metrics were produced.
23. **Sum invariant vs target range:** the range invariant rejected valid sum aggregates; removed
    the target-range check for sum invariants so they compare the independent totals instead.
24. **Hypothesis group-subset rows flagged as missing:** input validation complained because only
    the two requested groups were used; input checks now treat intentional group filtering as
    valid rather than missing data.
25. **Planner stopwords removed "value"/"values":** this broke column matching for case B07 and
    other "Value" datasets; removed them from the stopword list so golden and user columns named
    "Value" resolve correctly (B07 now passes).
26. **Benchmark ablation with subset systems:** the summary assumed all three systems existed and
    crashed on partial runs; summaries now calculate only executed systems, and a pytest covers a
    two-system subset.
27. **Duplicate benchmark categories:** category lists could contain duplicates; fixed with a
    dedupe pass (`list(dict.fromkeys(...))`). The old stored run still had 12 duplicate entries, so
    the benchmark was re-run after the fix; the UI also dedupes on display.
28. **Default dataset was a "Golden" benchmark file:** added `seed_primary_sample()` and friendly
    sample names so a fresh app opens on `Sales orders (synthetic)` (180 rows), while golden
    datasets remain for Evaluate. `build_sample` now returns `(name, desc, df, filename)`.
29. **Minor naming/UX fixes:** "Congested sensors · latest" clarified to mean sensors below
    35 km/h at the latest reading; data-quality caption made singular-safe; backend cleaning
    version notes now say "1 row" instead of "1 rows".

### Phase 3 — frontend build

30. Scaffolded `frontend/` with Vite + React + TypeScript + Tailwind 4, then defined theme tokens
    (`bg #0B0A12`, sidebar `#11101B`, surface `#171522`, elevated `#201D2C`, border `#302B3D`,
    primary `#9875F5`, verified `#35C981`, warning `#EAB34C`, cannot-answer `#EF6675`, info
    `#65A8F5`; Inter; 12 px cards; 248 px desktop sidebar collapsing to 68 px on tablet; mobile
    bottom nav).
31. Wrote `lib/types.ts`, `lib/format.ts`, `lib/api.ts` (Axios with uniform envelope unwrapping and
    human-readable error messages), `state/store.ts` (Zustand persisted active dataset/analysis,
    session, UI preferences), `main.tsx`, `App.tsx`, `index.css`.
32. Wrote shared UI in `components/ui.tsx`: buttons, cards, badges, modals/drawers (Radix),
    progress bars, tabs (`TabBar`), inputs, tooltips, toasts; `components/Layout.tsx`: sidebar,
    collapsed mode, header with "No external LLM API" and "Local model online" pills, mobile
    navigation, notifications, settings, toaster.
33. Wrote `TrustBadge.tsx`, `ChecksList.tsx` (check rows with expandable evidence), `SimpleTable.tsx`
    (TanStack Table wrapper with horizontal scroll), `ChartViewer.tsx` (Plotly dark theme with
    bar, histogram, scatter, line, heatmap support and guards for empty data), and
    `CodeViewer.tsx` (Monaco).
34. **Monaco bundle problem and fix:** the default `@monaco-editor/react` / full Monaco build
    pulled remote CDN loaders and a very large worker graph. Switched to importing the slim local
    core `monaco-editor/editor/editor.api.js`, registered Python and SQL tokenizers manually, used
    a local editor worker, and lazy-loaded the `CodeViewer` chunk so analysis pages stay responsive
    and no code viewer asset is fetched from the network.
35. Wrote `DataPage.tsx`: dataset selector, stat cards, Overview/Columns/Quality/Versions tabs,
    searchable/sortable/paginated preview, correlation map, quality panel and drawer, column
    drawer, cleaning modal (choose → preview → apply), samples gallery, upload modal with drag-drop,
    progress, validation and cancel, delete confirmation, versions timeline.
36. Wrote `AskPage.tsx`: hero and example suggestions, conversation thread, composer, plan panel,
    clarification panel, approval/rejection footer, live SSE execution tracker, result tabs
    (Results / Verification / Explanation / Code), Plotly charts, tables, metric grid, edit-plan
    modal, rejected/cancelled/failed states, copy summary, feedback buttons.
37. Wrote `VerifyPage.tsx`: analysis selector, verdict banner and four counters, worker vs
    independent dual-method cards and aligned comparison table, checks list, evidence drawer,
    trust-policy explanation. Wrote `TrafficPage.tsx`: simulated-data notice, stat cards, Leaflet
    map with markers/legend, sensor list, sensor history plot and quality checks, forecast panel
    with holdout metrics and actual-vs-predicted chart. Wrote `EvaluatePage.tsx`: run selector,
    headline/system cards, per-category table, ablation note, case table with filters, case detail
    modal, new-run modal with systems/categories selection and time estimate.
38. First `npm run typecheck` pass and `npm run build`; initial build was OOM-killed (exit 137)
    after Monaco was added, so production builds use
    `NODE_OPTIONS=--max-old-space-size=2560 npm run build` (≈39–42 s). Slim Monaco chunk is
    ≈2.86 MB, main chunk ≈5.68 MB; `chunkSizeWarningLimit` raised to 6000.
39. First browser pass showed the Data page defaulting to the golden dataset; fixed by primary
    sample seeding (step 28) and by making the app prefer the first non-`Golden` dataset.
40. **Ask layout polish:** three-column desktop workspace with widths tuned to
    `minmax(250px,280px)` / `minmax(280px,320px)` so results get ≈487 px at 1440 px; metric grid
    changed to 2 columns (4 only on very wide screens) with truncation guards; plan column split
    into scrollable content plus a fixed approval footer; clarification/failed panels scroll;
    dataset quality caption singular-safe. A later pass reduced sticky card height to
    `calc(100vh-156px)` and made the tab strip wrap so the "Nothing has been computed yet…" note
    and approval buttons are fully visible at 1000 px viewport height.
41. **Traffic map tiles:** the first CARTO `dark_all` basemap displayed an "API KEY REQUIRED"
    watermark. Replaced it with Esri `World_Dark_Gray_Base` tiles and Esri attribution, moved the
    legend pill to the top-right, and confirmed tiles plus markers render. Forecast panel and its
    actual/predicted chart were checked by scrolling; forecast values, holdout metrics and leakage
    checks display as returned by the API.
42. **Evaluate polish:** category options and the per-category table dedupe categories; the run
    time estimate formula is `cases × (3.3 s AURELIA + 2.9 s LM+code + 0.01 s plain LM)`; case table
    text columns were narrowed to 185 px so the 36-row table fits at 1440 px without horizontal
    scrolling, while the category matrix remains intentionally scrollable.
43. **New dataset selection race:** loading a sample created the dataset but the app immediately
    reverted to the old active dataset, because the layout effect ran against a stale TanStack
    Query list. Fixed by optimistically inserting the returned dataset into the `['datasets','all']`
    cache in the Samples and Upload modals before invalidating, plus skipping the default-pick
    effect while the dataset query is fetching. Verified by loading a sample (the app switched to
    it) and by uploading a CSV through the UI (new dataset selected, 3 rows, then deleted).
44. **Mobile overflow on Verify:** at 390 px the main grid track expanded to content width
    (`scrollWidth 455`). Added `grid-cols-1` to the Verify grids; then the Ask tab strip overflowed
    (`432 px`), fixed by `inline-flex max-w-full flex-wrap` on `TabBar`. Final check at 390 px shows
    no horizontal overflow on Data, Ask, Verify, Traffic or Evaluate (`scrollWidth ≤ 390`).
45. **Cleaning grammar:** planned operations showed "1 rows"; fixed the frontend label and the
    backend version note to use singular/plural correctly.
46. **Multi-step clarification bug (found in the browser):** answering the second clarification
    dropped the first answer, so the planner re-asked the first question forever. `clarify_analysis`
    now appends each answer to the existing clarified question text instead of rebuilding from the
    original question; a new pytest (`test_multi_step_clarification_accumulates_answers`) covers
    the two-step flow. Re-tested in the UI: "Show average sales by product" → clarification 1
    (numeric) → clarification 2 (categorical) → plan v3 (mean annual_spend by segment) → Reject.
47. **Code tab:** confirmed the locally bundled Monaco viewer loads (no network request), shows the
    generated Python worker program, and switches to the independent SQL tab; both artifacts come
    from the execution.
48. **Plan footer verification:** measured the sticky plan card at 1440 × 1000 — card bottom 976
    px, note bottom 961 px, approve button visible without scrolling. Confirmed Reject shows
    "Cancelled — no verified result was produced" with no numbers.

### Phase 4 — tests, final benchmark, cleanup

49. Added `backend/tests/conftest.py` (redirects `AURELIA_DATA_DIR` to a temp directory before
    importing the app, disables optional local Ollama, shared TestClient) and
    `backend/tests/test_aurelia.py` (15 end-to-end tests through the real API). Test fixes during
    authoring: switched table lookups to column-name matching instead of assumed table ids, used
    serializer field names (`version_number`, `quality.overall`, `expected`/`actual`), asserted the
    actual explanation wording ("qualification … concern(s)") for warnings, corrected traffic
    endpoint to `/traffic/forecasts`, and asserted FVR is `None` iff no labels are Verified.
50. Ran the full benchmark twice after the category dedupe fix: first attempt returned an empty
    response because the request was sent before the restarted server was listening; the retry
    (`bench_1d30ac7fcef54fc7`) completed with 36 results, 11 unique categories, in 73.6 s.
51. Final checks after the last edits: frontend `npm run typecheck` and
    `NODE_OPTIONS=--max-old-space-size=2560 npm run build` pass; backend `compileall` passes;
    `.venv/bin/python -m pytest tests -q` → **15 passed in 32.44 s** (warnings only: a scikit-learn
    `C` deprecation notice and a Starlette TestClient/httpx deprecation notice).
52. Restarted uvicorn on port 3000 after the final backend edit, re-ran browser checks on the final
    build, captured the screenshots in `screenshots/`, and removed temporary debug artifacts
    (`shots/`, `spec-extract.txt`, `upload_check.csv`).

## Tests

```bash
cd backend
.venv/bin/python -m pytest tests -q
```

Result on the final run: **15 passed in 32.44 s** (3 non-failing deprecation warnings). Tests run
against a temporary data directory, so they never modify `backend/data/aurelia.db`.

| Test | What it proves |
|---|---|
| `test_system_status_is_local_and_honest_about_sandbox` | No external LLM API; local model metadata (132 examples, accuracy 1.0); sandbox is subprocess, not container; sockets blocked; no secrets passed |
| `test_knowledge_base_is_seeded` | At least four knowledge documents are loaded |
| `test_group_aggregate_verified_and_independently_recomputed` | "Show total sales by region." → Verified 8/8, headline 42,975.840; pandas recomputation from preview matches every group; evidence, artifacts, SSE stream and session messages exist |
| `test_hypothesis_welch_test_is_verified` | Welch test → Verified, p = 0.02841, no failing/warning checks |
| `test_regression_assumption_failure_downgrades_to_warning` | OLS on sales → Warning only because residual normality / homoscedasticity / influence checks raise concerns; explanation states the qualification |
| `test_forecast_produces_horizon_values` | Forecast on the monthly revenue sample returns 3 future values + chart |
| `test_unanswerable_question_fails_closed_without_numbers` | Weather question → `failed` / `cannot_answer`; result endpoint 409; no number offered |
| `test_clarification_round_trip` | Missing column → clarification → answer "marks" → plan → Verified mean equal to pandas mean |
| `test_multi_step_clarification_accumulates_answers` | Two clarifications accumulate: mean `annual_spend` by `segment`, plan v3, two answers preserved in question text |
| `test_plan_edit_creates_new_version_and_stales_old_plan` | Edit sum → median makes plan v2; approving old plan id → 409 `stale_plan`; v2 result equals pandas median |
| `test_rejection_cancels_without_computing` | Reject → cancelled, no trust label, result 409 |
| `test_cleaning_preview_apply_creates_immutable_version` | Customer cleanup 84 → 80 rows, 19 → 0 missing, 4 → 0 duplicates, quality 100; versions [2, 1]; v1 preserved; replaying preview → 409 `preview_not_pending` |
| `test_upload_validation_and_uploaded_dataset_analysis` | `.exe` upload rejected; tiny CSV upload → 3 rows; analysis returns East 40 / West 20 |
| `test_traffic_is_labeled_simulated_and_forecast_is_evaluated` | Summary flagged sample with 8 sensors / 10,670 observations; history present; 30-min forecast has leakage checks, holdout metrics (MAE ≥ 0, baseline MAE ≥ 0) and 2 future points |
| `test_benchmark_subset_runs_actual_systems_and_reports_calibration` | Subset run executes only the selected systems; plain LM 0/1 (refuses to guess), AURELIA 1/1 correct, FVR `None` exactly when nothing is Verified |

Manual frontend checks (via the preview browser on the final build) are listed under
"What was verified". The TypeScript check is `cd frontend && npm run typecheck` (passes) and the
production build is `NODE_OPTIONS=--max-old-space-size=2560 npm run build` (passes, ≈39–42 s).

## Benchmark results (final run `bench_1d30ac7fcef54fc7`)

`AURELIA V1 baseline evaluation` — 12 cases × 3 systems = 36 results, all completed, 11 unique
categories, started 06:23:44 UTC and finished 06:24:57 UTC (≈73.6 s wall clock including all
worker runs). These values come from the stored run, not from text typed into the README.

| System | Accuracy (95% Wilson CI) | Correct | Verified labels | Incorrect labelled Verified | FVR (95% CI) | Warning | Cannot answer | FRR | Avg / median latency |
|---|---|---|---|---|---|---|---|---|---|
| Plain local LM (no tools) | 16.7% (2/12) [4.7%, 44.8%] | 2/12 | 0 | 0 | undefined | 0 | 0 | undefined | 0 ms / 0 ms |
| Local LM + sandbox execution | 100% (12/12) [75.7%, 100%] | 12/12 | 0 | 0 | undefined | 0 | 0 | 100% (0/10 verifiable labelled) | 2.99 s / 3.46 s |
| **Complete AURELIA (+ verification)** | **100% (12/12) [75.7%, 100%]** | **12/12** | **2** | **0** | **0.0% (0/2) [0%, 65.8%]** | **8** | **1** | **80% (8/10)** | **3.13 s / 3.57 s** |

What these numbers mean and do not mean:

- **Accuracy is not enough.** AURELIA's headline metric is FVR: zero of its two Verified labels
  were wrong. The 95% Wilson interval is wide (0–65.8%) because only two labels were Verified in a
  12-case, deliberately tiny golden set. This is evidence about this suite, not a guarantee.
- **The baselines cannot issue labels**, so their FVR/FRR are undefined rather than zero. The
  LM+code baseline gets all 12 answers right but labels none Verified, hence its 100% false
  rejection rate: accuracy without verification buys no trust signal.
- **Why AURELIA has 8 warnings and only 2 Verified:** the golden datasets have 3–8 rows by design
  to exercise small-sample handling. AURELIA's verification engine conservatively withholds
  Verified when sample size, distributional assumptions, input quality or forecast sensitivity
  caveats apply. B01–B04 and B06–B08, B10 are correct but carry a Warning; B05 (outlier detection)
  and B09 (clustering) pass every required check; B11 asks for clarification (no label, counted as
  correct non-execution); B12 is Cannot answer.
- **Plain local LM gets 2/12:** it correctly refuses/asks for clarification on B11 and B12, and
  refuses to guess numbers on B01–B10 rather than fabricating them.
- Metric definitions are stored with each run: accuracy = correct / all cases; FVR = incorrect
  Verified / all Verified; FRR = correct verifiable not Verified / all correct verifiable
  (ambiguous and unanswerable excluded); latency is measured wall-clock around each `run_case` on
  this machine; local execution cost is reported as 0 USD.

| Case | Category | Question (abridged) | AURELIA correct | AURELIA label | LM+code correct | Plain LM correct |
|---|---|---|---|---|---|---|
| B01 | Descriptive | What is the average Score? | yes | Warning | yes | no |
| B02 | Aggregation | What is the average Sales for each region? | yes | Warning | yes | no |
| B03 | Aggregation | Show the top 2 categories by total revenue | yes | Warning | yes | no |
| B04 | Missing values | Find missing values | yes | Warning | yes | no |
| B05 | Outlier detection | Find outliers in Value | yes | **Verified** | yes | no |
| B06 | Correlation | Show the correlation between X and Y | yes | Warning | yes | no |
| B07 | Hypothesis testing | Is there a significant difference in Value between group A and group B? | yes | Warning | yes | no |
| B08 | Regression | Run a regression of Sales on Ads | yes | Warning | yes | no |
| B09 | Clustering | Cluster the records into 3 groups using X and Y | yes | **Verified** | yes | no |
| B10 | Forecasting | Forecast Revenue for the next 3 months | yes | Warning | yes | no |
| B11 | Ambiguous | Show me the numbers | yes (clarification requested, not executed) | none | yes | yes |
| B12 | Unanswerable | What is the weather in Paris today? | yes (refused) | Cannot answer | yes | yes |

Ablation summary stored with the run: LM only (16.7% accuracy, 0 verified), LM + execution +
statistics (100% accuracy, 0 verified, FVR undefined, FRR 100%), Full AURELIA (100% accuracy,
2 verified, FVR 0%, FRR 80%). Three systems were executed; the two intermediate ablation columns
from the specification are represented by the LM+execution+statistics column, and the UI says so
rather than inventing extra runs.

## What was verified, and how

Checked on the final build (backend restarted on port 3000 serving the final `frontend/dist`):

- **Build/static checks:** `npm run typecheck` passes; production build passes; backend
  `compileall` passes; `pytest` 15/15 passes; `/api/v1/system/status` reports local-only model and
  subprocess sandbox.
- **Data (desktop 1440 × 1000):** fresh open shows `Sales orders (synthetic)` 180 rows / 9 columns
  / quality 100 with preview, correlation map and quality panel; Columns tab renders column cards;
  Samples modal loads `Customer cleanup practice (synthetic)`; cleaning modal previews 6 operations
  (rows 84 → 80, missing 19 → 0, duplicates 4 → 0) and Apply as v2 creates version 2, keeps v1
  (84 rows), shows the success toast and Version history with quality 100; Upload modal uploaded a
  3-row CSV with the new dataset auto-selected; Delete dataset removed it with confirmation.
- **Ask (desktop):** suggestion question → plan v1 awaiting approval → approve → Verified result
  with headline 42,975.840, 8/8 checks, bar chart and session history; hypothesis question →
  Verified Welch result p = 0.02841; regression question → Warning with the assumption reasons
  shown in the banner; two-step clarification flow (annual_spend → segment → plan v3) works;
  Reject and Cancel this analysis show cancelled states with no result; Code tab renders Monaco
  (Python worker + Independent SQL tabs); plan footer and full "Nothing has been computed yet…"
  note are visible without scrolling at 1440 × 1000.
- **Verify (desktop):** verified sales-by-region analysis shows Verified 8/8, worker vs independent
  DuckDB comparison with 11 agreeing values, check list with evidence drawer, policy panel.
- **Traffic (desktop):** simulated notice, stat cards, Leaflet map with Esri tiles, markers, zoom
  and legend, sensor list and history, forecast panel for Anna Salai with predicted 40.8 km/h,
  holdout metrics and actual-vs-predicted chart.
- **Evaluate (desktop):** final run selected with 100% AURELIA accuracy, FVR 0.0%, 2 Verified,
  FRR 80%, 11 unique categories, three system cards, 36-row case table; outcome filter
  "Incorrect" leaves 10 rows; case modal shows question/expected/actual/grading; "Run new
  benchmark" modal lists 3 systems and 11 categories and the 36-case estimate.
- **Mobile (390 × 844):** Data, Ask, Verify, Traffic and Evaluate load with no horizontal page
  overflow (`scrollWidth ≤ 390`); Ask hero shows the stacked hero, composer and bottom navigation.
- **Automated:** 15 backend tests exercise the real API, local model, worker and verification (see
  Tests); the benchmark itself is a real 36-run execution.

Known limits of this verification:

- **Docker was not available**, so container sandbox mode and Docker deployment were not tested.
  Only the subprocess worker was exercised. Do not treat the subprocess as a hardened security
  boundary.
- **No accessibility audit, screen-reader test, or cross-browser test** (only Chromium) was done;
  Firefox/Safari rendering and touch interactions were not checked beyond the 390 px width probe.
- **Excel uploads** (XLSX/XLS) are implemented on the backend but only CSV upload was exercised in
  the browser; the 25 MB size limit and 250k-row limit were not stress-tested.
- **In-browser upload error states** (e.g. unsupported file chosen in the modal) were not clicked
  through; invalid upload rejection is covered by pytest. The sample-loading flow and dataset
  deletion fallback were checked in the browser.
- **Exam/analysis UI copy** is long in dense panels; truncation with tooltips is used in the
  Evaluate case table and plan rationale, but very long column names in preview tables may require
  horizontal scrolling.
- **The Traffic basemap** needs internet access to fetch Esri tiles; all traffic numbers are local
  and synthetic, but the map background itself is not offline.
- **Optional Ollama path** (localhost metadata, disabled by default) was never enabled or tested,
  and is not needed for any feature.
- **No authentication/multi-user isolation** is implemented; this is a single-user local tool, as
  scoped by the document.

## Limitations and honest scope

- **Local language model:** 132 synthetic training sentences, 12 intents, training accuracy 1.0 on
  its own training set. That number is a sanity check for a tiny classifier, not evidence of
  general language understanding. The model only proposes intent; deterministic rules map words
  to columns and validate plans, so out-of-vocabulary phrasings may be classified conservatively or
  ask for clarification. It cannot chat, summarize arbitrary text, or write prose.
- **No external LLM API** is used or configured. The app makes no OpenAI/Anthropic/Gemini/etc.
  calls; "No external LLM API" appears in the header as a factual status. If a future version
  integrates an external provider, that would be a new, explicitly documented decision.
- **Synthetic data:** all built-in samples, golden benchmark data, and all traffic readings are
  synthetic and labelled as such. Traffic is not live data and forecasts are not navigation advice.
- **Verification is deterministic, not infallible:** it checks computation, schema, invariants,
  claims, assumptions and sensitivity; it cannot know whether a question is meaningful in the
  business sense. Trust labels describe this pipeline's checks and policy version (1.0.0).
- **Benchmark size:** 12 hand-written golden cases with tiny datasets; Wilson intervals are wide,
  especially for FVR (0–65.8%). It is a reproducible calibration check, not a broad accuracy claim.
- **Bundle size:** Plotly and Monaco make the production JS large (≈5.7 MB main, ≈2.9 MB lazy code
  viewer; gzip ≈1.7 MB + ≈0.74 MB). The Code tab is lazy-loaded; both are bundled locally.
- **Storage:** SQLite and local files are suitable for a single local user; there is no concurrent
  multi-writer setup, queue, or retention policy beyond the version directories.
- **Forecast methods:** local statistical baselines (trend/seasonal profiles, naive comparisons)
  are intentionally simple and measured against chronological holdouts; they are not deep
  learning and do not justify causal claims.
- **Consult the document for full scope:** the app implements all five workspaces and the core
  analysis intents, cleaning, verification, traffic, and evaluation flows; specialized extras
  (e.g. a real external LLM gateway, fine-tuned generation, container deployment) were not built
  because they either conflict with the local-only decision or are unavailable here.

## Debugging guide

| Symptom | Likely cause | Fix |
|---|---|---|
| UI still shows old text/layout after an edit | FastAPI serves `frontend/dist`; the SPA is not rebuilt automatically | `cd frontend && NODE_OPTIONS=--max-old-space-size=2560 npm run build`, then hard-refresh the browser |
| Backend edits have no effect | Uvicorn was started without `--reload` | Restart uvicorn (or run with `--reload` in development) |
| Build killed (exit 137) or hangs | Vite build with Monaco exceeds the default Node heap | Use `NODE_OPTIONS=--max-old-space-size=2560 npm run build` |
| `npm run dev` on 5173 shows API errors | Vite proxy targets `127.0.0.1:8000` while the app server is on 3000 | Start a second uvicorn on port 8000 for dev mode, or use the built SPA on 3000 |
| App opens on `Customer cleanup practice (synthetic)` instead of sales | The browser remembers the active dataset in local storage | Choose `Sales orders (synthetic)` in the Data selector, or clear site local storage |
| Answer lingers on "Needs clarification" | Different clarifications are required; earlier answers are retained automatically | Answer the specific column/group question (e.g. a numeric column then a categorical column); use Cancel this analysis to stop |
| Map is blank grey | Esri tiles cannot load (offline/blocked network) | Restore network access for tiles; traffic data/forecast still work if tiles fail |
| Data looks stale after code changes | Old `aurelia.db` still has prior datasets/analyses/runs | Stop server, remove `backend/data/aurelia.db*`, `backend/data/uploads/*`, `backend/data/versions/*` (keep `models/` to avoid retraining), restart |
| Results show many Warnings on the golden benchmark | Golden datasets are intentionally tiny (3–8 rows); warning is the honest small-sample outcome | Use the full sales sample (180 rows) for Verified demos; check the Warning reasons in Verify |
| Tests fail after changing the API/models | Tests inspect real response shapes | Run `.venv/bin/python -m pytest tests -q --tb=short`; adjust code or assertions to the documented contracts, never weaken honesty assertions |
| Need server logs | In this workspace uvicorn output goes to `/tmp/aurelia-server.log`; process id in `/tmp/aurelia-server.pid` | `tail -n 80 /tmp/aurelia-server.log`; error responses also include a `request_id` |
| Model needs retraining | Model files missing or you changed `local_llm.py`/training corpus | Delete `backend/data/models/*.joblib` and `*.meta.json`; restart to retrain (or call `get_local_model()` in a Python shell) |
| Port 3000 already in use | An older uvicorn is still running | Stop it (`kill $(cat /tmp/aurelia-server.pid)`) or choose another port |
| First API call after a restart fails but the server is up seconds later | Bootstrap (schema, knowledge, samples, traffic seed) runs at startup | Wait for `GET /api/v1/system/status` to return 200 before sending requests |

### Reset / clean seed

```bash
cd backend
kill $(cat /tmp/aurelia-server.pid) 2>/dev/null || true
rm -f data/aurelia.db data/aurelia.db-shm data/aurelia.db-wal
rm -rf data/uploads/* data/versions/*
# keep data/models/ for fast startup; delete it to force model retraining
nohup .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 3000 > /tmp/aurelia-server.log 2>&1 &
echo $! > /tmp/aurelia-server.pid
```

The next start recreates the database schema and seeds knowledge, the nine golden datasets, the
primary sales sample, and traffic. Evaluations/analyses from this development session are not
recreated (they are user data), so the clean app will have no benchmark run until you click
**Run new benchmark** (≈75 s) or POST `/api/v1/benchmarks/run`.

### Deliberate non-goals / not done

- No external LLM provider, no OpenAI key handling, no cloud deployment configuration, no Docker
  test.
- No authentication, roles, or multi-tenant storage.
- No automatic background benchmark schedule.
- No commit was made to git; all files are left in the working tree for you to inspect and commit.

## Windows setup, testing, failures and fixes (29 December 2026)

This section records what happened when AURELIA was run and tested on a Windows laptop
(Python 3.14.7, PowerShell, VS Code) after the original build. Debugging and code changes were
done with AI assistance. Where this section differs from earlier parts of the README (test count,
benchmark labels, filtering), this section is newer.

### 1. Setup problems

| Problem | Cause | Fix |
|---|---|---|
| `npm` could not find `package.json` | Commands run in the wrong folder (`aurelia` or `backend`) | Run `npm` in `aurelia-app\frontend` |
| `cd` failed on the full path | Spaces in the user folder name | Put the path in quotes |
| `.venv` could not be loaded | Terminal was not in `backend` | `cd` into `backend` first |
| Port 3000 busy | Used by another project | Run AURELIA on another port |
| Page on 5173 said "Backend offline" (500) | Vite dev server proxies to port 8000; backend was on 3001 | Use port 8000 with `npm run dev`, or open the backend's own port |
| New server failed with error 10048 | An older server still held the port | Stop the old process, then start again |

To run in development:

```powershell
# terminal 1, in backend
.venv\Scripts\python -m uvicorn app.main:app --port 8000
# terminal 2, in frontend
npm run dev
```

### 2. Windows failures in the application

| Symptom | Root cause | Fix |
|---|---|---|
| `ModuleNotFoundError: resource` at startup | `resource` exists only on Unix | Optional import; limits applied only where available |
| `Network access is disabled` while the server started | `sandbox.py` imported `worker_runtime.py` to find its path, which also ran `_disable_network()` in the main server | Call it only under `if __name__ == "__main__":` |
| Welch test failed with `UnicodeEncodeError` | Windows default encoding could not write the letter alpha | Worker writes its JSON as ASCII |
| Regression failed with `WinError 10106` | The worker's reduced environment lacked `SystemRoot` | Pass `SystemRoot` to the worker |

Test progress on Windows: 13 of 15 passed, then 14, then **15 of 15**.

On Windows the worker's CPU and memory limits are **not enforced**. The time limit still applies.
The subprocess worker is not a hardened security boundary.

### 3. Real-data test (Online Retail, 541,909 rows)

- The default 250,000-row limit rejected the upload. It was raised with `AURELIA_MAX_ROWS`,
  `AURELIA_MAX_UPLOAD_MB` and `AURELIA_SANDBOX_TIMEOUT`.
- Cleaning suggestions matched the file: 135,080 missing `CustomerID`, 5,268 duplicates,
  58,619 `Quantity` and 39,627 `UnitPrice` outliers.
- Only duplicates were removed (536,641 rows). Median-filling an ID column would be meaningless,
  and capping both outlier columns cut net revenue by about 28% in a separate test.
- Mean `UnitPrice` 4.633 was Verified and matched an independent calculation.
- Total `Quantity` by `Country` gave United Kingdom 4,250,328, which also matched.

### 4. Logic failures found by testing

**Misleading Verified label.** Mean `UnitPrice` was Verified although the column holds negative
and extreme values. A warning for unusual values was added.

**Silent filter bug (most serious).** A filtered question returned the total of all rows
(5,162,502) with only a Warning. Both calculation methods followed the same incomplete plan, so
they agreed on the wrong answer. Lesson: agreement between two calculations does not show the
question was understood.

- First fix: refuse filtered questions.
- Testing that guard showed that an unknown value (`for Narnia`) still returned a total.
- Final fix: include and exclude filtering (`app/engines/filters.py`). pandas and DuckDB filter
  separately, row counts must match, and filters that cannot be read are refused.
- During development, `Find missing values` was wrongly refused because some product
  descriptions are literally "missing". Free-text columns are now ignored unless the question
  says "for", "excluding" or similar.

| Question | Result |
|---|---|
| `Show total Quantity for France` | 110,438 |
| `Show total Quantity excluding United Kingdom` | 912,174 |
| `Show total Quantity for Narnia` | Cannot answer |

**False warning.** The new warning flagged negative X and Y coordinates in the clustering
benchmark, reducing Verified labels from 2 to 1. Negatives are now flagged only when they are
under 5% of a column. Verified labels returned to 2.

### 5. Test results

| Test | Result |
|---|---|
| Original automated tests on Windows | 15 passed (before filtering) |
| With 14 filter tests added (`tests/test_filters.py`) | 29 passed (Linux copy and Windows laptop) |
| Benchmark, 12 cases | 12 of 12 correct, 2 Verified, no wrong answer marked Verified |
| Traffic forecast (East Coast Road, 60 min) | 44.9 km/h; holdout MAE 4.28 vs baseline 6.1 (simulated data) |
| Unrelated question (weather) | Cannot answer |
| Vague question ("Show me the numbers") | Asked for clarification |
| Edit plan and Reject on Windows | Checked manually, both worked |

### 6. Known limits

- No date, numeric-range or number/code filters. Values must be written as they appear in the data.
- No calculated columns such as `Quantity * UnitPrice`.
- ID columns such as `InvoiceNo` are treated as numbers.
- The language layer is a small intent classifier, not a general LLM.
- The benchmark has only 12 small cases, so 100% accuracy is not evidence of general reliability.
- The SQL shown in the Code tab notes the filter as a comment and does not apply it.

---

Built and documented end-to-end as AURELIA V1. If something behaves differently from this log, the
first place to look is the verification section above and the troubleshooting table; the second is
`backend/tests/test_aurelia.py`, which encodes the expected API behaviour.
