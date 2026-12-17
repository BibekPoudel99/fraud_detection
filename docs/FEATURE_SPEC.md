# FEATURE_SPEC.md — features, shared function, and state handling

**Status:** Frozen feature schema `1.0.0`. S1-09 real-data parity verification completed in two runs with an identical features hash. The Redis-backed priming and Flow A measurements are now recorded in `docs/flow_a_latency_run.md`; the deployed `xgb-0001` replay evaluation is recorded in `docs/results/replay_evaluation_xgb-0001.md`. Historical EDA and schema decisions are retained below. **Owner:** Bibek.
**Feeds:** `docs/API_CONTRACT.md` (feature names and `feature_schema_version`), the EDA/split notebook, the model-training notebook, the Flow A fraud consumer, and Flow C batch scoring.

**Read this first.** The gates in section 7 were pre-registered (keep/drop rule fixed before the numbers were seen) and have now been run on the real data (results in section 9). **Gate G2 failed**, so the four origin-side "transfer-then-cash-out" features were dropped and the schema went from 0.1.0 (16 features) to 0.2.0 (12 features). Everything else survived. The real-data parity run (S1-09, section 6.2) has since passed: on the real replay pool the primed stream features equal the batch features exactly. The baseline model comparison (S1-11, 9 Dec 2026) is summarised in sections 3, 6.1 and 10; the full tables are in `docs/results/baseline_metrics.md`. The separate replay-pool evaluation is recorded in `docs/results/replay_evaluation_xgb-0001.md`.

---

## 1. Decisions and rationale

| # | Decision | Why (viva-ready) | Alternative rejected |
|---|---|---|---|
| D1 | **One feature function for training, Flow A and Flow C**, split into two pure pieces: `compute_features(event, dest_state)` (read-only) and `update_dest_state(event, dest_state)` (returns the next state). Both live in `shared/features/` and are imported everywhere. | Training/serving skew is the standard way a "real-time" model silently underperforms. One implementation makes the two paths identical by construction, and a parity test (section 6) proves it on real data. | A vectorised pandas version for training plus a streaming version for the workers: faster to run, but two implementations of every feature. |
| D2 | **Score first, then update state; history means only events processed earlier.** The event model has no label field. | Structural leakage guard: an event can never see itself or its own label, and the state can never contain a future event. Tests 3 and 4 try to break this. | Relying on convention ("remember not to use the label"). |
| D3 | **Only `TRANSFER` and `CASH_OUT` are scored** (the other three types never reach `/predict`). **Confirmed (section 10).** | PaySim's fraud label appears only on those two types (README sections 1 and 7), so a model has nothing to learn about the other three and any score on them would be meaningless. It also matches the locked detection scope. | Scoring all five types: dilutes the base rate and implies a claim the data cannot support. |
| D4 | **State is "inbound `TRANSFER` credits per account", read for the recipient only.** No per-origin state and no per-origin spending history. | Confirmed by gate G1 on the real data: 6,353,307 distinct `nameOrig` values in 6,362,620 rows (99.85% distinct), so per-origin history is empty for almost every row. Gate G2 then showed the origin-side chain (did the sender just receive a transfer?) carries no signal, so the state now serves only the recipient-side fan-in features. Memory grows with distinct *recipients*. | Full per-account history for all 6M+ origins: large memory, mostly-degenerate features. |
| D5 | **Features for the whole dataset come from one chronological pass; the splits are cut afterwards by row position.** State carries across split boundaries. | Production works this way: a transaction in the test period is scored with history that includes earlier (training-period) events. Each row's features still use only earlier rows, so there is no leakage. | Recomputing features per split from empty state: test rows would look like cold-start accounts, unlike anything in production. |
| D6 | **Flow A starts with state primed from the batch pass, for the accounts that appear in the replay pool only.** | Priming makes replay features *exactly equal* to the batch features for the same rows (test 6; confirmed on the real replay pool, section 6.2), so live-demo numbers and the reported test-style numbers are computed the same way. Only accounts in the replay pool matter, because a row's features depend only on the recipient's state, so only recipient accounts of the replay pool need priming and memory stays small. | Cold start: every account looks new at the start of the replay, which is a demo artefact, not behaviour. |
| D7 | **Flow C starts from empty state**, over the uploaded file only, sorted by `step` (stable). | An uploaded file carries no earlier history. The history features are therefore weaker in Flow C than in Flow A. This is a stated limitation, not hidden. | Looking up history for uploaded rows in Redis/Postgres: it would mix an uploaded file with live state. |
| D8 | **No missing values, ever.** Every feature is defined for every scored row, with an explicit sentinel and, where a sentinel could be ambiguous, a companion flag. | The API contract rejects NaN, and imputation by the model service would be a second implementation of feature logic. | NaN passed through to XGBoost: works, but Logistic Regression would need a separate path. |
| D9 | **Fitted preprocessing (e.g. the Logistic Regression scaler) lives in the model artifact, not in this function.** | Scaler parameters are learned from the training split; this function holds only stateless, deterministic logic. (Same boundary as `API_CONTRACT.md` section 2.) | Fitting a scaler in the shared function: it would leak validation/test statistics or need its own versioning. |

## 2. Column by column

PaySim has 11 columns. Descriptions are from the dataset documentation as reproduced in a [secondary source](https://medium.com/@lukewago/financial-datasets-for-fraud-detection-af20be29ffbc); the Kaggle page itself did not render for me, so column *spellings and behaviour* are confirmed only by your own `data_loader.py` output and the EDA gates.

| PaySim column | Documented meaning | Role in the feature function | Rationale |
|---|---|---|---|
| `step` | One step = 1 hour; 744 steps (30-day simulation) | **State clock only.** Used for window arithmetic (`current step − credit step`). **Not** a model feature. | A raw step lets a tree memorise *when* in the 30 days fraud happened. That is a property of one simulation run and not behaviour. |
| `type` | `CASH_IN`, `CASH_OUT`, `DEBIT`, `PAYMENT`, `TRANSFER` | Scope gate (D3) and feature `type_is_transfer`. | Scope is TRANSFER/CASH_OUT, so one binary feature carries all the type information. |
| `amount` | Transaction amount, local currency | `log_amount`; numerator of the two ratio features. | Heavy-tailed; log keeps Logistic Regression stable. Trees are unaffected. |
| `nameOrig` | Customer who started the transaction | **State key only**, never a feature. Looked up to read the sender's inbound-credit state. | An identifier. Using it as a feature would let a model memorise accounts. |
| `oldbalanceOrg` | Sender balance before | `log_orig_balance_before`, `amount_to_orig_balance`, `orig_balance_zero`, balance-error feature. | Balance-relative size is the available proxy for "inconsistent with the account's profile" (section 4). |
| `newbalanceOrig` | Sender balance after | `orig_drained`, `orig_balance_error`. | "Account emptied" is the fund-draining signature of the scoped fraud type. |
| `nameDest` | Recipient. Names starting with `M` are merchants and carry no balance information | **State key only.** | As `nameOrig`. Gate G4 checks that merchants never appear as recipients of `TRANSFER`/`CASH_OUT`; if they do, add a `dest_is_merchant` feature. |
| `oldbalanceDest` | Recipient balance before | `dest_old_balance_zero`, `dest_balance_error`. | Balance-consistency group, see the ablation note in section 3. |
| `newbalanceDest` | Recipient balance after | `dest_new_balance_zero`, `dest_balance_error`. | As above. |
| `isFraud` | Transactions made by the simulation's fraudulent agents, which "take control of customer accounts" | **Label only.** Not in `TransactionEvent`, not in the state, never in a request. | Label leakage guard (D2). |
| `isFlaggedFraud` | Flags an "illegal attempt": a single transfer above 200,000 | **Excluded from features.** Used as rule baseline **R1** in the model comparison (section 6.1). | It is the simulator's own business rule over `amount`, so as a feature it is redundant at best and a leak of simulator logic at worst. |

## 3. Feature catalogue (12 features, schema 1.0.0)

Constants (single frozen config, a change bumps the schema version): `window_steps = 24`, `ratio_clip = 10.0`. Both are **starting values** to confirm in EDA. "Window" means events with `current_step − credit_step < 24`, so same-step earlier events count.
Helpers: `log1p_nn(x) = log(1 + max(x, 0))`; `signed_log1p(x) = sign(x) · log(1 + abs(x))`; `ratio(a, b) = min(a / b, ratio_clip)` if `b > 0`, else `0`.

| # | Feature | Definition | Group | Maps to |
|---|---|---|---|---|
| 1 | `type_is_transfer` | 1 if `TRANSFER`, 0 if `CASH_OUT` | stateless | scope |
| 2 | `log_amount` | `log1p_nn(amount)` | stateless | — |
| 3 | `log_orig_balance_before` | `log1p_nn(oldbalanceOrg)` | stateless | red flag 4 (partial) |
| 4 | `amount_to_orig_balance` | `ratio(amount, oldbalanceOrg)` | stateless | red flag 4 (partial) |
| 5 | `orig_balance_zero` | 1 if `oldbalanceOrg == 0` | stateless | companion flag to #4 |
| 6 | `orig_drained` | 1 if `oldbalanceOrg > 0` and `newbalanceOrig == 0` | stateless | fund-draining scope |
| 7 | `orig_balance_error` | `signed_log1p(oldbalanceOrg − amount − newbalanceOrig)` | **balance-consistency** | — |
| 8 | `dest_balance_error` | `signed_log1p(oldbalanceDest + amount − newbalanceDest)` | **balance-consistency** | — |
| 9 | `dest_old_balance_zero` | 1 if `oldbalanceDest == 0` | **balance-consistency** | — |
| 10 | `dest_new_balance_zero` | 1 if `newbalanceDest == 0` | **balance-consistency** | — |
| 11 | `dest_inbound_transfer_count_24h` | number of inbound `TRANSFER`s to the **recipient** in the window (fan-in) | stateful | — (mule-style recipient) |
| 12 | `dest_has_prior_inbound_transfer` | 1 if the recipient has *ever* received a `TRANSFER` before | stateful | weak proxy only, see section 4 |

Notes:
- **Sentinels.** None needed now: the count features use `0` for "none", and the flags are 0/1. (The dropped origin-side features had used `24` as a sentinel.)
- **Dropped in 0.2.0 (gate G2):** `orig_inbound_transfer_count_24h`, `log_orig_inbound_transfer_sum_24h`, `steps_since_orig_last_inbound_transfer`, `amount_to_orig_inbound_sum`. See section 7 and 9.
- **Balance-consistency group (#7 to #10) carries a simulator-artefact risk.** In a real payment system a balance mismatch would mean something different; in PaySim it may simply reflect how the simulator writes balances, and these features are known to be strongly predictive in public PaySim notebooks. **Required experiment:** every model in the comparison table is reported with and without this group, so any headline number is not inflated by a simulator quirk, and the viva answer to "does it transfer?" is evidence, not opinion. **Result (S1-11, test split, 9 Dec 2026):** PR-AUC with and without the group: Logistic Regression 0.9951 and 0.7690; Random Forest 0.9999 and 0.9997 (difference not distinguishable from 0); XGBoost 1.0000 and 0.9937. Tables, intervals and reading: `docs/results/baseline_metrics.md`.
- **Self-transfer** (`nameOrig == nameDest`): both states are read before the update, so a transfer never sees its own credit.

## 4. FIU-Nepal red flags: what is and isn't represented

The five red flags below are the ones listed in README section 2 (from the verified FIU-Nepal 2024 report). The honest claim for the report is **"informed by"**, with the mapping stated flag by flag:

| FIU-Nepal red flag | Representable in PaySim? | How |
|---|---|---|
| Multiple accounts opened under one identity | **No** | PaySim has no identity field. |
| Rapid transactions shortly after account opening | **No (not faithfully)** | There is no account-opening date. "First seen in the dataset" is an artefact of where the 30-day window starts, and with near-unique origins it is almost always true. #12 ("recipient never received a transfer before") is a *weak* proxy for a fresh recipient account and must not be described as account age. |
| Transfer followed by immediate withdrawal | **No (gate G2 failed)** | The candidate features (did the account now cashing out just receive transfers?) were dropped: none of the 1,826 fraud cash-outs in the train split follows an inbound transfer to the same account within 24 steps. Not operationalised. |
| Behaviour inconsistent with the account holder's economic profile | **Partially** | Balance-relative size (#3, #4, #6) only. No per-account history (D4). |
| Geographic / device anomalies | **No** | No location or device fields. |

**Claim wording for the report (after G2):** *"The features partially represent one of the five FIU-Nepal red flags (behaviour inconsistent with the account holder's profile, through balance-relative size). Transfer-then-immediate-withdrawal could not be operationalised because PaySim does not link the two legs at the account level (EDA gate G2); the other three cannot be represented in PaySim. All are listed as limitations."*

## 5. The shared function

### Signatures (`shared/features/core.py`, full code in Appendix A)

```python
FEATURE_SCHEMA_VERSION: str                 # "1.0.0"
FEATURE_NAMES: tuple[str, ...]              # fixed order; equals the model artifact's feature_names
SCORED_TYPES = {"TRANSFER", "CASH_OUT"}

class TransactionEvent(BaseModel): ...      # snake_case PaySim fields, NO label, extra="forbid"
@dataclass(frozen=True)
class AccountState:                         # inbound credits inside the window + lifetime count
    inbound: tuple[tuple[int, float], ...]
    inbound_total: int

class StateStore(Protocol):
    def get(self, name: str) -> AccountState: ...   # empty state if unknown; must not create
    def put(self, name: str, state: AccountState) -> None: ...

def compute_features(event, dest_state, cfg=CONFIG) -> dict[str, float]               # read-only
def update_dest_state(event, dest_state, cfg=CONFIG) -> AccountState                  # next state
def process_event(event, store, cfg=CONFIG) -> dict[str, float] | None               # compute, then update
def build_feature_table(df, store=None, cfg=CONFIG) -> (DataFrame, StateStore)         # batch driver
```

`process_event` is for **training and Flow C**. The **Flow A worker uses `compute_features` and `update_dest_state` separately**, because it has to call `/predict` and write to the database between them (below). It is the same two functions, so parity holds.

### Using it in the training notebook

```python
from data_loader import load_paysim
from shared.features import build_feature_table, FEATURE_SCHEMA_VERSION

df = load_paysim()                          # original CSV row order
feats, store = build_feature_table(df)      # ONE chronological pass over all rows
feats.to_parquet(f"data/cache/features_v{FEATURE_SCHEMA_VERSION}.parquet")   # gitignored cache
y = df.loc[feats.index, "isFraud"]
# cut train / val / test / replay by ROW POSITION of df (README 7.1), then select feats.index within each
```

### Ordering rules (these are what make the claims true)

1. Input order is the **original CSV order**, with `step` non-decreasing. `build_feature_table` raises if it is not. Events inside one step are processed in row order.
2. The replay producer emits events in that same order from a **single producer**.
3. The Flow A fraud consumer must be a **single consumer instance** (one `XREADGROUP` consumer). State depends on order, so parallel consumers on one stream would reorder events and silently change features. (A scaled-out version would partition by account; that is future work.)

### Flow A worker sequence (exactly-once effect on state, at-least-once delivery)

For each stream event, in this order:

1. `compute_features` from the stored recipient state (read only). Out-of-scope type: skip to step 5.
2. `POST /predict` (retry rules in `API_CONTRACT.md` section 8).
3. Write the prediction to `fraud_predictions` (unique on `(transaction_id, model_version)`, so a repeat insert is a no-op). Also store the feature vector with the row (a `features` JSONB column) so any prediction can be explained later.
4. If `/predict` failed permanently, dead-letter the event.
5. **In one Redis transaction (`MULTI`/`EXEC`):** write the new recipient state from `update_dest_state` **and** `XACK` the message. Do this on the dead-letter path too, so one bad event cannot desynchronise later features.

A crash before step 5 means redelivery: features are recomputed from the unchanged state (deterministic), the database insert is a no-op, and the state update then happens exactly once.

**Redis layout (suggestion):** key `acct:{name}`, value `json.dumps({"inbound": [[step, amount], ...], "total": n})`. Python's JSON round-trips floats exactly, which is what test 5 checks.

### Priming (D6), done by your ETL

After the batch pass over the rows *before* the replay pool, copy `store.get(name)` into Redis for every `name` in `{nameDest}` of the replay-pool rows (features read the recipient only), and record it in `etl_runs`. Test 6 shows this reproduces batch features exactly on synthetic data, and the S1-09 run confirmed it on the real replay pool (section 6.2).

## 6. Tests and acceptance criteria

`tests/test_features.py` (13 feature tests; 30 with the API schema tests, pass on synthetic data in my sandbox; the real-data run is section 6.2). Mutation checks: deliberately updating state before scoring, or moving the window boundary by one step, each make tests fail.

| # | What it proves |
|---|---|
| 1 | Hand-computed recipient-side values (fan-in count, lifetime flag) are as expected. |
| 1b | The dropped origin-side features stay dropped (12 names, none containing `orig_inbound`). |
| 2 | Window boundary: a credit 23 steps old counts, 24 steps old does not. |
| 3 | **No future leakage:** features for the first *k* rows are identical when only the first *k* rows exist, and when every later row is altered. |
| 4 | **Label independence:** flipping `isFraud` and `isFlaggedFraud` changes no feature; the event model rejects an `isFraud` field. |
| 5 | Batch pass equals streaming through a store that round-trips state via JSON (Redis stand-in), bit for bit. **Run this same test against your real Redis store.** |
| 6 | State primed at the replay boundary (only recipient accounts in the tail) reproduces the batch features for the tail, bit for bit. |
| 7 | All outputs finite; columns equal `FEATURE_NAMES` in order; only scored types; ratios within the clip. |
| 8 | Out-of-order input rejected; out-of-scope type cannot be scored; self-transfer reads state before update; NaN event rejected. |

**Real-data acceptance criteria (S1-09, checked by `notebooks/02_features_and_parity.ipynb`).** A run is accepted only if every gate passes; the notebook stops with an error otherwise. Results are in section 6.2.

| Gate | Requirement |
|---|---|
| F1 | Schema is the pre-registered 12-feature schema evaluated at gate time (`0.2.0`); the current frozen version is `1.0.0`. No `orig_inbound` names. |
| F2 | The frame has exactly 6,362,620 rows (the `data_loader.py` run on the real CSV). |
| F3 | One feature row per `TRANSFER`/`CASH_OUT` row; columns equal `FEATURE_NAMES` in order; all values finite; ratio within `[0, 10]`; flags 0/1; count a non-negative integer; log features non-negative. |
| F4a, F4b | Features for a prefix (first 1M rows; all rows before the replay pool) equal the same rows from the full pass, maximum absolute difference exactly `0.0` (test 3 on real data). |
| F5 | The trusted path (`validate=False`) equals the validated path on the first 1M rows, exactly. |
| F6 | `data/cache/features_v<version>.parquet` reads back identical. |
| F7 | **Priming parity:** primed JSON-backed stream features equal the batch features on the whole replay pool, maximum absolute difference exactly `0.0` (test 6 on real data). |
| F8 | **Control:** the same stream from an empty store differs, so F7 could have failed. |

The deployed model artifact and inference-service use feature schema `1.0.0`. This schema alignment is verified in the current implementation. A separate parity test against the real Redis-backed store, and measurement of Redis state memory, remain follow-up validation items; S1-09 used a JSON-backed store.

**Cost.** Measured, see section 6.2. State memory grows with distinct *recipients of transfers*.

### 6.1 Rule baselines (extra rows in the model comparison table)

**Purpose.** Show what static rules achieve on the same rows as the ML models. This supports the problem statement (README section 2) that rule-based engines are rigid, and it tests our own hypothesis of what the fraud looks like (an account-draining move of a large amount).

| Row | Rule (predict fraud when...) | Source of the rule |
|---|---|---|
| **R1** | `isFlaggedFraud == 1` | The simulator's own flag, used exactly as supplied. Never a model feature. Observed behaviour (G7): the flag is set on only 16 rows of 6.36M, so it is expected to have near-zero recall. |
| **R2** | type is `TRANSFER` or `CASH_OUT`, **and** `oldbalanceOrg > 0` and `newbalanceOrig == 0` (the account is drained; equals feature `orig_drained == 1`) | Our drain hypothesis. |
| **R3** | R2 **and** `amount > 200,000` | Drain + bulk. The 200,000 figure is borrowed from PaySim's documentation, **not tuned on our data**. Train-split exploration (3,633 fraud, 5 Nov 2026): R2 recall 0.979, precision 0.004 (TP 3,558, FP 818,744); R3 recall 0.636, precision 0.006 (TP 2,309, FP 417,409). The filter halves false positives but loses a third of the fraud. Test split (S1-11, 9 Dec 2026; 274,283 scored rows, 1,246 fraud, base rate 0.00454): R1 TP 3, FP 0, FN 1,243; R2 TP 1,207, FP 115,728, FN 39 (recall 0.9687, precision 0.0103); R3 TP 821, FP 55,047, FN 425 (recall 0.6589, precision 0.0147). Rule 4 below was not triggered: the best rule's F1 is 0.0287. |

Rules for using them:
1. All three are fixed here, before the test split is read. Nothing is tuned on the test split.
2. They output yes/no, not a score, so report precision, recall, F1 and the confusion matrix; PR-AUC is "n/a (no score)".
3. Same test rows and same denominator as the ML models (gate G6).
4. If a one-line rule (R2 or R3) comes close to XGBoost, **say so in the report.** It is a finding about how simple PaySim's fraud is, and it feeds the artefact-risk discussion in section 3. Do not hide it.

### 6.2 Real-data run (S1-09, 6 Nov 2026)

**What was run.** `notebooks/02_features_and_parity.ipynb`, twice (07:03 and 07:14 UTC), Python 3.11.5, pandas 3.0.5, numpy 2.4.6, Windows (as reported by `platform`), every event validated by `TransactionEvent` (`validate=True`). One chronological `build_feature_table` pass over all 6,362,620 rows; labels were dropped at load and never read. Then, for the replay pool (rows from 6,040,750, from `docs/split_boundaries.json`; 321,870 rows, 5.06% of the data, cut at the start of a `step`):

1. Batch pass over the rows before the pool, giving state at the boundary.
2. State copied, for the recipient accounts of the pool's scored rows only, into a JSON-backed store in the Redis layout of section 5.
3. The pool streamed through the Flow A worker sequence (`compute_features`, then `update_dest_state`).
4. Comparison with the batch features for the same rows, exact equality required.
5. Control: the same stream from an empty store.

The two runs above are the 6 Nov 2026 runs (schema `0.2.0`); their figures come from their own reports. The committed `docs/results/s1_09_feature_run.json` was overwritten later by the freeze re-run (5 Dec 2026, schema `1.0.0`), described next, so its cost figures are those of the third run, not of run 1 or run 2.

**Gate results (both runs):**

| Gate | Result | Detail |
|---|---|---|
| F1 | PASS | Schema `0.2.0`, 12 features, no origin-side chain features. |
| F2 | PASS | 6,362,620 rows. |
| F3 | PASS | 2,770,409 rows x 12 columns, none of the integrity checks failed. |
| F4a | PASS | First-1M features equal the same rows of the full pass: max abs diff `0.0`. |
| F4b | PASS | Features of all rows before the replay pool equal the same rows of the full pass: `0.0`. |
| F5 | PASS | `validate=False` equals `validate=True` on the first 1M rows: `0.0`. |
| F6 | PASS | Parquet cache reads back identical (`0.0`); 81 MB on disk. |
| F7 | PASS | 133,794 scored replay rows; max abs diff `0.0`; bitwise equal; 50,325 accounts primed. |
| F8 | PASS | Cold start differs on 55,474 of 133,794 rows. |

**Reproducibility.** The SHA-256 of the feature table (index and values) was `5f102f58ba3618731f95a07f6834a068e618736a9f274e26ef52156ca83adea9` in both 6 Nov runs and in the freeze re-run of 5 Dec 2026.

**Parity detail:**

| Quantity | Value |
|---|---|
| Scored rows in the whole dataset | 2,770,409 |
| Replay pool: rows / scored rows | 321,870 / 133,794 |
| Distinct recipient accounts of the pool's scored rows / those with prior state, primed | 119,253 / 50,325 (42.2%) |
| Maximum absolute difference, primed stream vs batch | `0.0` (bitwise equal) |
| Control, cold start: rows differing from batch | 55,474 of 133,794 (41.5%) |
| ...of which `dest_has_prior_inbound_transfer` / `dest_inbound_transfer_count_24h` | 55,474 / 24 rows |

**Cost** (validated path; times are for one machine, RSS is process memory sampled every 50 ms, so a very short spike can be missed):

| Pass | Rows | Scored rows | Seconds (run 1 / run 2) | Rows per second (run 1 / run 2) | RSS before the pass (MB) | Peak RSS (MB) | Extra memory the pass needed (MB) | State accounts |
|---|---|---|---|---|---|---|---|---|
| First 1M rows | 1,000,000 | 445,100 | 8.8 / 8.2 | 113,834 / 122,670 | 1,953 / 1,950 | 1,953 / 1,950 | not measurable (see below) | 38,876 |
| Full pass | 6,362,620 | 2,770,409 | 56.9 / 79.7 | 111,766 / 79,875 | 1,335 / 1,332 | 3,071 / 3,047 | 1,736 / 1,715 | 237,006 |

**Freeze re-run (5 Dec 2026, 08:14 UTC, schema `1.0.0`; the run the committed JSON holds).** All gates passed with the same features hash and the same parity figures (50,325 primed accounts, 119,253 replay recipients, 55,474 cold-start rows differing, maximum absolute difference `0.0`). Cost:

| Pass | Rows | Scored rows | Seconds | Rows per second | RSS before (MB) | Peak RSS sampled (MB) | Extra memory (MB) | Lifetime peak RSS (MB) | State accounts |
|---|---|---|---|---|---|---|---|---|---|
| First 1M rows | 1,000,000 | 445,100 | 17.4 | 57,324 | 1,924 | 1,947 | 24 (not usable, see below) | 1,982 | 38,876 |
| Full pass | 6,362,620 | 2,770,409 | 99.6 | 63,854 | 1,318 | 3,054 | 1,736 | 3,099 | 237,006 |

The full pass took 56.9 s, 79.7 s and 99.6 s in the three runs on one machine. (An earlier version of this section gave only the first two runs and described the committed JSON as the second run; the JSON holds this third run, so the figures could not be reconciled until this table was added.)

**Reading the numbers (state this in the report).**
- **Speed:** the same computation took 57 s, 80 s and 100 s in three runs on the same machine, so quote a range (about 64,000 to 112,000 rows per second, roughly 1 to 1.7 minutes for the full pass), not a single figure.
- **Memory:** the full pass peaked at about 3.05 to 3.07 GB of process memory, of which about 1.3 GB was already there (the loaded nine-column frame); the pass itself needed about 1.7 GB. What that 1.7 GB is made of was not profiled. The lifetime peak the operating system reported (3,113, 3,116 and 3,099 MB in the three runs) agrees with the sampled peak.
- **The 1M memory figure is not usable.** The first two runs show 0 MB of extra memory for the first 1M rows (the freeze re-run shows 24 MB). The process already held freed memory from loading the data and reused it, so the figure does not measure the pass. Use the full-pass figures for capacity; use the 1M run only for speed.
- **Live memory is a different quantity.** In the Flow A worker the state lives in Redis, not in process memory. The 16 Dec 2026 Redis priming run measured a 10,359,664-byte (10.36 MB) increase for 50,325 recipient-state keys; processed-marker keys were not included. See `docs/flow_a_latency_run.md`. Do not quote the batch process figure for Redis memory.
- **What the cold-start control shows.** Pre-boundary history matters mostly through the lifetime flag (`dest_has_prior_inbound_transfer`, 55,474 rows). The 24-step window reaches across the boundary for only 24 rows, because it can only touch rows within about 24 steps of the boundary. So the window logic *across the boundary* was exercised on real data by only 24 rows, and its 23-versus-24-step behaviour rests mainly on unit test 2. The control says nothing about how often the count feature is non-zero overall; that distribution has not been looked at yet (section 10, open items).

**Why this design (viva-ready).**

| Choice | Reason | Alternative rejected |
|---|---|---|
| Exact equality (`0.0`), not a tolerance | Both paths run the same Python functions on the same floats in the same order. Any difference is a real bug; a tolerance would hide it. | `np.allclose`: would pass a window error whose effect is small. |
| Prime only the recipients of the pool's scored rows | A row's features read only its recipient's state (D4), so no other account can matter. Memory stays small, as it will in Redis. | Copy the whole state: same result, far more memory. |
| Worker sequence with a JSON round trip | Tests the exact call order and the serialisation the worker will use, before Redis exists. | `process_event` on a `DictStore`: already covered by tests 5 and 6, and it does not exercise the worker's order or serialisation on real values. |
| Cold-start control | Shows the priming step does work. Without it a passing F7 could mean the test is blind. | Reporting F7 alone. |
| No labels in the notebook | Nothing decided here can be informed by labels. | Loading `isFraud` "for later". |
| Two identical runs, compared by hash | Shows the result does not depend on a session or on run order. | A single run. |

**What this does not show.** It does not show that the features are *useful* (that is the model comparison, S1-11 onward). It does not test concurrent consumers (a single consumer is required, section 5) or Flow C (which starts from empty state by design, D7). The later Redis-backed priming and paced-flow measurements are documented separately in `docs/flow_a_latency_run.md`.

## 7. EDA gates (decision rules fixed in advance)

Run these first in the EDA notebook. Record the numbers in this file (section 9) when you freeze the schema.

| Gate | Question | How | Rule |
|---|---|---|---|
| **G1** | Do origin accounts repeat? | Share of `nameOrig` values appearing in more than one row. | If still ~99.85% distinct: D4 stands. If a material share repeats: add per-origin history features in 0.2.0. |
| **G2** | Does the transfer-then-cash-out chain exist **at the account level** in this data? | Among `CASH_OUT` rows **in the train split only**, the share whose `nameOrig` received a `TRANSFER` in the previous 24 steps, **for fraud rows vs legitimate rows**. | If the share is not materially higher for fraud rows (for example it is near zero for both), features #11 to #14 cannot carry signal. Drop them, keep the rest, and in the report say the label encodes the scope but the account-level chain is not recoverable from PaySim. Do **not** claim FIU red flag 3 as operationalised (section 4). |
| **G3** | Is the CSV in `step` order? | `df["step"].is_monotonic_increasing`. | Must hold; otherwise the whole chronological design is void. |
| **G4** | Are merchants ever recipients of `TRANSFER`/`CASH_OUT`? | Count `nameDest` starting with `M` in those types. | The secondary notebook I found reports none. If any exist, add `dest_is_merchant`. |
| **G5** | Self-transfers | Count `nameOrig == nameDest`. | Informational; the function already handles it. |
| **G6** | Base rates and denominators | Fraud count and rate over **all rows** and over **`TRANSFER` + `CASH_OUT` only**. | Every reported metric states which denominator it uses. The scoped rate is higher than the dataset-wide ~0.13%, and PR-AUC depends on it. |
| **G7** | `isFlaggedFraud` | Count of 1s, and whether they are all transfers above 200,000 (all rows); how R1 behaves on the **train** split. | Confirms the documented rule; informs rule baseline R1. |

**How the gates are run (`notebooks/01_eda_and_split.ipynb`).**
- **Label-free gates** (G1, G3, G4, G5) run on all rows. **Anything that reads `isFraud` to decide a design question (G2, G7, the exploration section) runs on the train split only**, so no feature decision is informed by validation, test or replay labels. G6 only counts rows and frauds per split.
- **"Material" and "signal" need numbers, so the notebook fixes them in its first cell before any output is seen:** G1 revisits per-origin history if at least 5% of scoped rows have a repeated origin; G2 keeps features 11 to 14 only if at least 5% of fraud cash-outs have an inbound transfer in the previous 24 steps **and** that share is at least 2 times the share among legitimate cash-outs. Change them only before the first run, and commit the change.
- **Split mechanics:** cut by row position in the original order at about 70 / 15 / 10 / 5 percent (train / validation / test / replay), each cut snapped to the start of a `step` so no step is shared between two splits. No randomness is used. Boundaries are saved to `docs/split_boundaries.json`.

## 8. Deferred or excluded (with reasons)

| Item | Why not in 0.2.0 |
|---|---|
| `hour_of_day` (`step % 24`) | README 5.17 already warns that timing norms in PaySim (modelled on an African mobile-money context) may not transfer to Nepal; add only as an ablation candidate. |
| Per-origin history (count, amount vs own mean, time since first seen) | Gate G1 and D4. |
| Distinct senders to a recipient | Needs a set per account (heavier state). Candidate for a later version if #11 proves useful. |
| Origin-side inbound-transfer features (4) | **Dropped in 0.2.0**: gate G2 failed on the real train split (no signal). Revisit only with real, account-linked data (README 11.1). |
| Raw `step`, account names, `isFlaggedFraud`, `isFraud` | Section 2. |

## 9. Change policy and freeze

- **Freeze completed:** gates G1 to G7 are recorded below, and the real-data parity run (S1-09, section 6.2) passed twice with an identical features hash. The current frozen schema is `1.0.0`. The API contract documents the implemented version.
- **Any** change to `FEATURE_NAMES`, a formula, `window_steps` or `ratio_clip` bumps `FEATURE_SCHEMA_VERSION`: MAJOR for a removed/renamed/redefined feature, MINOR for an added one, PATCH for no change in output (refactor only). The model artifact stores the version; `/predict` returns 409 on a mismatch (`API_CONTRACT.md`).
- Changes go through a PR that updates this file and `shared/features/` together.

**Gate results (real data, run 5 Nov 2026 with `notebooks/01_eda_and_split.ipynb`; 6,362,620 rows; boundaries in `docs/split_boundaries.json`):**

| Gate | Result | Consequence |
|---|---|---|
| G1 | 6,353,307 distinct `nameOrig` (99.8536%); 0.2930% of scoped rows have a repeated origin (cutoff 5%) | D4 stands; no per-origin history. G1b: 77.5% of TRANSFER rows have a recipient that receives more than one transfer, so recipient fan-in is non-degenerate. |
| G2 (train) | 1,826 fraud cash-outs: **0%** follow an inbound transfer to the same account in 24 steps; legitimate: 0.0011% of 1,569,816. Fraud TRANSFER recipients that later cash out: 0%. Only 131 accounts are both a transfer recipient and a cash-out sender. Lift 0.00 (rule: share >= 5% and lift >= 2) | **Failed. Features 11 to 14 dropped; schema 0.2.0.** FIU red flag 3 not claimed. |
| G3 | Pass: steps 1 to 743, monotonic, 743 distinct | Chronological design valid. The simulation has 743 steps in this file, not 744. |
| G4 | 0 merchant recipients on scored types | No `dest_is_merchant` feature needed. |
| G5 | 0 self-transfers | Informational. |
| G6 | 8,213 frauds: 0.1291% of all rows, 0.2965% of scoped rows. Fraud is roughly 11 per step in every split while volume per step falls, so **base rates differ strongly between splits** (the replay pool is the most inflated, 2.07%) | Every metric states its split's base rate; precision and PR-AUC are not comparable across splits. |
| G7 | 16 flagged rows in total; R1 on train: TP 3, FP 0, FN 3,630 | R1 is expected to be near-useless as a detector (documented rule and observed behaviour do not match). Report it as is. |
| S1-09 (6 Nov 2026, `notebooks/02_features_and_parity.ipynb`, two runs) | F1 to F8 all PASS: primed replay features equal batch features exactly (max abs diff `0.0`, 133,794 rows); prefix property holds; trusted path equals validated path; cache reads back identical; the cold-start control differs on 55,474 rows. Features hash `5f102f58ba3618731f95a07f6834a068e618736a9f274e26ef52156ca83adea9` in both runs. | Real-data parity verified; schema `1.0.0` subsequently frozen. Details and caveats: section 6.2. |

**Freezing at 1.0.0 (done 6 Dec 2026; steps kept as the record).** The move from `0.2.0` to `1.0.0` changes **no feature output**, so it is a declared promotion ("parity verified on real data"), not a MAJOR/MINOR/PATCH change under the rules above. The proof is the hash: the `1.0.0` run must reproduce `5f102f58ba3618731f95a07f6834a068e618736a9f274e26ef52156ca83adea9` exactly. If it does not, something other than the label changed; stop and find it.

The promotion from `0.2.0` to `1.0.0` changed no feature output. It records the completed real-data parity verification, rather than a change to feature formulas.

The S1-09 parity result was reproduced in two runs:

- Replay rows: 133,794.
- Maximum absolute difference between primed replay and batch features: `0.0`.
- Feature arrays: bitwise equal.
- Features hash: `5f102f58ba3618731f95a07f6834a068e618736a9f274e26ef52156ca83adea9`.

The implementation and runtime now use schema `1.0.0`:

1. `shared/features/core.py` declares `FEATURE_SCHEMA_VERSION = "1.0.0"`.
2. The model artifact and inference-service expect schema `1.0.0`.
3. Core-api model registration uses schema `1.0.0`.
4. The recorded S1-09 result and current API contract use schema `1.0.0`.

The model loader checks schema compatibility at inference time. A schema mismatch is rejected rather than silently scored.

The historical `0.2.0` references below remain valid when describing the intermediate 12-feature schema created after G2. They are not the current schema version.

Any future change to `FEATURE_NAMES`, a feature formula, `window_steps`, or `ratio_clip` requires a deliberate schema-version change and a compatible model artifact. Do not modify the frozen schema casually.

## 10. Decisions

**Resolved (2 Nov 2026):**
1. **D3, scope gate:** only `TRANSFER` and `CASH_OUT` are scored. Confirmed with the locked scope statement.
2. **Rule baselines:** `isFlaggedFraud` (R1) and the drain rules (R2, R3) are rows in the comparison table (section 6.1).
3. **Claim wording, locked:** the platform is demonstrated on the account-takeover transfer-then-cash-out pattern using synthetic PaySim data. Applicability to Nepali mobile-banking and wallet traffic is future work and needs a real Nepali dataset and a model trained on it (goes in README 11.1 and section 10).

**Resolved (5 Nov 2026), after the EDA run:**
4. **G2 failed:** features 11 to 14 dropped (schema 0.2.0, 12 features). The rule was pre-registered, so this is a finding, not a patch.
5. **Detection-scope wording changed (approved by Bibek):** the system "detects fraud transactions of type TRANSFER and CASH_OUT as labelled by PaySim, which simulates account-takeover fund-draining; the two legs are not linked at the account level in the dataset (EDA gate G2), so the features do not model the chain." README abstract, objective 2 and section 10 updated to match.
6. **Base rates differ per split** (G6). Every reported metric states the prevalence of the split it was computed on.

**Resolved (6 Nov 2026), after the S1-09 run:**
7. **Parity on real data holds.** Primed replay features equal the batch features exactly (section 6.2); the result reproduced in a second run (same hash). Frozen afterwards, see section 9.
8. **Memory and speed measured** (section 6.2). The first-1M memory figure is not usable; the full-pass figures are.

**Resolved (9 Dec 2026), after the S1-11 full run (`notebooks/03_baseline_models.ipynb`; results in `docs/results/baseline_metrics.md`):**
9. **Distribution of the two stateful features on the train split** (1,938,484 scored rows, 3,633 fraud; train only, labels used descriptively):

| dest_inbound_transfer_count_24h | rows | share of rows | fraud | fraud rate |
|---|---|---|---|---|
| 0 | 1,542,008 | 0.79547 | 3,419 | 0.00222 |
| 1 | 285,392 | 0.14722 | 152 | 0.00053 |
| 2 | 66,134 | 0.03412 | 38 | 0.00057 |
| 3-4 | 33,089 | 0.01707 | 17 | 0.00051 |
| 5-9 | 10,525 | 0.00543 | 7 | 0.00067 |
| 10+ | 1,336 | 0.00069 | 0 | 0.00000 |

| dest_has_prior_inbound_transfer | rows | share of rows | fraud | fraud rate |
|---|---|---|---|---|
| 0 | 1,048,045 | 0.54065 | 3,070 | 0.00293 |
| 1 | 890,439 | 0.45935 | 563 | 0.00063 |

   Reading: 94.1% of train frauds (3,419 of 3,633) have a count of 0, against 79.5% of all scored rows, and 20.5% of scored rows have a non-zero count. The feature behaves as "the recipient is new", not as a fan-in (mule recipient) signal: the fraud rate is lower at every count of 1 or more, and none of the 1,336 rows with a count of 10 or more is fraud.
10. **Ablation result.** With the two stateful features removed, test PR-AUC is unchanged within the bootstrap intervals for all three models (all12 minus no_stateful: Logistic Regression -0.0001, Random Forest -0.0000, XGBoost -0.0000). Every cell is at or near the PR-AUC ceiling, so this is no evidence of benefit, not evidence of no benefit. The schema stays at `1.0.0`.
11. **`PROJECT_CONTEXT.md` wording** on why the replay pool is separate from Test is reconciled (checked by reading the file on 9 Dec 2026: it now says both pipelines use the same shared function and that primed replay features equal the batch features exactly).

**Current status (16 Dec 2026):**
- The Redis-backed `RedisStore`, replay-priming script, and real Redis memory measurement are implemented. The paced Flow A run and its operational caveats are recorded in `docs/flow_a_latency_run.md`; the replay-pool model evaluation is in `docs/results/replay_evaluation_xgb-0001.md`.
- The current deployed contract remains feature schema `1.0.0` with `xgb-0001`. No feature/schema change is proposed. The replay evaluation is separate from the test split and does not establish performance on real Nepalese transactions.
- NEPSE/Flow B work is on hold at the project owner's direction; it is not part of this feature-schema status or current completion verification.

## Sources

- PaySim column descriptions (step = 1 hour, 744 steps, `isFlaggedFraud` rule, merchant note): [Medium, "Financial datasets for fraud detection"](https://medium.com/@lukewago/financial-datasets-for-fraud-detection-af20be29ffbc), a secondary reproduction of the Kaggle description.
- Distinct `nameOrig` count (6,353,307), fraud only on `TRANSFER`/`CASH_OUT`, no merchant recipients in those types: [Logistic regression on payment data (notebook)](https://sebastian-qr.github.io/Logistic_regression_creditcardpayments.html). Third-party, single source: gates G1, G4 and G6 exist to confirm it.
- Dataset: [PaySim on Kaggle](https://www.kaggle.com/datasets/ealaxi/paysim1). FIU-Nepal red flags: as recorded in README sections 2 and 3.

---

## Appendix A — `shared/features/core.py`

```python
"""shared/features/core.py - the ONE feature function (docs/FEATURE_SPEC.md).

Imported identically by the training notebooks, the Flow A fraud consumer and
core-api's Flow C batch path. Nobody re-implements any of this.

Structural leakage guard: compute_features() is read-only and sees only state
built from EARLIER events; update_dest_state() runs AFTER scoring. The event
model has no label field, so isFraud cannot reach the features.

Schema 0.2.0: the origin-side "inbound transfer" features were dropped after EDA
gate G2 (no fraud cash-out follows an inbound transfer to the same account in the
training split). State is now read for the RECIPIENT only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

FEATURE_SCHEMA_VERSION = "1.0.0"  # frozen after the real-data parity run (S1-09)


@dataclass(frozen=True)
class FeatureConfig:
    window_steps: int = 24  # PaySim: 1 step = 1 hour, so 24 steps = one day
    ratio_clip: float = 10.0  # upper bound for ratio features (linear-model stability)


CONFIG = FeatureConfig()

# Scope: PaySim's fraud label appears only on these two types. Only these are scored.
SCORED_TYPES = frozenset({"TRANSFER", "CASH_OUT"})

FEATURE_NAMES: tuple[str, ...] = (
    # stateless, from the current row
    "type_is_transfer",
    "log_amount",
    "log_orig_balance_before",
    "amount_to_orig_balance",
    "orig_balance_zero",
    "orig_drained",
    # balance-consistency group (simulator-artefact risk, ablation required)
    "orig_balance_error",
    "dest_balance_error",
    "dest_old_balance_zero",
    "dest_new_balance_zero",
    # stateful, recipient side
    "dest_inbound_transfer_count_24h",
    "dest_has_prior_inbound_transfer",
)

BALANCE_CONSISTENCY_GROUP = (
    "orig_balance_error",
    "dest_balance_error",
    "dest_old_balance_zero",
    "dest_new_balance_zero",
)

PAYSIM_COLUMN_MAP = {
    "step": "step",
    "type": "type",
    "amount": "amount",
    "nameOrig": "name_orig",
    "oldbalanceOrg": "oldbalance_org",
    "newbalanceOrig": "newbalance_orig",
    "nameDest": "name_dest",
    "oldbalanceDest": "oldbalance_dest",
    "newbalanceDest": "newbalance_dest",
}  # isFraud and isFlaggedFraud are deliberately absent


class TransactionEvent(BaseModel):
    """One transaction as the feature function sees it. No label field, by design."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    step: int = Field(ge=0)
    type: Literal["CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER"]
    amount: float = Field(ge=0, allow_inf_nan=False)
    name_orig: str = Field(min_length=1)
    oldbalance_org: float = Field(allow_inf_nan=False)
    newbalance_orig: float = Field(allow_inf_nan=False)
    name_dest: str = Field(min_length=1)
    oldbalance_dest: float = Field(allow_inf_nan=False)
    newbalance_dest: float = Field(allow_inf_nan=False)


@dataclass(frozen=True)
class AccountState:
    """Per-account memory: TRANSFER credits received inside the window + a lifetime count."""

    inbound: tuple[tuple[int, float], ...] = ()  # (step, amount), oldest first
    inbound_total: int = 0  # lifetime count of inbound TRANSFERs, never pruned


EMPTY_STATE = AccountState()


class StateStore(Protocol):
    def get(self, name: str) -> AccountState: ...  # EMPTY_STATE if unknown; must not create
    def put(self, name: str, state: AccountState) -> None: ...


class DictStore:
    """In-memory store: training, tests, Flow C."""

    def __init__(self) -> None:
        self.data: dict[str, AccountState] = {}

    def get(self, name: str) -> AccountState:
        return self.data.get(name, EMPTY_STATE)

    def put(self, name: str, state: AccountState) -> None:
        self.data[name] = state


def _log1p_nonneg(x: float) -> float:
    return math.log1p(max(x, 0.0))


def _signed_log1p(x: float) -> float:
    return math.copysign(math.log1p(abs(x)), x)


def _in_window(state: AccountState, step: int, window: int) -> list[tuple[int, float]]:
    return [(s, a) for s, a in state.inbound if step - s < window]


def compute_features(
    e: TransactionEvent,
    dest: AccountState,
    cfg: FeatureConfig = CONFIG,
) -> dict[str, float]:
    """Read-only. `dest` is the RECIPIENT's state BEFORE this event. Scored types only."""
    if e.type not in SCORED_TYPES:
        raise ValueError(f"type {e.type!r} is out of detection scope; do not score it")

    d_count = len(_in_window(dest, e.step, cfg.window_steps))

    def ratio(num: float, den: float) -> float:
        return min(num / den, cfg.ratio_clip) if den > 0 else 0.0

    values = {
        "type_is_transfer": 1.0 if e.type == "TRANSFER" else 0.0,
        "log_amount": _log1p_nonneg(e.amount),
        "log_orig_balance_before": _log1p_nonneg(e.oldbalance_org),
        "amount_to_orig_balance": ratio(e.amount, e.oldbalance_org),
        "orig_balance_zero": 1.0 if e.oldbalance_org == 0 else 0.0,
        "orig_drained": 1.0 if (e.oldbalance_org > 0 and e.newbalance_orig == 0) else 0.0,
        "orig_balance_error": _signed_log1p(e.oldbalance_org - e.amount - e.newbalance_orig),
        "dest_balance_error": _signed_log1p(e.oldbalance_dest + e.amount - e.newbalance_dest),
        "dest_old_balance_zero": 1.0 if e.oldbalance_dest == 0 else 0.0,
        "dest_new_balance_zero": 1.0 if e.newbalance_dest == 0 else 0.0,
        "dest_inbound_transfer_count_24h": float(d_count),
        "dest_has_prior_inbound_transfer": 1.0 if dest.inbound_total > 0 else 0.0,
    }
    return {name: values[name] for name in FEATURE_NAMES}  # fixed order


def update_dest_state(
    e: TransactionEvent, dest: AccountState, cfg: FeatureConfig = CONFIG
) -> AccountState:
    """State AFTER the event. Only a TRANSFER changes anything (credit to the recipient)."""
    if e.type != "TRANSFER":
        return dest
    kept = tuple((s, a) for s, a in dest.inbound if e.step - s < cfg.window_steps)
    return AccountState(inbound=kept + ((e.step, e.amount),), inbound_total=dest.inbound_total + 1)


def process_event(
    e: TransactionEvent, store: StateStore, cfg: FeatureConfig = CONFIG
) -> dict[str, float] | None:
    """Score-then-update. Returns features for scored types, else None.

    Used verbatim by the training pass and Flow C. The Flow A worker calls
    compute_features() and update_dest_state() separately (see FEATURE_SPEC section 5).
    """
    dest = store.get(e.name_dest)  # read BEFORE the update, so a transfer never sees its own credit
    features = compute_features(e, dest, cfg) if e.type in SCORED_TYPES else None
    new_dest = update_dest_state(e, dest, cfg)
    if new_dest is not dest:
        store.put(e.name_dest, new_dest)
    return features
```

## Appendix B — `shared/features/batch.py`

```python
"""shared/features/batch.py - sequential driver for training and Flow C.

Runs the same process_event() the streaming consumer runs, in row order.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .core import (
    CONFIG,
    FEATURE_NAMES,
    PAYSIM_COLUMN_MAP,
    DictStore,
    FeatureConfig,
    StateStore,
    TransactionEvent,
    process_event,
)

if TYPE_CHECKING:
    import pandas as pd


def build_feature_table(
    df: "pd.DataFrame",
    store: StateStore | None = None,
    cfg: FeatureConfig = CONFIG,
    validate: bool = True,
) -> tuple["pd.DataFrame", StateStore]:
    """Features for every scored row of `df`, in ONE chronological pass.

    `df` must hold the PaySim columns in PAYSIM_COLUMN_MAP, in processing order
    (the original CSV order, `step` non-decreasing). Returns a frame indexed by
    the original row index (scored rows only) and the final store, so the ETL can
    snapshot state at the replay-pool boundary.

    validate=False builds events with model_construct (trusted Parquet path only);
    stream, API and upload ingress always validate.
    """
    import pandas as pd  # local import: core.py stays pandas-free for the workers

    missing = [c for c in PAYSIM_COLUMN_MAP if c not in df.columns]
    if missing:
        raise ValueError(f"missing PaySim columns: {missing}")
    if not df["step"].is_monotonic_increasing:  # non-decreasing
        raise ValueError("rows must be in chronological order (step non-decreasing)")

    store = store if store is not None else DictStore()
    make = TransactionEvent if validate else TransactionEvent.model_construct
    src = list(PAYSIM_COLUMN_MAP)
    dst = [PAYSIM_COLUMN_MAP[c] for c in src]

    index: list = []
    rows: list[list[float]] = []
    for idx, *vals in df[src].itertuples(name=None):
        event = make(**dict(zip(dst, vals)))
        feats = process_event(event, store, cfg)
        if feats is not None:
            index.append(idx)
            rows.append(list(feats.values()))
    return pd.DataFrame(rows, index=pd.Index(index), columns=list(FEATURE_NAMES)), store
```

`shared/features/__init__.py` re-exports the names used in section 5. The tests are in `tests/test_features.py` (included in the code bundle).
