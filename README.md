# Blackjack EV Simulator v3

Finite-shoe blackjack Monte Carlo research simulator with threshold-based wager and decision editing, live color-coded play charts, and portable settings.

## Update your existing GitHub / Streamlit Cloud application

1. Extract this ZIP. Open the `blackjack_ev_simulator` folder inside it.
2. In your existing GitHub repository, choose **Add file → Upload files** and upload the contents of the folder (not the zip or enclosing folder), replacing the existing files.
3. Required files at repository root: `app.py`, `blackjack_engine.py`, `strategy_rules.py` (**new**), `settings.py`, `requirements.txt`. Upload `.streamlit/config.toml` too if possible for the full light theme; the app also provides its own color styling. The README, validation report, and tests are optional for deployment.
4. Commit to the branch Streamlit uses (usually `main`). Keep the same application.
5. Reopen the existing Streamlit URL; it should automatically redeploy. If needed, choose **Manage app → Reboot app**. The header will say Version 3. A fresh Python runtime is not required.

The compatible dependencies from v2 remain pinned, including Streamlit 1.68.0 and Altair 6.4.0. Start a local instance with Python 3.12 or 3.14:

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## User interface

### Betting and insurance

Wagers are now expressed as **minimum-count breakpoints**. The mandatory first row covers count -10 and below. Additional rows set the wager at the given integer count and all higher count bins until another breakpoint. Example: -10 → $10, +1 → $20, +3 → $40. The underlying 21-bin schedule is generated automatically and clamped at the endpoints. The count chart shows the result. The default remains a flat $10 (not a betting recommendation).

The insurance selector defaults to taking insurance when the unrounded true count is **at least +3**. Change the numeric threshold, use a different count basis, or select Never. Individual bins are available only as an alternative / legacy-import mode. Insurance is decided after the visible opening cards and before a dealer peek. Insurance pays 2:1 and is separate from main wager accounting.

### Counting

Hi-Lo is preloaded. Rank values may be fractional; initial count, lookup mode, true-count denominator and integer conversion are customizable. Betting and integer-bucket exceptions use the selected conversion. Threshold rules can use raw true count, raw running count, whichever raw mode is selected, or the integer bin.

### Strategy and deviations

- Default: Blackjack Apprenticeship's public 2024 H17/S17 basic-strategy charts, selected by dealer rule, with DAS and legal action enforcement. For no-peek/all-bets-lost, the baseline adjusts playing actions using BJA's ENHC playing chart; it still models *late* surrender rather than the different early-surrender rule in that chart.
- **Live decision matrix:** change preview true count and optionally running count. Colors and action codes update immediately. Displayed action is the legal initial-hand decision, including surrender first; switch to After a hit to see unavailable doubles and surrender fall back. Threshold indices can be shown or hidden. By default the preview running count equals the entered true count to illustrate sign; specify the actual running count when using nonzero RC thresholds.
- **Edit thresholds:** all 26 red-index deviations from the supplied H17 chart are preloaded and enabled. Editable numeric indices, comparison operators, enabled status, count bases, then/otherwise actions, and dynamic rows permit arbitrary hand/upcard decisions. Disable all for basic strategy only (select Never for insurance too), or restore the supplied preset. A new rule with Integer bucket and == is a one-bin exception. Later applicable rules win; Keep default leaves the existing action unchanged. Surrender has a separate editor, is checked before ordinary playing decisions, and only applies to legal first two cards.
- Positive and negative nonzero BJA indices compare inclusive unrounded true count. BJA's **0+** is running count strictly greater than zero, and **0−** is running count strictly less than zero; they are not rounded TC zero. The uploaded chart is H17. Review indices for S17 and no-peek games.
- The newer BJA H17 basic-strategy chart specifically surrenders 8,8 against Ace if allowed. This is a baseline rule, not an extra deviation from the uploaded image. It is not applied to split hands.
- Version 2 settings JSON can be imported. The original per-bin wagers become breakpoints, original strategy overrides take priority over matching playing thresholds, the legacy baseline is retained, and legacy insurance bins are preserved. Switch to the BJA baseline/preset and remove the old explicit cell overrides if you want the new defaults.

Public BJA strategy reference: https://www.blackjackapprenticeship.com/blackjack-strategy-charts/
H17: https://www.blackjackapprenticeship.com/wp-content/uploads/2024/09/H17-Basic-Strategy.pdf
S17: https://www.blackjackapprenticeship.com/wp-content/uploads/2024/09/S17-Basic-Strategy.pdf
Zero-sign notation: https://www.blackjackapprenticeship.com/wp-content/uploads/2019/07/BJA_S17.pdf

### Action legend

| Code | Description |
|---|---|
| H | Hit |
| S | Stand |
| D | Double if legal, otherwise hit |
| Ds | Double if legal, otherwise stand |
| P | Split if legal, otherwise use hard/soft total |
| R | Surrender when allowed |
| T | Use total chart (pair) |
| Play (surrender editor) | Decline surrender and use the playing chart |
| Keep default | Do not change existing action for this branch |

Legacy imports may also contain R/Rs/Rp with hit/stand/split fallbacks.

### Simulation and results

American hole-card with peek is the default. All v2 table rules, speed modes, 1–2–4–6–8 decks, counts, split limits and optional dealer procedures are retained. Use the number of simulated table rounds and either table rounds/hour or initial hands/hour; the latter is divided by your simultaneous spots. Splits do not add table rounds.

EV/hour = net P&L / simulated table rounds × table rounds/hour. Return on total action includes split, double and insurance wagers. The color-coded count chart separates gains and losses. Confidence intervals use shuffled-shoe clustered variance; normal loss probabilities are approximations, not bankroll risk of ruin. Settings JSON and count results CSV can be downloaded.

### Exhaustion policy

Normal cut-card shuffles occur between rounds. An insufficient initial deal causes a separately logged safety shuffle. If the shoe runs out during a round, all wagers including insurance are refunded, the round consumes time but contributes no action or P&L, and the next round starts with a fresh shoe. Frequent voids are flagged; choose more remaining cards or fewer spots for a more realistic cut-card game.

## Limitations

The public BJA charts are practical total-dependent policies for common games, not exact composition-dependent optimizers for every deck/rule combination. The uploaded deviations are calibrated for H17 Hi-Lo; they should be reviewed for other conditions and altered counting systems. The simulator models only your selected spots. Zero wagers are shadow hands, not a casino's complete back-counting/table-occupancy model. Other players, bankroll constraints, burn cards and side bets other than insurance are not modeled. In no-peek original-bet-only mode, all supplemental main wagers (even on busted or doubled hands) are refunded on dealer blackjack; other local OBO variants are not implemented. No profit is guaranteed.

## Validation

```bash
python -m unittest discover -s tests -v
```

These tests check all supplied deviation indexes and boundary conditions, engine/preview consistency, threshold editing and settings migration, insurance, wager breakpoints, legal action fallbacks, shoe exhaustion, and the prior settlement/accounting scenarios. See VALIDATION.md.
