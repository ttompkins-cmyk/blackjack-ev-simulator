"""Streamlit browser UI for the Blackjack EV Simulator, v2."""
from __future__ import annotations
from copy import deepcopy
from dataclasses import asdict
import math
import pandas as pd
import streamlit as st

from blackjack_engine import (
    RANKS, UPCARDS, COUNTS, HARD_ROWS, SOFT_ROWS, PAIR_ROWS, ALL_ROWS,
    ACTIONS, DOUBLE_RULES, PROCEDURES, ROUNDING, Rules, SimConfig,
    baseline_for, default_count_tags, effective_chart, run_simulation, validate,
)
from settings import dump_settings, load_settings

st.set_page_config(page_title="Blackjack EV Simulator",page_icon="♠",layout="wide")
S=st.session_state

def initialize(r=None,c=None):
    r=r or Rules(); c=c or SimConfig()
    for k,v in asdict(r).items(): S["rule_"+k]=v
    S.rule_cards_remaining=r.cut_cards
    S.rate_kind="Table rounds/hour"; S.rate_value=float(r.rounds_per_hour)
    S.sim_rounds=c.rounds; S.sim_seed=c.seed
    S.count_mode=c.count_mode; S.rounding=c.rounding; S.divisor=c.divisor; S.initial_count=float(c.initial_count)
    S.bet_values=deepcopy(c.bets); S.insurance_values=set(c.insurance)
    S.tags=deepcopy(c.count_tags); S.overrides=deepcopy(c.strategy)
    S.bet_inputs=deepcopy(c.bets); S.insurance_inputs=set(c.insurance); S.tag_inputs=deepcopy(c.count_tags)
    S.bet_version=S.get("bet_version",0)+1; S.tag_version=S.get("tag_version",0)+1
    S.chart_version=S.get("chart_version",0)+1; S.chart_signature=None
    S.ready=True

if not S.get("ready"): initialize()
if "pending_settings" in S:
    r,c=S.pop("pending_settings"); initialize(r,c); S.pop("last_result",None)
    S.notice="Settings loaded."
if S.get("notice"): st.success(S.pop("notice"))

def reset_cut():
    S.rule_cards_remaining=S.rule_decks*13

def change_rate_kind():
    if S.rate_kind=="Initial player hands/hour" and S.rate_value<1:
        S.rate_value=1.

st.title("Blackjack EV Simulator")
st.caption("Shoe-based Monte Carlo · Custom counting and strategy · Version 2")

with st.sidebar:
    st.header("Casino rules")
    decks=st.selectbox("Decks",[1,2,4,6,8],key="rule_decks",on_change=reset_cut)
    st.number_input("Cards remaining at shuffle",min_value=0,max_value=52*decks-1,key="rule_cards_remaining",
                    help="Cut card: finish the current round, then shuffle. 0 means no cut card; exhaustion protection still applies.")
    st.caption(f"Nominal penetration: {100*(1-S.rule_cards_remaining/(52*decks)):.1f}%")
    st.selectbox("Dealer procedure",PROCEDURES,key="rule_procedure")
    st.checkbox("Dealer hits soft 17 (H17)",key="rule_h17")
    st.checkbox("Double after split (DAS)",key="rule_das")
    st.selectbox("Doubling rule",DOUBLE_RULES,key="rule_double_rule")
    st.selectbox("Maximum split hands per original spot",[2,3,4],key="rule_max_hands")
    st.checkbox("Resplit aces (RSA)",key="rule_rsa")
    st.checkbox("Late surrender (LS)",key="rule_surrender")
    st.checkbox("Dealer blackjack: original bet only (DBJ/OBO)",key="rule_dbj_original_only",disabled=S.rule_procedure==PROCEDURES[0],
                help="Only relevant when dealer blackjack is checked after player actions. OBO returns all extra main bets, even on busted hands.")
    st.selectbox("Blackjack payout",[1.5,1.2],format_func=lambda x:"3:2" if x==1.5 else "6:5",key="rule_blackjack_pay")
    with st.expander("Additional table rules"):
        st.checkbox("Allow mixed ten-value pairs",key="rule_split_mixed_tens")
        st.checkbox("Reveal hole card when all hands are already resolved",key="rule_reveal_unused_hole")
    st.divider()
    st.header("Simulation")
    st.number_input("Your simultaneous starting hands",min_value=1,max_value=7,key="rule_hands_at_once")
    st.selectbox("Playing speed units",["Table rounds/hour","Initial player hands/hour"],key="rate_kind",on_change=change_rate_kind)
    st.number_input("Playing speed",min_value=1/7 if S.rate_kind=="Table rounds/hour" else 1.,max_value=2100.,step=1.,key="rate_value",
                    help="One table round includes all your initial spots; a split does not produce another table round.")
    st.number_input("Table rounds to simulate",min_value=1,max_value=2_000_000,step=1_000,key="sim_rounds")
    st.number_input("Random seed",min_value=0,max_value=2**31-1,step=1,key="sim_seed")
    if decks<=2 and S.rule_cards_remaining<4*S.rule_hands_at_once:
        st.warning("Very deep penetration for this number of spots may trigger exhaustion protection.")

rate=float(S.rate_value)/(S.rule_hands_at_once if S.rate_kind=="Initial player hands/hour" else 1)
r=Rules(**{k:(rate if k=="rounds_per_hour" else S["rule_"+k]) for k in asdict(Rules())})
st.caption(f"{r.hands_at_once} starting spot(s) · {rate:g} table rounds/hr · {S.sim_rounds*r.hands_at_once:,} initial hands simulated")

def reset_bets():
    value=float(S.flat_value)
    S.bet_values={tc:value for tc in COUNTS}; S.bet_inputs=deepcopy(S.bet_values)
    S.insurance_values=set(); S.insurance_inputs=set(); S.bet_version+=1

def reset_tags():
    S.tags=default_count_tags(); S.tag_inputs=deepcopy(S.tags); S.tag_version+=1

def clear_chart(tc=None):
    if tc is None: S.overrides={}
    else: S.overrides.pop(tc,None)
    S.chart_signature=None; S.chart_version+=1

def copy_chart(tc):
    current=deepcopy(S.overrides.get(tc,{}))
    S.overrides={i:deepcopy(current) for i in COUNTS if current}
    S.chart_signature=None; S.chart_version+=1

bet_tab,count_tab,play_tab,run_tab,settings_tab=st.tabs(["Betting","Counting","Playing strategy","Simulation & results","Save / load"])

with bet_tab:
    st.subheader("Wager by count")
    st.caption("Dollar wager per initial spot. Once the round begins, the original wager does not change with the count.")
    cc1,cc2=st.columns([2,3])
    cc1.number_input("Flat wager ($)",min_value=0.,max_value=1_000_000.,value=10.,step=1.,key="flat_value")
    cc2.button("Set all wagers to flat amount",on_click=reset_bets)
    frame=pd.DataFrame({"Count":list(COUNTS),"Wager ($)":[S.bet_inputs[i] for i in COUNTS],"Insurance":[i in S.insurance_inputs for i in COUNTS]})
    edit=st.data_editor(frame,hide_index=True,width="stretch",key=f"bets_{S.bet_version}",height=565,
        column_config={"Count":st.column_config.NumberColumn(disabled=True),
                       "Wager ($)":st.column_config.NumberColumn(min_value=0.,max_value=1_000_000.,step=.5,required=True,format="$%.2f"),
                       "Insurance":st.column_config.CheckboxColumn(help="Take insurance if the count at the insurance decision matches this row.")})
    # Editor state is a delta against an immutable input snapshot. Persist the result separately.
    S.bet_values={int(x):float(y) for x,y in zip(edit["Count"],edit["Wager ($)"])}
    S.insurance_values={int(x) for x,y in zip(edit["Count"],edit["Insurance"]) if bool(y)}
    st.caption("Zero wagers are shadow rounds: the shoe advances, time is counted, and no money is wagered. Insurance, if enabled, is evaluated after the initial exposed cards and pays 2:1 on a dealer natural.")

with count_tab:
    st.subheader("Counting system")
    frame=pd.DataFrame({"Rank":RANKS,"Count tag":[float(S.tag_inputs[x]) for x in RANKS]})
    edit=st.data_editor(frame,hide_index=True,width="stretch",key=f"tags_{S.tag_version}",
        column_config={"Rank":st.column_config.TextColumn(disabled=True),
                       "Count tag":st.column_config.NumberColumn(min_value=-100.,max_value=100.,step=.5,required=True)})
    S.tags={a:float(b) for a,b in zip(edit["Rank"],edit["Count tag"])}
    st.button("Restore Hi-Lo tags",on_click=reset_tags)
    st.number_input("Initial running count at each shuffle",key="initial_count",step=1.)
    st.selectbox("Lookup mode",["True count","Running count"],key="count_mode")
    st.selectbox("Integer count convention",ROUNDING,key="rounding")
    st.selectbox("True-count denominator",["Unseen cards","Physical shoe"],key="divisor",
                 help="Unseen cards includes hidden/dealt-but-unrevealed cards; physical shoe uses only undealt cards.")
    net=4*sum(S.tags.values())
    st.caption(f"Net tag sum across one full deck: {net:+g}. A nonzero sum indicates an unbalanced count. Count bins outside ±10 use the nearest endpoint.")

with play_tab:
    st.subheader("Count-specific decision chart")
    st.caption("The chart displays the effective action. A changed action that differs from the default overrides that cell at the selected count. Choose Auto to restore that cell's default.")
    tc=st.selectbox("True/running count bucket",COUNTS,index=10,format_func=lambda x:f"{x:+d}",key="edit_tc")
    basic=baseline_for(r)
    sig=(tc,tuple((k,repr(v)) for k,v in asdict(r).items() if k not in ("rounds_per_hour","cards_remaining","hands_at_once")))
    if S.chart_signature!=sig:
        S.chart_signature=sig; S.chart_version+=1
        S.chart_input={row:{up:S.overrides.get(tc,{}).get(row,{}).get(up,basic[row][up]) for up in UPCARDS} for row in ALL_ROWS}
    auto_reset=[False]
    def edit_table(rows,label):
        pnames={p: ("Hard "+p[1:] if p.startswith("H") else "Soft "+p[1:] if p.startswith("S") else "Pair "+p[1:]+"/"+p[1:]) for p in rows}
        frame=pd.DataFrame([{"Player hand":pnames[row],**S.chart_input[row]} for row in rows])
        group_actions=ACTIONS if rows==PAIR_ROWS else [a for a in ACTIONS if a not in ("P","Rp","T")]
        choices=group_actions+["Auto"]
        edited=st.data_editor(frame,hide_index=True,width="stretch",key=f"chart_{S.chart_version}_{label}",
            column_config={"Player hand":st.column_config.TextColumn(disabled=True,pinned=True),
                           **{up:st.column_config.SelectboxColumn(options=choices,required=True) for up in UPCARDS}})
        overrides={}
        for row,(_,values) in zip(rows,edited.iterrows()):
            cols={}
            for up in UPCARDS:
                value=str(values[up])
                if value=="Auto":
                    auto_reset[0]=True
                    continue
                old=S.overrides.get(tc,{}).get(row,{}).get(up)
                if value in group_actions and (value!=basic[row][up] or value==old):
                    cols[up]=value
            if cols: overrides[row]=cols
        return overrides
    hard,soft,pairs=st.tabs(["Hard totals","Soft totals","Pairs"])
    current={}
    with hard: current.update(edit_table(HARD_ROWS,"hard"))
    with soft: current.update(edit_table(SOFT_ROWS,"soft"))
    with pairs: current.update(edit_table(PAIR_ROWS,"pairs"))
    if current: S.overrides[tc]=current
    else: S.overrides.pop(tc,None)
    if auto_reset[0]:
        S.chart_signature=None
        st.rerun()
    n_overrides=sum(len(cols) for ch in S.overrides.values() for cols in ch.values())
    c1,c2,c3=st.columns(3)
    c1.button("Reset this count",on_click=clear_chart,args=(tc,))
    c2.button("Reset all counts",on_click=clear_chart)
    c3.button("Copy these overrides to every count",on_click=copy_chart,args=(tc,))
    st.caption(f"{n_overrides:,} overridden cells across all counts.")
    with st.expander("Action legend and baseline assumptions"):
        st.markdown("**H** hit · **S** stand · **D** double or hit · **Ds** double or stand · **P** split or use total chart · **R** surrender or hit · **Rs** surrender or stand · **Rp** surrender or split · **T** use hard/soft total chart.\n\nThe default is a total-dependent starting strategy, not a composition-optimized chart for every rule set; especially verify single-deck, double-deck and no-peek games. Overrides never make prohibited actions legal. Split aces get one additional card except permitted resplits.")
        st.link_button("Independent basic strategy calculator","https://wizardofodds.com/games/blackjack/strategy/calculator/")

cfg=SimConfig(rounds=int(S.sim_rounds),bets=deepcopy(S.bet_values),count_tags=deepcopy(S.tags),
              strategy=deepcopy(S.overrides),seed=int(S.sim_seed),initial_count=float(S.initial_count),
              count_mode=S.count_mode,rounding=S.rounding,divisor=S.divisor,insurance=set(S.insurance_values))
try:
    validate(r,cfg); config_json=dump_settings(r,cfg); config_error=None
except ValueError as exc:
    config_error=str(exc); config_json=None

def money(x,dec=2): return f"${x:,.{dec}f}"
def percent(x): return "—" if x is None else f"{100*x:.3f}%"

with run_tab:
    st.subheader("Run simulation")
    st.write(f"{cfg.rounds:,} table rounds at {r.rounds_per_hour:g} rounds/hour.")
    if cfg.rounds*r.hands_at_once>=1_000_000:
        st.caption("This larger simulation may take several minutes on a shared cloud server.")
    if config_error: st.error(config_error)
    if st.button("Run simulation",type="primary",width="stretch",disabled=config_error is not None):
        S.pop("last_result",None)
        bar=st.progress(0.,text="Simulating shoes...")
        try:
            # Throttle UI updates, which otherwise dominate the simulation at large sizes.
            last=[-1]
            def update(x):
                n=int(x*100)
                if n!=last[0]: bar.progress(x,text=f"Simulating shoes... {n}%"); last[0]=n
            out=run_simulation(r,cfg,update)
            S.last_result=out; S.last_config=config_json
        except (ValueError,RuntimeError) as exc:
            st.error(f"Simulation could not finish: {exc}")
        finally:
            bar.empty()
    if "last_result" not in S:
        st.info("Configure rules, wagers and playing decisions, then run the simulation.")
    else:
        o=S.last_result
        if S.get("last_config")!=config_json: st.warning("Settings have changed since this result. Run again to update.")
        if o["void_rounds"] or o["early_shuffles"]:
            st.warning(f"Exhaustion protection: {o['void_rounds']:,} void/refunded rounds; {o['early_shuffles']:,} safety shuffles. Voids consume time but carry no wagers. For a conventional cut-card result increase cards remaining or reduce spots.")
        if o["initial_action"]==0: st.warning("No positive main wager was settled; return percentages are undefined.")
        a,b,c,d=st.columns(4)
        a.metric("Estimated EV/hour",money(o["ev_per_hour"]))
        b.metric("EV per initial spot",money(o["ev_per_player_spot"],3))
        c.metric("Return on initial wagers",percent(o["return_on_initial"]))
        d.metric("Hourly volatility (approx.)",money(o["hourly_sd"]))
        st.caption(f"Approximate 95% Monte Carlo interval for EV/hour: {money(o['ev_hour_ci_low'])} to {money(o['ev_hour_ci_high'])}. Based on {o['shoe_clusters']:,} shuffled-shoe clusters; it measures sampling error, not future-session profit.")
        if o["shoe_clusters"]<30: st.warning("Few shoe clusters; the confidence interval and risk estimates may be unreliable.")
        e,f,g,h=st.columns(4)
        e.metric("Total simulated P&L",money(o["total_profit"]))
        f.metric("Avg. initial bet (active spot)",money(o["avg_initial_bet"]))
        g.metric("Return on total action",percent(o["return_on_action"]))
        h.metric("Total wagered",money(o["total_wagered"]))
        st.subheader("Profit path")
        path=pd.DataFrame(o["profit_path"],columns=["Round","Cumulative profit ($)"]).set_index("Round")
        st.line_chart(path)
        st.subheader("Results by count at the start of the round")
        rows=[]
        for i in COUNTS:
            x=o["by_count"][i]; n=x["rounds"]
            rows.append({"Count":i,"Rounds":n,"Bet rounds":x["active_rounds"],"Initial wagers ($)":x["initial_action"],
                         "Total action ($)":x["action"],"Profit ($)":x["profit"],
                         "Profit/round ($)":x["profit"]/n if n else 0.,
                         "Return (%)":100*x["profit"]/x["initial_action"] if x["initial_action"] else None})
        df=pd.DataFrame(rows)
        st.bar_chart(df.set_index("Count")[["Profit ($)"]])
        st.dataframe(df,hide_index=True,width="stretch")
        st.download_button("Download count results CSV",df.to_csv(index=False).encode(),"blackjack_count_results.csv","text/csv")
        st.subheader("Round and hand accounting")
        summary={"Table rounds":o["rounds"],"Initial spots incl. shadow/void":o["initial_hands"],"Settled positive-bet initial spots":o["active_initial_hands"],
                 "Winning final hands":o["wins"],"Losing final hands":o["losses"],"Push/refund hands":o["pushes"],
                 "Splits":o["splits"],"Doubles":o["doubles"],"Surrenders":o["surrenders"],"Natural blackjacks":o["blackjacks"],
                 "Cut-card shuffles":o["cut_shuffles"],"Safety shuffles":o["early_shuffles"],"Voided rounds":o["void_rounds"]}
        st.dataframe(pd.DataFrame(list(summary.items()),columns=["Metric","Count"]),hide_index=True,width="stretch")
        st.caption(f"Insurance action: {money(o['insurance_action'])}; net insurance profit: {money(o['insurance_profit'])}.")
        st.subheader("Approximate chance of finishing down")
        risk=pd.DataFrame([{"Hours":x,"Probability of net loss":f"{p:.1%}"} for x,p in o["loss_probability_by_hours"].items()])
        st.dataframe(risk,hide_index=True,width="stretch")
        st.caption("Normal approximation using shoe-level variance. These are not bankroll ruin probabilities or guarantees; large-tail risks can be understated. More rounds generally reduce Monte Carlo error, not gambling risk.")

with settings_tab:
    st.subheader("Save and restore your configuration")
    st.caption("Download a settings file to retain all editable count tags, wagers, insurance choices, and playing overrides.")
    if config_json:
        st.download_button("Download settings JSON",config_json,"blackjack_settings.json","application/json")
    uploaded=st.file_uploader("Upload saved settings JSON",type=["json"])
    if st.button("Load settings",disabled=uploaded is None):
        try:
            S.pending_settings=load_settings(uploaded.getvalue())
            st.rerun()
        except ValueError as exc: st.error(str(exc))
    st.caption("Settings are held in your current browser session unless you export them. Importing settings replaces this session's settings and clears the previous result.")

st.divider()
st.caption("Research simulator. No profit is guaranteed. Results depend on the accuracy of the selected strategy, rule assumptions, and simulation size.")
