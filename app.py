from __future__ import annotations

import copy
import pandas as pd
import streamlit as st
import altair as alt

from blackjack_engine import (
    ACTIONS, ALL_ROWS, HARD_ROWS, SOFT_ROWS, PAIR_ROWS, UPCARDS, RANKS,
    Rules, SimConfig, basic_strategy_table, default_count_tags, run_simulation,
)

st.set_page_config(page_title="Blackjack EV Simulator", page_icon="🂡", layout="wide")
st.title("Blackjack Expected Value Simulator")
st.caption("Monte Carlo blackjack simulator · American hole-card rules · Hi-Lo default")

# --------------------------- Sidebar: casino/rate settings --------------------
with st.sidebar:
    st.header("Simulation")
    rounds = st.select_slider(
        "Rounds to simulate",
        options=[1_000, 5_000, 10_000, 25_000, 50_000, 100_000, 250_000, 500_000],
        value=10_000,
        format_func=lambda x: f"{x:,}",
    )
    seed = st.number_input("Random seed", min_value=0, max_value=2_147_483_647, value=12345, step=1)
    unit_bet = st.number_input("Base betting unit ($)", min_value=0.01, value=10.0, step=1.0)
    rounds_per_hour = st.number_input(
        "Table rounds per hour", min_value=1, max_value=300, value=100,
        help="One round is one deal to all of your selected spots. Splits create extra hands within that round.",
    )
    hands_at_once = st.number_input("Your hands played simultaneously", min_value=1, max_value=7, value=1)

    st.divider()
    st.header("Casino rules")
    decks_label = st.selectbox("Decks", ["Single Deck", "Double Deck", "4 Decks", "6 Decks", "8 Decks"], index=3)
    decks = {"Single Deck": 1, "Double Deck": 2, "4 Decks": 4, "6 Decks": 6, "8 Decks": 8}[decks_label]
    h17 = st.selectbox("Dealer on soft 17", ["Hits (H17)", "Stands (S17)"], index=0) == "Hits (H17)"
    das = st.selectbox("Double after split (DAS)", ["Yes", "No"], index=0) == "Yes"
    double_rule = st.selectbox("When can you double?", ["Any First Two Cards", "9-11 Only", "10-11 Only"], index=0)
    max_hands = st.selectbox("Maximum hands from one original hand", [2, 3, 4], index=2)
    rsa = st.selectbox("Resplit aces (RSA)", ["No", "Yes"], index=0) == "Yes"
    dbj_original_only = st.selectbox(
        "Dealer blackjack: lose original bet only? (DBJ/OBO)", ["Yes", "No"], index=0
    ) == "Yes"
    surrender = st.selectbox("Late surrender (LS)", ["Yes", "No"], index=0) == "Yes"
    total_shoe_cards = decks * 52
    default_cards_remaining = max(10, int(total_shoe_cards * 0.25))
    cards_remaining_at_shuffle = st.number_input(
        "Cards remaining when dealer calls for a shuffle",
        min_value=10,
        max_value=total_shoe_cards - 20,
        value=min(total_shoe_cards - 20, default_cards_remaining),
        step=1,
        key=f"cards_remaining_at_shuffle_{decks}",
        help="The cut card is reached after approximately this many cards have been dealt. The current round is completed before the next shuffle.",
    )
    penetration_pct = 100.0 * (total_shoe_cards - int(cards_remaining_at_shuffle)) / total_shoe_cards
    blackjack_payout_label = st.selectbox("Blackjack payout", ["3:2", "6:5"], index=0)

rules = Rules(
    decks=decks,
    h17=h17,
    das=das,
    double_rule=double_rule,
    max_hands=max_hands,
    rsa=rsa,
    dbj_original_only=dbj_original_only,
    surrender=surrender,
    blackjack_pay=1.5 if blackjack_payout_label == "3:2" else 1.2,
    penetration=penetration_pct / 100.0,
    hands_at_once=int(hands_at_once),
    rounds_per_hour=int(rounds_per_hour),
)

# --------------------------- Session-state defaults --------------------------
def clone_chart(chart):
    return {row: dict(values) for row, values in chart.items()}

if "count_tags" not in st.session_state:
    st.session_state.count_tags = default_count_tags()
if "count_editor_version" not in st.session_state:
    st.session_state.count_editor_version = 0
if "bet_spread" not in st.session_state:
    st.session_state.bet_spread = {tc: (1.0 if tc <= 0 else float(min(8, tc + 1))) for tc in range(-10, 11)}
if "strategy_charts" not in st.session_state:
    initial_chart = basic_strategy_table(h17, das, double_rule, surrender, decks)
    st.session_state.strategy_charts = {tc: clone_chart(initial_chart) for tc in range(-10, 11)}
if "strategy_editor_version" not in st.session_state:
    st.session_state.strategy_editor_version = 0

# Ensure the session has all rows/count buckets if app version changes.
for tc in range(-10, 11):
    st.session_state.strategy_charts.setdefault(tc, clone_chart(basic_strategy_table(h17, das, double_rule, surrender, decks)))

# --------------------------- Main tabs ----------------------------------------
tab_bets, tab_count, tab_play, tab_run = st.tabs([
    "Betting strategy", "Counting system", "Playing strategy", "Run simulation"
])

with tab_bets:
    st.subheader("Betting spread by true count")
    st.write("Enter the wager as a multiple of your base betting unit for each true-count bucket.")
    bet_frame = pd.DataFrame({
        "True count": list(range(-10, 11)),
        "Bet (units)": [st.session_state.bet_spread[tc] for tc in range(-10, 11)],
    })
    edited_bets = st.data_editor(
        bet_frame,
        hide_index=True,
        use_container_width=True,
        key="bet_spread_editor",
        column_config={
            "True count": st.column_config.NumberColumn(disabled=True),
            "Bet (units)": st.column_config.NumberColumn(min_value=0.0, max_value=100.0, step=0.5),
        },
    )
    st.session_state.bet_spread = {
        int(row["True count"]): float(row["Bet (units)"])
        for _, row in edited_bets.iterrows()
    }
    st.caption("Example: 2.0 means two times your base unit. A zero-unit bet deals a zero-wager hand to keep the shoe moving; it is an approximation of sitting out while other table cards are dealt.")

with tab_count:
    st.subheader("Customize your card-counting system")
    st.write("Hi-Lo is preloaded. Edit any rank to test another balanced or unbalanced count.")
    tags_frame = pd.DataFrame({
        "Rank": RANKS,
        "Count tag": [st.session_state.count_tags[rank] for rank in RANKS],
    })
    edited_tags = st.data_editor(
        tags_frame,
        hide_index=True,
        use_container_width=True,
        key=f"count_tags_editor_v{st.session_state.count_editor_version}",
        column_config={
            "Rank": st.column_config.TextColumn(disabled=True),
            "Count tag": st.column_config.NumberColumn(min_value=-5, max_value=5, step=1),
        },
    )
    st.session_state.count_tags = {
        str(row["Rank"]): int(row["Count tag"])
        for _, row in edited_tags.iterrows()
    }
    if st.button("Reset counting values to Hi-Lo"):
        st.session_state.count_tags = default_count_tags()
        st.session_state.count_editor_version += 1
        st.rerun()
    st.info("Running count updates when a card is exposed. The dealer's hole card is not counted until it is revealed. True count is truncated toward zero and capped at -10/+10 for lookups.")

with tab_play:
    st.subheader("Full playing-decision chart")
    st.write("Each true-count bucket has its own editable chart. The chart is consulted again before every player action, so a hit can change the true count and the next decision. If you change casino rules, use the reset button below to regenerate the basic-strategy baseline for the new rules.")
    selected_tc = st.selectbox("Edit decisions at true count", list(range(-10, 11)), index=10, format_func=lambda x: f"TC {x:+d}")
    selected_chart = st.session_state.strategy_charts[selected_tc]

    hard_tab, soft_tab, pair_tab = st.tabs(["Hard totals", "Soft totals", "Pairs"])
    for editor_tab, row_list, group_name, display_names in [
        (hard_tab, HARD_ROWS, "hard", {r: r.replace("H", "Hard ") for r in HARD_ROWS}),
        (soft_tab, SOFT_ROWS, "soft", {r: r.replace("S", "Soft ") for r in SOFT_ROWS}),
        (pair_tab, PAIR_ROWS, "pairs", {r: ("Pair " + r[1:] + "s") for r in PAIR_ROWS}),
    ]:
        with editor_tab:
            frame = pd.DataFrame([
                {"Player hand": display_names[row], **selected_chart[row]}
                for row in row_list
            ])
            edited = st.data_editor(
                frame,
                key=f"playing_chart_v{st.session_state.strategy_editor_version}_tc_{selected_tc}_{group_name}",
                hide_index=True,
                use_container_width=True,
                column_config={
                    "Player hand": st.column_config.TextColumn(disabled=True),
                    **{
                        up: st.column_config.SelectboxColumn(
                            options=ACTIONS,
                            help="H hit · S stand · D double otherwise hit · Ds double otherwise stand · P split · R surrender otherwise hit · Rs surrender otherwise stand",
                        )
                        for up in UPCARDS
                    },
                },
            )
            for _, row in edited.iterrows():
                internal_row = next(key for key, name in display_names.items() if name == row["Player hand"])
                selected_chart[internal_row] = {up: str(row[up]) for up in UPCARDS}
    st.session_state.strategy_charts[selected_tc] = selected_chart

    left, right, third = st.columns(3)
    if left.button("Reset all charts to basic strategy", use_container_width=True):
        baseline = basic_strategy_table(h17, das, double_rule, surrender, decks)
        st.session_state.strategy_charts = {tc: clone_chart(baseline) for tc in range(-10, 11)}
        st.session_state.strategy_editor_version += 1
        st.rerun()
    if right.button("Copy this chart to all true counts", use_container_width=True):
        st.session_state.strategy_charts = {tc: clone_chart(selected_chart) for tc in range(-10, 11)}
        st.session_state.strategy_editor_version += 1
        st.rerun()
    if third.button("Restore this count to basic strategy", use_container_width=True):
        baseline = basic_strategy_table(h17, das, double_rule, surrender, decks)
        st.session_state.strategy_charts[selected_tc] = clone_chart(baseline)
        st.session_state.strategy_editor_version += 1
        st.rerun()

    st.caption("Action fallbacks: D = hit if doubling is unavailable; Ds = stand if doubling is unavailable; R = hit if surrender is unavailable; Rs = stand if surrender is unavailable. Splitting and doubling are still constrained by the selected casino rules.")

with tab_run:
    st.subheader("Run Monte Carlo simulation")
    st.write("The simulator runs one continuous shoe, shuffles at the selected penetration, tracks exposed cards, and uses the count-specific chart for each decision.")
    st.caption("American hole-card with dealer peek is fixed. With a peek before player actions, dealer blackjack is resolved before any doubles or splits, so the DBJ/OBO selection has no practical effect in this game mode.")
    if st.button("Run simulation", type="primary", use_container_width=True):
        count_charts = {
            tc: clone_chart(st.session_state.strategy_charts[tc])
            for tc in range(-10, 11)
        }
        config = SimConfig(
            rounds=int(rounds),
            unit_bet=float(unit_bet),
            bet_spread={int(k): float(v) for k, v in st.session_state.bet_spread.items()},
            count_tags={str(k): int(v) for k, v in st.session_state.count_tags.items()},
            strategy=count_charts,
            seed=int(seed),
        )
        try:
            with st.spinner(f"Simulating {rounds:,} rounds..."):
                result = run_simulation(rules, config)
            st.session_state.last_result = result
            st.session_state.last_result_settings = {
                "rounds": int(rounds), "decks": decks, "penetration": penetration_pct,
                "h17": h17, "das": das, "double_rule": double_rule,
                "hands_at_once": int(hands_at_once), "rounds_per_hour": int(rounds_per_hour),
            }
        except Exception as exc:
            st.error(f"Simulation failed: {exc}")

    if "last_result" in st.session_state:
        r = st.session_state.last_result
        st.divider()
        st.subheader("Simulation results")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Expected profit / hour", f"${r['ev_per_hour']:,.2f}")
        col2.metric("Expected profit / round", f"${r['ev_per_round']:,.3f}")
        col3.metric("Expected profit / player spot", f"${r['ev_per_player_spot']:,.3f}")
        col4.metric("Return on total action", f"{r['return_on_action'] * 100:,.3f}%")

        col5, col6, col7, col8 = st.columns(4)
        col5.metric("Total simulated profit", f"${r['total_profit']:,.2f}")
        col6.metric("Hourly profit standard deviation", f"${r['hourly_sd']:,.2f}")
        col7.metric("Rounds simulated", f"{r['rounds']:,}")
        col8.metric("Shuffles", f"{r['shuffles']:,}")

        st.caption(
            f"Approximate 95% Monte Carlo confidence interval for EV/hour: "
            f"${r['ev_hour_ci_low']:,.2f} to ${r['ev_hour_ci_high']:,.2f}. "
            "This interval measures simulation sampling error, not uncertainty in the model assumptions."
        )

        st.subheader("Estimated chance of finishing down")
        risk_frame = pd.DataFrame([
            {"Time played": f"{hours} hour(s)", "Approx. probability of net loss": f"{prob * 100:.2f}%"}
            for hours, prob in r["loss_probability_by_hours"].items()
        ])
        st.dataframe(risk_frame, hide_index=True, use_container_width=True)
        st.caption("Risk estimates use a normal approximation based on simulated round variance. Shoe-level dependence and non-normal tails mean these are estimates, not guarantees.")

        st.subheader("Profit contribution by true count")
        count_rows = []
        for tc in range(-10, 11):
            n = r["rounds_by_tc"].get(tc, 0)
            count_rows.append({
                "True count": f"{tc:+d}",
                "Rounds": n,
                "Profit ($)": r["profit_by_tc"].get(tc, 0.0),
                "Action ($)": r["wager_by_tc"].get(tc, 0.0),
                "Profit / round ($)": r["profit_by_tc"].get(tc, 0.0) / n if n else 0.0,
            })
        count_frame = pd.DataFrame(count_rows)
        st.dataframe(count_frame, hide_index=True, use_container_width=True)
        chart = alt.Chart(count_frame).mark_bar().encode(
            x=alt.X("True count:O", sort=[f"{tc:+d}" for tc in range(-10, 11)], title="Initial true count when wager placed"),
            y=alt.Y("Profit ($):Q", title="Net profit ($)"),
            tooltip=["True count", "Rounds", "Profit ($)", "Action ($)"],
        ).properties(height=320)
        st.altair_chart(chart, use_container_width=True)

        st.subheader("Hand outcomes")
        outcomes = r["wins"] + r["losses"] + r["pushes"]
        oc1, oc2, oc3 = st.columns(3)
        oc1.metric("Winning hands", f"{r['wins']:,}")
        oc2.metric("Losing hands", f"{r['losses']:,}")
        oc3.metric("Pushes", f"{r['pushes']:,}")
        st.caption(f"Resolved hand outcomes: {outcomes:,}. Split hands count as separate outcomes; rounds are the initial deals across all selected spots.")

st.divider()
st.caption("Research-use simulator. Results depend on model assumptions, strategy accuracy, shuffle penetration, table speed, and finite simulation size. Review the chart and validate edge cases before relying on an EV estimate.")
