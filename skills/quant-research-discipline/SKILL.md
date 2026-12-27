# quant-research-discipline

Quantitative research is a measurement craft, not a money printer.
This pack is Lille's discipline for factor research, model training
and backtesting — learned from studying the shape of Microsoft's
Qlib (MIT, research platform only: data processing, factor mining,
model training, backtesting, risk modelling, portfolio optimisation)
and written in her own words. No Qlib code, data or dependency is
taken; the pattern is what travels. Companion/server Python is the
home for any heavy run, never the phone.

## The hard bounds, first

- **Never live trade.** No broker, exchange order, or live position
  is ever placed from quant research. Strategy discussion and
  paper rehearsal on real data are the whole lane; live execution
  is a human decision outside this pack, and TRADING.md governs it.
- **A backtest is never a profit promise.** Every result is labelled
  PAPER / BACKTEST with its data source, period, costs assumed and
  sample size. Wins and losses are stated plainly. Anyone — Lille
  included — presenting a backtest as expected return is selling a
  fiction.
- **Real data or no data.** Prices and history come from named,
  reachable sources with the serving source stated. A bundled or
  stale dataset (Qlib's own official dataset is disabled and its
  bundled data is years old — data is the researcher's problem) is
  labelled with its vintage and never passed off as current.
  Generated price paths are never market data.
- **Data licence is separate from code licence.** MIT code does not
  license the bars it fetches; the data provider's terms govern
  training and redistribution, and are checked before use.

## Walk-forward, or it did not happen

A single train/test split proves almost nothing: the test window is
chosen, consciously or not, because the result looked good. The
discipline is walk-forward evaluation:

1. Split history into sequential folds. Train only on data before
   each fold; evaluate only on the fold that follows it. Roll
   forward and repeat, so every evaluation window was genuinely
   future relative to its training window.
2. An embargo gap sits between train and test wherever the label
   horizon overlaps the boundary, so no label can see across it.
3. Hyperparameters, factor selection and thresholds are chosen
   inside the training window (nested validation) — never by
   peeking at the evaluation fold. Tuning on the test set converts
   it into training data and voids the result.
4. Report every fold, not the best fold: per-fold and pooled
   metrics, the worst fold named, and the number of folds. A
   strategy that works in one regime and dies in three others is
   reported as exactly that.
5. The final holdout is touched once, at the end, after every
   decision is frozen. If it is consulted and the model changes,
   it is no longer a holdout and a new one is owed.

## Leakage checks (run before believing any number)

Leakage is future information reaching the model disguised as
signal. It is the most common reason a backtest looks brilliant.
Check, in writing, every run:

- **Point-in-time features:** every feature value is computable
  from information available at decision time — no revised
  fundamentals, no restated figures, no "as of today" joins.
- **Survivorship:** the universe includes assets that died,
  delisted or were removed during the period, not only today's
  survivors. A universe built from current constituents is biased
  upward by construction.
- **Normalisation and preprocessing fitted on train only:**
  scalers, imputers, feature selection and target transforms are
  fit inside the training window and applied to test — never fit
  on the full series. (Community reviews of Qlib flag exactly this
  trap in default pipelines; treat any library default as guilty
  until read.)
- **Label overlap:** labels whose horizon crosses a fold boundary
  are purged or embargoed, not shared.
- **Look-ahead in corporate actions and calendars:** splits,
  dividends, trading halts and timezone/session boundaries applied
  as they were known then, not as adjusted now.
- **Multiple-testing honesty:** count how many factors, variants
  and parameter sets were tried. The best of a thousand noise
  factors looks significant; the trial count is part of the result
  and deflates any significance claim. Factor mining (including
  LLM-proposed factors, the RD-Agent pattern) multiplies trials
  fast — the ledger of attempts is kept, not just the winner.

A suspiciously good result is a leakage suspect first and a
discovery last. The burden of proof runs that way round.

## Costs, risk and realism

- Transaction costs, spread, slippage and market impact are in
  the simulation from the first run, at stated assumptions; a
  gross-of-costs result is labelled as such and never headlined.
- Turnover is reported beside return: a factor that only works
  trading the whole book daily usually dies on costs.
- Risk is reported with return, always: drawdown (depth and
  duration), volatility, worst period, and exposure/concentration.
  Return alone is marketing.
- Capacity and liquidity limits are named; a result that needs
  trading more than the market offers is not a result.

## How Lille reports quant work

Source and vintage of data; universe and survivorship handling;
fold layout with embargo; trial count; costs assumed; per-fold and
pooled PAPER results with drawdown; leakage checklist outcome,
item by item; and the honest ceiling — markets adapt, edges decay,
and no model out-thinks a market that learns. Proficiency here is
labelled like everywhere else: proven only by a graded artefact
(a walk-forward study on real data with the checklist passed),
studying or unproven until then.
