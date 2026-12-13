"""Streamlit browser UI for the Blackjack EV Simulator, v3."""
from __future__ import annotations
from copy import deepcopy
from dataclasses import asdict, replace
from html import escape
import math
import pandas as pd
import streamlit as st

from blackjack_engine import (
    RANKS, UPCARDS, COUNTS, HARD_ROWS, SOFT_ROWS, PAIR_ROWS, ALL_ROWS,
    ACTIONS, DOUBLE_RULES, PROCEDURES, ROUNDING, Rules, SimConfig,
    baseline_for, default_count_tags, preview_chart, run_simulation, validate, take_insurance, true_count_bucket,
)
from settings import dump_settings, load_settings
from strategy_rules import (Deviation, bja_deviations, BASELINES, BASES, COMPARISONS, PLAY_ACTIONS,
                            SURRENDER_ACTIONS, bet_breakpoints, expand_bets)


st.set_page_config(page_title="Blackjack EV Simulator",page_icon="♠",layout="wide")
S=st.session_state

st.markdown("""
<style>
:root { --ink:#16364A; --teal:#187D73; --gold:#D9A63B; }
.stApp { background: linear-gradient(165deg,#F5F8FA 0%,#FFFFFF 60%); }
[data-testid="stSidebar"] { background:#E8F1F0; border-right:1px solid #C8DDDB; }
[data-testid="stSidebar"] h2 { color:#16364A; }
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p { color:#284656; }
[data-testid="stHeader"] { background:rgba(245,248,250,.93); }
.block-container { padding-top:2.1rem; padding-bottom:2rem; }
[data-testid="stMetric"] { background:white; border:1px solid #D8E5E7; border-top:4px solid #187D73; border-radius:12px; padding:.8rem 1rem; box-shadow:0 3px 10px rgba(22,54,74,.06); }
[data-testid="stMetricLabel"] { color:#476775; }
[data-testid="stMetricValue"] { color:#16364A; }
[data-testid="stTabs"] [role="tablist"] { gap:.45rem; }
[data-testid="stTabs"] [role="tab"] { font-weight:650; border-radius:7px 7px 0 0; }
[data-testid="stTabs"] [aria-selected="true"] { color:#187D73; background:#E4F3EF; }
.stButton button[kind="primary"] { background:#187D73; border:1px solid #187D73; color:white; font-weight:700; }
.stButton button[kind="primary"]:hover { background:#105E55; }
.hero { padding:1.3rem 1.5rem; background:linear-gradient(120deg,#12394C,#176C68); color:#fff; border-radius:14px; margin-bottom:1rem; }
.hero h1 { color:white; font-size:2rem; margin:0; padding:0; line-height:1.18; }
.hero p {color:#C9E9E2;margin:.45rem 0 0 0;}
.chart-shell { background:white; padding:.8rem; border:1px solid #D7E4E5; border-radius:11px; overflow-x:auto; margin:0 0 .9rem 0; color:#16364A; }
.matrix { width:100%; table-layout:fixed; border-collapse:separate; border-spacing:3px; font-size:.83rem; text-align:center; min-width:420px; }
.matrix th { background:#DCE9EA; color:#244B59; padding:.35rem .18rem; font-weight:700; border-radius:4px; }
.matrix th:first-child { width:90px; text-align:left; padding-left:.48rem; }
.matrix td { padding:.38rem .12rem; font-weight:750; border-radius:4px; }
.matrix .idx { display:block; color:#692F38; font-size:.64rem; font-weight:700; line-height:1.15; margin-top:.14rem; }
.matrix .rowhead { background:#F0F5F5; color:#244B59; text-align:left; padding-left:.45rem; white-space:nowrap; }
.legend-wrap { display:flex; gap:.4rem; flex-wrap:wrap; margin:.15rem 0 .8rem 0; }
.legend-item { display:inline-flex; align-items:center; gap:.35rem; border-radius:6px; padding:.35rem .55rem; color:#173143; font-size:.78rem; font-weight:700; }
</style>
""",unsafe_allow_html=True)

def initialize(r=None,c=None):
    r=r or Rules(); c=c or SimConfig(deviations=bja_deviations(),insurance_mode="Threshold")
    for k,v in asdict(r).items(): S["rule_"+k]=v
    S.rule_cards_remaining=r.cut_cards
    S.rate_kind="Table rounds/hour"; S.rate_value=float(r.rounds_per_hour)
    S.sim_rounds=c.rounds; S.sim_seed=c.seed
    S.count_mode=c.count_mode; S.rounding=c.rounding; S.divisor=c.divisor; S.initial_count=float(c.initial_count)
    S.bet_values=deepcopy(c.bets); S.insurance_values=set(c.insurance)
    S.bet_inputs=bet_breakpoints(c.bets,COUNTS); S.bet_points=deepcopy(S.bet_inputs)
    S.insurance_mode=c.insurance_mode; S.insurance_threshold=float(c.insurance_threshold); S.insurance_basis=c.insurance_basis
    S.legacy_insurance=sorted(c.insurance)
    S.tags=deepcopy(c.count_tags); S.overrides=deepcopy(c.strategy); S.tag_inputs=deepcopy(c.count_tags)
    S.baseline=c.baseline; S.dev_inputs=deepcopy(c.deviations); S.deviations=deepcopy(c.deviations)
    S.bet_version=S.get("bet_version",0)+1; S.tag_version=S.get("tag_version",0)+1
    S.dev_version=S.get("dev_version",0)+1; S.bet_error=None; S.dev_error=None
    S.ready_v3=True

if not S.get("ready_v3"): initialize()
if "pending_settings" in S:
    r,c=S.pop("pending_settings"); initialize(r,c); S.pop("last_result",None)
    S.notice="Settings loaded."
if S.get("notice"): st.success(S.pop("notice"))

def reset_cut():
    S.rule_cards_remaining=S.rule_decks*13

def change_rate_kind():
    if S.rate_kind=="Initial player hands/hour" and S.rate_value<1:
        S.rate_value=1.

st.markdown('<div class="hero"><h1>Blackjack EV Simulator</h1><p>Version 3 &nbsp;·&nbsp; Threshold strategy &nbsp;·&nbsp; Shoe simulation</p></div>',unsafe_allow_html=True)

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
    S.bet_values={tc:value for tc in COUNTS}; S.bet_inputs=[(-10,value)]; S.bet_points=deepcopy(S.bet_inputs)
    S.bet_version+=1; S.bet_error=None

def reset_tags():
    S.tags=default_count_tags(); S.tag_inputs=deepcopy(S.tags); S.tag_version+=1

def reset_deviations():
    S.dev_inputs=bja_deviations(); S.deviations=deepcopy(S.dev_inputs)
    S.dev_version+=1; S.dev_error=None
def toggle_deviations(enabled):
    S.dev_inputs=[replace(d,enabled=enabled) for d in S.deviations]
    S.deviations=deepcopy(S.dev_inputs); S.dev_version+=1; S.dev_error=None

def assemble():
    return SimConfig(rounds=int(S.sim_rounds),bets=deepcopy(S.bet_values),count_tags=deepcopy(S.tags),
        strategy=deepcopy(S.overrides),seed=int(S.sim_seed),initial_count=float(S.initial_count),
        count_mode=S.count_mode,rounding=S.rounding,divisor=S.divisor,insurance=set(S.legacy_insurance),
        baseline=S.baseline,deviations=deepcopy(S.deviations),insurance_mode=S.insurance_mode,
        insurance_threshold=float(S.insurance_threshold),insurance_basis=S.insurance_basis)

bet_tab,count_tab,play_tab,run_tab,settings_tab=st.tabs(["Betting & insurance","Counting","Strategy & deviations","Simulation & results","Save / load"])

with bet_tab:
    st.subheader("Betting breakpoints")
    st.caption("Enter the minimum count at which a new wager starts. It stays in effect until the next breakpoint. The first row at −10 covers all lower counts.")
    cc1,cc2=st.columns([2,3],vertical_alignment="bottom")
    cc1.number_input("Flat wager ($)",min_value=0.,max_value=1_000_000.,value=10.,step=1.,key="flat_value")
    cc2.button("Reset wagers to flat amount",on_click=reset_bets)
    frame=pd.DataFrame(S.bet_inputs,columns=["Minimum count","Wager ($)"])
    edit=st.data_editor(frame,hide_index=True,width="stretch",key=f"bets_{S.bet_version}",num_rows="dynamic",
        column_config={"Minimum count":st.column_config.NumberColumn(min_value=-10,max_value=10,step=1,required=True,format="%+d"),
                       "Wager ($)":st.column_config.NumberColumn(min_value=0.,max_value=1_000_000.,step=.5,required=True,format="$%.2f")})
    try:
        points=[]
        for k,v in zip(edit["Minimum count"],edit["Wager ($)"]):
            if pd.isna(k) or pd.isna(v) or float(k)!=int(k): raise ValueError("Complete each breakpoint row with a whole-number count and a wager.")
            points.append((int(k),float(v)))
        S.bet_values=expand_bets(points,COUNTS); S.bet_points=points; S.bet_error=None
    except (ValueError,TypeError,OverflowError) as exc:
        S.bet_error=str(exc); st.error(S.bet_error)
    with st.expander("Preview all wager bins",expanded=True):
        bdf=pd.DataFrame({"Count":list(COUNTS),"Wager ($)":[S.bet_values[i] for i in COUNTS]})
        st.bar_chart(bdf.set_index("Count"),color="#187D73",height=195)
    st.divider()
    st.subheader("Insurance")
    a,b,c=st.columns(3)
    a.selectbox("When to take insurance",["Threshold","Never","Legacy buckets"],key="insurance_mode",format_func=lambda x:{"Threshold":"At or above a threshold","Never":"Never","Legacy buckets":"Individual bins (legacy)"}[x])
    if S.insurance_mode=="Threshold":
        b.number_input("Insurance threshold",step=.5,key="insurance_threshold",format="%+.2f")
        c.selectbox("Insurance count basis",BASES,key="insurance_basis")
        st.success(f"Insurance is taken when {S.insurance_basis.lower()} is at least {S.insurance_threshold:+g}. BJA Hi-Lo default: +3 true count.")
    elif S.insurance_mode=="Legacy buckets":
        st.multiselect("Individual insurance bins",COUNTS,key="legacy_insurance")
    else: st.info("Insurance is never taken.")
    st.caption("Insurance is decided after the initial visible cards. Zero wagers advance the shoe with shadow hands but carry no wager.")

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

# High-contrast action palette. Each action remains identifiable by text.
PALETTE={"H":("#E5EDF3","#2A4B61"),"S":("#F3D17C","#503C0C"),
         "D":("#73C8AB","#123D32"),"Ds":("#B8E4D5","#123D32"),
         "P":("#B8ADEA","#382C68"),"R":("#F3B6C2","#701F34"),"Rs":("#F3B6C2","#701F34"),"Rp":("#F3B6C2","#701F34"),
         "T":("#DEE6EC","#28495B")}
ACTION_LABEL={"H":"Hit","S":"Stand","D":"Double → hit","Ds":"Double → stand","P":"Split","T":"Use total",
              "R":"Surrender","Rs":"Surrender → stand","Rp":"Surrender → split","Auto":"Keep default","Play":"Do not surrender","Surrender":"Surrender"}
def label_hand(row):
    if row.startswith("H"): return "Hard "+row[1:]
    if row.startswith("S"):
        n=int(row[1:])
        return "A,"+str(n-11)+f" (soft {n})" if n>12 else "Soft 12"
    p=row[1:]; return p+","+p
HAND_LABELS={row:label_hand(row) for row in ALL_ROWS}
HAND_CODES={v:k for k,v in HAND_LABELS.items()}
def action_label(a):
    if a in ACTIONS: return a+" · "+ACTION_LABEL[a]
    return ACTION_LABEL[a]
def color_html(chart,rows,deviations=(),show_indices=True):
    notes={}
    symbols={">=":"≥","<=":"≤",">":">","<":"<","==":"="}
    for d in deviations:
        if d.enabled:
            basis="RC " if d.basis=="Running count" else "bin " if d.basis=="Integer bucket" else ""
            sign=f"{d.index:+g}" if d.index else "0"
            text=("LS " if d.section=="Surrender" else "")+basis+symbols[d.comparison]+sign
            notes.setdefault((d.hand,d.dealer),[]).append((text,d))

    cells=["<div class='chart-shell'><table class='matrix'><thead><tr><th>Hand</th>"]
    cells.extend("<th>"+escape(u)+"</th>" for u in UPCARDS); cells.append("</tr></thead><tbody>")
    for row in rows:
        short=row[1:] if row[0]=="H" else ("A,"+str(int(row[1:])-11) if row[0]=="S" else row[1:]+","+row[1:])
        if row=="S12": short="Soft 12"
        cells.append("<tr><th class='rowhead'>"+escape(short)+"</th>")
        for u in UPCARDS:
            a=chart[row][u]; bg,fg=PALETTE.get(a,PALETTE["T"])
            details=notes.get((row,u),[])
            tooltip=ACTION_LABEL.get(a,a)+"".join(f" | {n}: {ACTION_LABEL.get(d.action,d.action)}" for n,d in details)
            annotation="".join(f'<span class="idx">{escape(n)}</span>' for n,d in details) if show_indices else ""
            cells.append(f'<td title="{escape(tooltip)}" style="background:{bg};color:{fg}">{escape(a)}{annotation}</td>')
        cells.append("</tr>")
    return "".join(cells)+"</tbody></table></div>"

def rule_editor(section):
    ds=[d for d in S.dev_inputs if d.section==section]
    actions=PLAY_ACTIONS if section=="Play" else SURRENDER_ACTIONS
    choices=[action_label(a) for a in (*actions,"Auto")]
    rev={action_label(a):a for a in (*actions,"Auto")}
    cols=["Enabled","Player hand","Dealer","Count basis","Condition","Index","Then","Otherwise"]
    df=pd.DataFrame([{"Enabled":d.enabled,"Player hand":HAND_LABELS[d.hand],"Dealer":d.dealer,"Count basis":d.basis,
             "Condition":d.comparison,"Index":float(d.index),"Then":action_label(d.action),"Otherwise":action_label(d.otherwise)}
            for d in ds],columns=cols)
    # Give empty editors consistent Arrow dtypes, so new rows can be added after deletion.
    df=df.astype({"Enabled":"bool","Index":"float64"})
    edited=st.data_editor(df,hide_index=True,width="stretch",num_rows="dynamic",
        key=f"dev_{S.dev_version}_{section}",height=min(770,80+35*max(3,len(ds))),
        column_config={"Enabled":st.column_config.CheckboxColumn(default=True),
            "Player hand":st.column_config.SelectboxColumn(options=list(HAND_CODES),required=True,width="medium"),
            "Dealer":st.column_config.SelectboxColumn(options=UPCARDS,required=True,width="small"),
            "Count basis":st.column_config.SelectboxColumn(options=BASES,required=True,default="True count",width="medium"),
            "Condition":st.column_config.SelectboxColumn(options=COMPARISONS,required=True,default=">=",width="small"),
            "Index":st.column_config.NumberColumn(required=True,step=.5,format="%+.2f",width="small",default=0.),
            "Then":st.column_config.SelectboxColumn(options=choices,required=True,width="medium"),
            "Otherwise":st.column_config.SelectboxColumn(options=choices,required=True,default=action_label("Auto"),width="medium")})
    result=[]
    for z in edited.to_dict("records"):
        if any(pd.isna(z[k]) for k in cols):
            raise ValueError("Complete every deviation row, or delete the unfinished row.")
        d=Deviation(section,HAND_CODES[z["Player hand"]],str(z["Dealer"]),z["Condition"],float(z["Index"]),
                    rev[z["Then"]],rev[z["Otherwise"]],z["Count basis"],bool(z["Enabled"]))
        if d.hand not in PAIR_ROWS and section=="Play" and (d.action in ("P","T") or d.otherwise in ("P","T")):
            raise ValueError("Split / total decisions require a pair row.")
        if not math.isfinite(d.index): raise ValueError("Enter finite deviation thresholds.")
        result.append(d)
    return result

with play_tab:
    st.subheader("Strategy preset")
    aa,bb=st.columns([3,2],vertical_alignment="bottom")
    aa.selectbox("Basic strategy",BASELINES,key="baseline")
    bb.link_button("BJA basic strategy reference","https://www.blackjackapprenticeship.com/blackjack-strategy-charts/")
    if S.baseline==BASELINES[0]:
        st.caption("Uses the 2024 BJA H17/S17 charts, including DAS and late-surrender rules. The uploaded deviation preset is H17.")
    if (not r.h17 or r.procedure!=PROCEDURES[0]) and any(x.enabled for x in S.deviations):
        st.warning("Your preloaded deviations are from the supplied H17 American-game chart. Review the indices for S17 or a no-peek game.")
    st.divider()
    matrix_view, deviation_view=st.tabs(["Live decision matrix","Edit thresholds"])
    with deviation_view:
        st.subheader("Deviation thresholds")
        a,b,c=st.columns(3)
        a.button("Restore supplied H17 preset",on_click=reset_deviations,width="stretch")
        b.button("Enable all",on_click=toggle_deviations,args=(True,),width="stretch")
        c.button("Disable all",on_click=toggle_deviations,args=(False,),width="stretch")
        st.caption("Edit an index once; it applies to the entire matching count range. Add a row for any hand and dealer card. Later matching rows take precedence. 'Keep default' leaves the current action unchanged.")
        st.caption("BJA 0+ and 0− use strict positive/negative running count. Other indexes use unrounded true count. Choose Integer bucket and == for a single-count exception.")
        play_rules,surrender_rules=st.tabs(["Playing decisions","Late surrender"])
        err=[]
        with play_rules:
            try: pdev=rule_editor("Play")
            except (ValueError,TypeError,KeyError,OverflowError) as e: err.append(str(e)); pdev=[]
        with surrender_rules:
            st.caption("Surrender is evaluated first when legal; if declined, use the playing chart at the same count.")
            try: sdev=rule_editor("Surrender")
            except (ValueError,TypeError,KeyError,OverflowError) as e: err.append(str(e)); sdev=[]
        if err: S.dev_error="; ".join(err); st.error(S.dev_error)
        else: S.deviations=pdev+sdev; S.dev_error=None
        if S.overrides:
            with st.expander("Imported exact-count overrides"):
                st.caption("These v2 cell overrides are retained and take precedence over playing thresholds for matching integer bins. Clear them to use thresholds alone.")
                st.json(S.overrides)
                if st.button("Clear imported cell overrides"): S.overrides={}; st.rerun()
    with matrix_view:
        st.subheader("Live decision matrix")
        a,b,c=st.columns([2,2,2])
        true=float(a.number_input("Preview true count",value=0.,step=.5,format="%+.2f",key="preview_tc"))
        manual=b.checkbox("Specify running count",key="preview_rc_manual")
        rc=float(b.number_input("Preview running count",value=0.,step=1.,key="preview_rc")) if manual else true
        initial=c.selectbox("Decision stage",["First two cards","After a hit"],key="preview_stage")=="First two cards"
        cc=assemble()
        tc_bin=true_count_bucket(true if cc.count_mode=="True count" else rc,cc.rounding)
        st.caption(f"True count {true:+g} · running count {rc:+g} · integer lookup bin {tc_bin:+d}  |  First two cards show legal surrender before playing actions.")
        st.markdown("<div class='legend-wrap'>"+"".join(f'<span class="legend-item" style="background:{PALETTE[a][0]};color:{PALETTE[a][1]}">{a} · {escape(ACTION_LABEL[a])}</span>' for a in ("H","S","D","Ds","P","R"))+"</div>",unsafe_allow_html=True)
        st.caption("Preview uses the same value for true and running count unless you specify a separate running count. LS marks a surrender threshold.")
        show_indices=st.checkbox("Show threshold indices in the matrix",value=True,key="preview_indices")
        chart=preview_chart(r,cc,true,rc,initial)
        lft,rgt=st.columns(2,gap="medium")
        with lft:
            st.markdown("**Hard totals**")
            st.markdown(color_html(chart,list(reversed(HARD_ROWS)),cc.deviations,show_indices),unsafe_allow_html=True)
        with rgt:
            st.markdown("**Soft totals**")
            st.markdown(color_html(chart,list(reversed(SOFT_ROWS)),cc.deviations,show_indices),unsafe_allow_html=True)
            if initial:
                st.markdown("**Pairs**")
                st.markdown(color_html(chart,list(reversed(PAIR_ROWS)),cc.deviations,show_indices),unsafe_allow_html=True)
        if S.bet_error or S.dev_error: st.warning("The preview uses the last valid settings until the editor errors are corrected.")

cfg=assemble()
try:
    if S.bet_error or S.dev_error: raise ValueError(S.bet_error or S.dev_error)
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
        st.line_chart(path,color="#187D73")
        st.subheader("Results by count at the start of the round")
        rows=[]
        for i in COUNTS:
            x=o["by_count"][i]; n=x["rounds"]
            rows.append({"Count":i,"Rounds":n,"Bet rounds":x["active_rounds"],"Initial wagers ($)":x["initial_action"],
                         "Total action ($)":x["action"],"Profit ($)":x["profit"],
                         "Profit/round ($)":x["profit"]/n if n else 0.,
                         "Return (%)":100*x["profit"]/x["initial_action"] if x["initial_action"] else None})
        df=pd.DataFrame(rows)
        profit_bars=df.set_index("Count")[["Profit ($)"]].copy()
        profit_bars["Gain"]=profit_bars["Profit ($)"].clip(lower=0)
        profit_bars["Loss"]=profit_bars["Profit ($)"].clip(upper=0)
        st.bar_chart(profit_bars[["Gain","Loss"]],color=["#187D73","#C45669"])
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
    st.caption("Download a settings file to retain your wager breakpoints, insurance threshold, count tags and deviations. Version 2 files can also be imported.")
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
