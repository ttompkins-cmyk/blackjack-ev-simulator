# Blackjack EV Simulator

A browser-based Streamlit Monte Carlo simulator for blackjack rules, card counting, betting spreads, and fully editable true-count-dependent playing decisions.

## Included settings

- American hole-card rules with dealer peek
- Single, double, 4, 6, or 8 decks
- H17 / S17
- Double after split (DAS)
- Double restrictions: any first two cards, 9–11 only, or 10–11 only
- Maximum of 2, 3, or 4 hands from each original hand
- Resplit aces (RSA)
- Original-bet-only (DBJ/OBO) setting retained in the rules interface
- Late surrender
- Blackjack payout (3:2 or 6:5)
- The number of cards remaining when the cut card triggers a shuffle
- Number of simultaneous player spots and table rounds per hour
- Editable rank-by-rank count tags (Hi-Lo preloaded)
- Bet multipliers for each integer true count from -10 to +10
- Separate complete hard-total, soft-total, and pair charts for each true-count bucket from -10 to +10
- EV/hour, EV/round, total action, return on action, sample confidence interval, risk estimates, and profit by true count

## Run locally

1. Install Python 3.10 or newer.
2. Open a terminal in this folder.
3. Install packages:

   ```bash
   pip install -r requirements.txt
   ```

4. Start the app:

   ```bash
   streamlit run app.py
   ```

5. Open the local URL printed by Streamlit.

## Deploy to Streamlit Community Cloud (browser access)

You only need your GitHub account and a Streamlit Community Cloud sign-in using that GitHub account.

1. Sign in to GitHub and create a new repository. A name such as `blackjack-ev-simulator` works. Public is the simplest option for the free Streamlit deployment path.
2. Open the new repository and choose **Add file → Upload files**.
3. Upload these four files from this project: `app.py`, `blackjack_engine.py`, `requirements.txt`, and `README.md`.
4. Commit the upload to the repository's `main` branch.
5. Open [Streamlit Community Cloud](https://share.streamlit.io/) and sign in with GitHub.
6. Choose **Create app** (or **New app**), select your `blackjack-ev-simulator` repository, the `main` branch, and `app.py` as the main file path.
7. Click **Deploy**. Streamlit installs the listed packages and gives you a browser URL for the simulator.
8. Save that URL. You can reopen the simulator from any browser; changes to the code in GitHub are redeployed automatically.

## Model definitions and limitations

- The wager is selected from the true count before the first card of a round is dealt.
- Player decisions use the current true count at each decision point, so hits and split cards can change the count used for later decisions in the same round.
- Hi-Lo default: 2–6 = +1; 7–9 = 0; 10/J/Q/K/A = -1.
- True count is divided by estimated decks remaining, truncated toward zero, and clamped to the -10 through +10 chart range.
- The initial basic-strategy chart is a conventional common shoe-game baseline. Exact optimal basic strategy can vary by deck count and table rules. The full chart is editable so you can enter the exact chart you want to test.
- A zero betting multiplier still deals and plays a zero-wager hand as a shoe-consumption proxy. It is not a fully modeled wonging-out/table-population simulation.
- In American hole-card games with a dealer peek before player decisions, a dealer blackjack is resolved before the player can double or split. Consequently the DBJ/OBO toggle has no practical effect in this specific game flow. It is retained as a requested setting for future no-peek variants.
- The dealer hole card is counted only when exposed. If every player hand busts or surrenders, the dealer does not need to expose the hole card or draw.
- Insurance, side bets, team play, back-counting with a configurable number of other players, and exact casino-specific dealing procedures are not modeled.
- Risk-of-loss figures use a normal approximation to simulated round variance. They are estimates, not guarantees; shoe-level dependence and non-normal tails are not fully captured.
- This is an educational/research simulation, not a certified casino-grade engine. Validate important settings and results against a trusted independent blackjack calculator before relying on them.
