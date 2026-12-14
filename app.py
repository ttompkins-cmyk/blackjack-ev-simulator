"""Blackjack EV Simulator v3.5 | Single-file deployment edition.

The V3 engine, BJA rules, settings and Streamlit interface are bundled here.
No local Python-module imports are required. Run: streamlit run app.py
"""
from __future__ import annotations

# ==========================================================================
# STRATEGY RULES
# ==========================================================================
from dataclasses import dataclass
import operator

BASELINES=("Blackjack Apprenticeship","Legacy rule-adjusted","Single-deck basic strategy")
PRESETS=("Hi-Lo / BJA (original)","Father’s single-deck strategy")
BASES=("True count","Running count","Selected count","Integer bucket")
COMPARISONS=(">=",">","<=","<","==")
PLAY_ACTIONS=("H","S","D","Ds","P","T")
SURRENDER_ACTIONS=("Surrender","Play")
OPS={">=":operator.ge,">":operator.gt,"<=":operator.le,"<":operator.lt,"==":operator.eq}
UP=("2","3","4","5","6","7","8","9","10","A")

@dataclass(frozen=True)
class Deviation:
    section:str
    hand:str
    dealer:str
    comparison:str
    index:float
    action:str
    otherwise:str="Auto"
    basis:str="True count"
    enabled:bool=True

def bja_deviations():
    def p(hand,dealer,index,action,comparison=">=",basis="True count",otherwise="Auto"):
        return Deviation("Play",hand,dealer,comparison,index,action,otherwise,basis)
    def s(hand,dealer,index,action,comparison=">=",basis="True count",otherwise="Auto"):
        return Deviation("Surrender",hand,dealer,comparison,index,action,otherwise,basis)
    # Red index + indicated action in the supplied H17 chart. 0 +/- is RC sign,
    # not an integer true-count bucket. Nonzero indices use true count before integer-bin rounding.
    return [
        p("P10","4",6,"P"),p("P10","5",5,"P"),p("P10","6",4,"P"),
        p("S19","4",3,"Ds"),p("S19","5",1,"Ds"),
        p("S19","6",0,"S","<","Running count"),p("S17","2",1,"D"),
        p("H16","9",4,"S"),p("H16","10",0,"S",">","Running count"),p("H16","A",3,"S"),
        p("H15","10",4,"S"),p("H15","A",5,"S"),
        p("H13","2",-1,"H","<="),p("H12","2",3,"S"),p("H12","3",2,"S"),p("H12","4",0,"H","<","Running count"),
        p("H10","10",4,"D"),p("H10","A",3,"D"),p("H9","2",1,"D"),p("H9","7",3,"D"),p("H8","6",2,"D"),
        s("H16","8",4,"Surrender"),s("H16","9",-1,"Play","<="),
        s("H15","9",2,"Surrender"),s("H15","10",0,"Play","<","Running count"),
        s("H15","A",-1,"Surrender",otherwise="Play"),
    ]

def bja_play_chart(r):
    rows=[f"H{i}" for i in range(4,21)]+[f"S{i}" for i in range(12,21)]+["P"+u for u in UP]
    b={x:{u:"H" for u in UP} for x in rows}
    all_lost=r.procedure!="American peek" and not r.dbj_original_only
    for u in UP:
        d=11 if u=="A" else int(u)
        for n in range(4,21):
            a="H"
            if n>=17 or (13<=n<=16 and d<=6) or (n==12 and 4<=d<=6): a="S"
            if n==11 and (d<=9 if all_lost else d<=10 or r.h17): a="D"
            if n==10 and d<=9: a="D"
            if n==9 and 3<=d<=6: a="D"
            b[f"H{n}"][u]=a
        for n in range(12,21):
            a="H"
            if n in (13,14) and d in (5,6): a="D"
            if n in (15,16) and 4<=d<=6: a="D"
            if n==17 and 3<=d<=6: a="D"
            if n==18:
                a="Ds" if (2 if r.h17 and not all_lost else 3)<=d<=6 else "S" if d in (2,7,8) else "H"
            if n==19: a="Ds" if d==6 and r.h17 and not all_lost else "S"
            if n==20: a="S"
            b[f"S{n}"][u]=a
        for p in UP:
            a="T"
            if p in ("2","3") and (2 if r.das else 4)<=d<=7: a="P"
            if p=="4" and r.das and d in (5,6): a="P"
            if p=="6" and (2 if r.das else 3)<=d<=6: a="P"
            if p=="7" and 2<=d<=7: a="P"
            if p in ("A","8"): a="P"
            if p=="9" and d in (2,3,4,5,6,8,9): a="P"
            if all_lost and ((p=="A" and d==11) or (p=="8" and d in (10,11))): a="T"
            b["P"+p][u]=a
    return b

def bja_surrender(r,hand,up):
    # Public 2024 H17 and S17 *late* surrender, not ENHC early surrender.
    if hand=="P8": return r.h17 and up=="A"
    if hand=="H16": return up in ("9","10","A")
    if hand=="H15": return up=="10" or (r.h17 and up=="A")
    if hand=="H17": return r.h17 and up=="A"
    return False

def count_value(basis,true,rc,bucket,mode):
    return true if basis=="True count" else rc if basis=="Running count" else bucket if basis=="Integer bucket" else true if mode=="True count" else rc

def choose_threshold(rule,true,rc,bucket,mode):
    x=count_value(rule.basis,true,rc,bucket,mode)
    return rule.action if OPS[rule.comparison](x,rule.index) else rule.otherwise

def bet_breakpoints(bets,counts):
    """Compress an integer-bin schedule into minimum-count breakpoints."""
    out=[]
    for tc in counts:
        v=float(bets[tc])
        if not out or v!=out[-1][1]: out.append((tc,v))
    return out

def expand_bets(points,counts):
    pts=sorted(points)
    if not pts or pts[0][0]!=min(counts): raise ValueError("The wager schedule must start at -10.")
    if len({k for k,v in pts})!=len(pts): raise ValueError("Each minimum count must be unique.")
    import math
    if any(type(k) is not int or k not in counts or not math.isfinite(v) or not 0<=v<=1_000_000 for k,v in pts): raise ValueError("Bet breakpoints need integer counts -10 to +10 and valid nonnegative wagers.")
    result={}
    n=0
    for tc in counts:
        while n+1<len(pts) and pts[n+1][0]<=tc: n+=1
        result[tc]=pts[n][1]
    return result

# ==========================================================================
# BLACKJACK ENGINE
# ==========================================================================
from dataclasses import dataclass, field, replace
from collections import deque
from typing import Callable
import math
import random
import statistics

RANKS = ["2","3","4","5","6","7","8","9","10","J","Q","K","A"]
UPCARDS = ["2","3","4","5","6","7","8","9","10","A"]
HARD_ROWS = [f"H{i}" for i in range(4,21)]
SOFT_ROWS = [f"S{i}" for i in range(12,21)]
PAIR_ROWS = [f"P{i}" for i in UPCARDS]
ALL_ROWS = HARD_ROWS + SOFT_ROWS + PAIR_ROWS
COUNTS = tuple(range(-10,11))
ACTIONS = ["H","S","D","Ds","P","R","Rs","Rp","T"]
DOUBLE_RULES = ["Any First Two Cards","9-11 Only","10-11 Only"]
PROCEDURES = ["American peek","American no peek","European no hole card"]
ROUNDING = ["Truncate toward zero","Floor","Nearest integer"]
DECK_ROUNDING = ("Exact (individual cards)", "Nearest full deck", "Nearest half deck", "Nearest quarter deck")
# Integer card increments avoid floating-point ambiguity at rounding boundaries.
DECK_STEPS = dict(zip(DECK_ROUNDING, (1, 52, 26, 13)))

def deck_denominator_cards(remaining: int, mode: str=DECK_ROUNDING[0]) -> int:
    """Nearest selected deck increment, with midpoint ties rounded upward.
    Do not allow zero: the minimum estimate is one selected increment.
    Exact mode retains the historical one-card safety floor.
    """
    step=DECK_STEPS[mode]
    return max(step, ((remaining+step//2)//step)*step)

RANK_VALUE = {**{str(i):i for i in range(2,11)}, "J":10,"Q":10,"K":10,"A":11}
Chart = dict[str,dict[str,str]]

def card_value(c: str) -> int: return RANK_VALUE[c]

def hand_total(cards: list[str]) -> tuple[int,bool]:
    total = sum(RANK_VALUE[c] for c in cards)
    aces = cards.count("A")
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total, bool(aces)

def pair_code(c: str) -> str: return "10" if RANK_VALUE[c] == 10 else c
def dealer_upcard_key(c: str) -> str: return pair_code(c)
def natural(cards: list[str]) -> bool: return len(cards)==2 and hand_total(cards)[0]==21

def row_for_hand(cards: list[str], can_split: bool = True) -> str:
    if can_split and len(cards)==2 and RANK_VALUE[cards[0]]==RANK_VALUE[cards[1]]:
        return "P"+pair_code(cards[0])
    n,soft=hand_total(cards)
    return f"S{max(12,min(20,n))}" if soft else f"H{max(4,min(20,n))}"

def default_count_tags() -> dict[str,float]:
    return {c: 1 if c in ("2","3","4","5","6") else 0 if c in ("7","8","9") else -1 for c in RANKS}

def true_count_bucket(tc: float, rounding: str=ROUNDING[0]) -> int:
    if rounding==ROUNDING[0]: n=int(tc)
    elif rounding==ROUNDING[1]: n=math.floor(tc)
    elif rounding==ROUNDING[2]: n=int(math.copysign(math.floor(abs(tc)+0.5),tc))
    else: raise ValueError("Unknown count rounding convention.")
    return max(-10,min(10,n))

@dataclass(frozen=True)
class Rules:
    decks: int=6
    h17: bool=True
    das: bool=True
    double_rule: str=DOUBLE_RULES[0]
    max_hands: int=4
    rsa: bool=False
    dbj_original_only: bool=True
    surrender: bool=True
    blackjack_pay: float=1.5
    cards_remaining: int|None=None
    hands_at_once: int=1
    rounds_per_hour: float=100
    procedure: str=PROCEDURES[0]
    reveal_unused_hole: bool=False
    split_mixed_tens: bool=True
    @property
    def cut_cards(self): return self.cards_remaining if self.cards_remaining is not None else self.decks*13

@dataclass
class SimConfig:
    rounds: int=10_000
    bets: dict[int,float]=field(default_factory=lambda:{i:10.0 for i in COUNTS})
    count_tags: dict[str,float]=field(default_factory=default_count_tags)
    # Sparse overrides: count -> player row -> dealer upcard -> action
    strategy: dict[int,Chart]=field(default_factory=dict)
    seed: int=12345
    initial_count: float=0
    count_mode: str="True count"
    rounding: str=ROUNDING[0]
    divisor: str="Unseen cards"
    insurance: set[int]=field(default_factory=set)
    baseline: str=BASELINES[0]
    deviations: list[Deviation]=field(default_factory=list)
    insurance_mode: str="Legacy buckets"
    insurance_threshold: float=3.
    insurance_basis: str="True count"
    deck_rounding: str=DECK_ROUNDING[0]


def simulator_preset(name: str=PRESETS[0]) -> tuple[Rules,SimConfig]:
    """Return independent, editable configurations; wagers are placeholders."""
    if name==PRESETS[0]:
        return Rules(),SimConfig(deviations=bja_deviations(),insurance_mode="Threshold")
    if name==PRESETS[1]:
        # The historical wager spread and actual casino rules were not supplied.
        # Keep ordinary app defaults other than the explicitly specified game.
        return Rules(decks=1,cards_remaining=26),SimConfig(
            count_tags={rank:-2. if RANK_VALUE[rank]==10 else 1. for rank in RANKS},
            count_mode="Running count",initial_count=0.,baseline=BASELINES[2],
            deviations=[],strategy={},insurance_mode="Threshold",
            insurance_threshold=4.,insurance_basis="Running count")
    raise ValueError("Unknown simulator preset.")


def validate(r: Rules, c: SimConfig) -> None:
    for flag in ("h17","das","rsa","dbj_original_only","surrender","reveal_unused_hole","split_mixed_tens"):
        if type(getattr(r,flag)) is not bool: raise ValueError(f"{flag} must be true or false.")
    if type(r.decks) is not int or r.decks not in (1,2,4,6,8): raise ValueError("Select 1, 2, 4, 6 or 8 decks.")
    if type(r.cut_cards) is not int or not 0<=r.cut_cards<52*r.decks: raise ValueError("Cut card must be between 0 and shoe size minus 1.")
    if r.double_rule not in DOUBLE_RULES or r.procedure not in PROCEDURES: raise ValueError("Invalid rule option.")
    if type(r.hands_at_once) is not int or not 1<=r.hands_at_once<=7 or type(r.max_hands) is not int or r.max_hands not in (2,3,4): raise ValueError("Invalid number of hands.")
    if not math.isfinite(r.rounds_per_hour) or not 1/7<=r.rounds_per_hour<=2100: raise ValueError("Table rounds per hour must be between 1/7 and 2100.")
    if r.blackjack_pay not in (1.2,1.5): raise ValueError("Blackjack payout must be 3:2 or 6:5.")
    if type(c.seed) is not int or not 0<=c.seed<=2**31-1: raise ValueError("Seed must be an integer from 0 to 2,147,483,647.")
    if type(c.rounds) is not int or not 1<=c.rounds<=MAX_ROUNDS: raise ValueError(f"Simulation must contain 1 to {MAX_ROUNDS:,} rounds.")
    if set(c.bets)!=set(COUNTS) or any(not math.isfinite(x) or x<0 or x>1_000_000 for x in c.bets.values()): raise ValueError("Each count needs a finite non-negative dollar bet (maximum $1,000,000).")
    if set(c.count_tags)!=set(RANKS) or any(not math.isfinite(x) or abs(x)>100 for x in c.count_tags.values()): raise ValueError("Provide a finite tag (-100 to 100) for every rank.")
    if not math.isfinite(c.initial_count) or c.count_mode not in ("True count","Running count") or c.rounding not in ROUNDING or c.divisor not in ("Unseen cards","Physical shoe"): raise ValueError("Invalid counting configuration.")
    if c.deck_rounding not in DECK_ROUNDING: raise ValueError("Invalid deck-estimation convention.")
    if not c.insurance.issubset(COUNTS): raise ValueError("Invalid insurance count.")
    if c.baseline not in BASELINES or c.insurance_mode not in ("Never","Threshold","Legacy buckets") or c.insurance_basis not in BASES or not math.isfinite(c.insurance_threshold): raise ValueError("Invalid strategy preset or insurance threshold.")
    if len(c.deviations)>1000: raise ValueError("At most 1,000 threshold rules are supported.")
    for d in c.deviations:
        if (d.section not in ("Play","Surrender") or d.hand not in ALL_ROWS or d.dealer not in UPCARDS or d.comparison not in COMPARISONS or d.basis not in BASES or not math.isfinite(d.index) or type(d.enabled) is not bool):
            raise ValueError("Invalid deviation rule.")
        legal=PLAY_ACTIONS if d.section=="Play" else SURRENDER_ACTIONS
        if d.action not in (*legal,"Auto") or d.otherwise not in (*legal,"Auto"): raise ValueError("Invalid deviation action.")
        if d.section=="Play" and d.hand not in PAIR_ROWS and (d.action in ("P","T") or d.otherwise in ("P","T")): raise ValueError("Split / total fallback requires a pair row.")
    for tc,chart in c.strategy.items():
        if tc not in COUNTS: raise ValueError("Invalid strategy count.")
        for row, cols in chart.items():
            if row not in ALL_ROWS: raise ValueError("Invalid strategy row.")
            for up, action in cols.items():
                if up not in UPCARDS or action not in ACTIONS or (row not in PAIR_ROWS and action in ("P","Rp","T")):
                    raise ValueError(f"Invalid decision {action!r} for {row} vs {up}.")

def allowed_double(cards: list[str], rules: Rules, from_split=False) -> bool:
    if len(cards)!=2 or (from_split and not rules.das): return False
    total,_=hand_total(cards)
    return rules.double_rule==DOUBLE_RULES[0] or (9<=total<=11 if rules.double_rule==DOUBLE_RULES[1] else 10<=total<=11)

def basic_strategy_table(h17=True,das=True,double_rule=DOUBLE_RULES[0],surrender=True,decks=6,procedure=PROCEDURES[0],dbj_original_only=True) -> Chart:
    """Total-dependent baseline; fewer-deck and no-peek charts are approximations.
    Pair action T delegates to the total row; Rp is surrender then split."""
    chart={r:{u:"H" for u in UPCARDS} for r in ALL_ROWS}
    for u in UPCARDS:
        d=RANK_VALUE[u]
        for n in range(4,21):
            a="H"
            if n>=17 or (13<=n<=16 and d<=6) or (n==12 and (3 if decks==1 else 4)<=d<=6): a="S"
            if n==11 and (d<=10 or h17 or decks<=2): a="D"
            if n==10 and d<=9: a="D"
            if n==9 and (2 if decks==1 else 3)<=d<=6: a="D"
            if n==8 and decks==1 and d in (5,6): a="D"
            if surrender:
                if n==16 and (d in (10,11) or (decks>=4 and d==9)): a="R"
                if n==15 and ((d==10 and decks>=2) or (d==11 and h17)): a="R"
                if n==17 and d==11 and h17: a="Rs"
            if a=="D" and double_rule!=DOUBLE_RULES[0] and not (9<=n<=11 if double_rule==DOUBLE_RULES[1] else 10<=n<=11): a="H"
            chart[f"H{n}"][u]=a
        for n in range(12,21):
            a="H"
            if n==12 and decks==1 and d in (5,6): a="D"
            if n in (13,14) and d in (5,6): a="D"
            if n in (15,16) and (4 if decks>=4 else 3)<=d<=6: a="D"
            if n==17 and (3 if decks>=4 else 2)<=d<=6: a="D"
            if n==18:
                a="Ds" if (2 if h17 or decks<=2 else 3)<=d<=6 else "S" if d in (2,7,8) else "H"
            if n==19: a="Ds" if (d==6 and (h17 or decks==1)) else "S"
            if n==20: a="S"
            if double_rule!=DOUBLE_RULES[0] and a in ("D","Ds"): a="H" if a=="D" else "S"
            chart[f"S{n}"][u]=a
        for p in UPCARDS:
            a="T"
            if p in ("2","3") and (2 if das else 4)<=d<=7: a="P"
            if p=="4" and das and d in (5,6): a="P"
            if p=="6" and (2 if das else 3)<=d<=6: a="P"
            if p=="7" and 2<=d<=7: a="P"
            if p=="8" or p=="A": a="P"
            if p=="9" and d in (2,3,4,5,6,8,9): a="P"
            if p=="8" and surrender and h17 and d==11 and (decks>=4 or (decks==2 and not das)): a="Rp"
            chart[f"P{p}"][u]=a
        # Approximate no-peek/all-bets-lost adjustments: avoid additional exposure
        # to possible natural, except split aces against a ten.
        if procedure!=PROCEDURES[0] and not dbj_original_only and d in (10,11):
            if chart["H11"][u]=="D": chart["H11"][u]="H"
            if d==11: chart["PA"][u]="T"
            chart["P8"][u]="T"
    return chart

def baseline_for(r:Rules)->Chart:
    return basic_strategy_table(r.h17,r.das,r.double_rule,r.surrender,r.decks,r.procedure,r.dbj_original_only)

def single_deck_chart(r:Rules)->Chart:
    """Total-dependent single-deck strategy, adjusted for H17/S17, DAS and LS.
    Reference: https://blackjackcoach.net/basic-strategy/single-deck/
    Uncommon no-peek and restricted-doubling rules remain approximations.
    For other deck counts, use the existing deck-aware baseline.
    """
    b=baseline_for(r)
    if r.decks!=1: return b
    b["H12"]["3"]="H"
    b["S18"]["2"]="S"
    b["S18"]["A"]="H" if r.h17 else "S"
    unrestricted=r.double_rule==DOUBLE_RULES[0]
    for total in ("S13","S14"):
        b[total]["4"]="D" if unrestricted else "H"
    # Single-deck pair rules, with legal total fallback if splitting is unavailable.
    b["P2"]["3"]="P"
    b["P3"]["8"]="P" if r.das else "T"
    b["P4"]["4"]="P" if r.das else "T"
    b["P6"]["2"]="P"
    b["P6"]["7"]="P" if r.das else "T"
    b["P7"]["8"]="P" if r.das else "T"
    b["P7"]["10"]="Rs" if r.surrender else "S"
    b["P7"]["A"]="R" if r.surrender and r.h17 else "T"
    b["P9"]["A"]="P" if r.h17 and r.das and (r.procedure==PROCEDURES[0] or r.dbj_original_only) else "T"
    return b

def effective_chart(r: Rules, c:SimConfig, tc:int)->Chart:
    b=baseline_for(r)
    for row,cols in c.strategy.get(tc,{}).items(): b[row].update(cols)
    return b

def take_insurance(c:SimConfig,true:float,rc:float,bucket:int)->bool:
    if c.insurance_mode=="Never": return False
    if c.insurance_mode=="Legacy buckets": return bucket in c.insurance
    return count_value(c.insurance_basis,true,rc,bucket,c.count_mode)>=c.insurance_threshold

class StrategyPlan:
    """Compiled lookup by hand/upcard. No per-decision chart copies."""
    def __init__(self,r:Rules,c:SimConfig):
        self.r=r; self.c=c
        self.base=bja_play_chart(r) if c.baseline==BASELINES[0] else single_deck_chart(r) if c.baseline==BASELINES[2] else baseline_for(r)
        self.index={}
        for d in c.deviations:
            if d.enabled: self.index.setdefault((d.section,d.hand,d.dealer),[]).append(d)
    def _apply(self,section,row,up,default,true,rc,bucket):
        for d in self.index.get((section,row,up),()):
            a=choose_threshold(d,true,rc,bucket,self.c.count_mode)
            if a!="Auto": default=a
        return default
    def playing(self,row,up,true,rc,bucket):
        a=self._apply("Play",row,up,self.base[row][up],true,rc,bucket)
        return self.c.strategy.get(bucket,{}).get(row,{}).get(up,a)
    def surrender(self,row,total_row,up,true,rc,bucket):
        # Pairs of 8s have their own surrender decision; never blindly apply hard-16 LS.
        if self.c.baseline==BASELINES[0]:
            original=row if row=="P8" else total_row
            a="Surrender" if bja_surrender(self.r,original,up) else "Play"
        else:
            a="Play" # legacy combined action handles its own fallback.
        if row!="P8":
            a=self._apply("Surrender",total_row,up,a,true,rc,bucket)
        if row!=total_row:
            a=self._apply("Surrender",row,up,a,true,rc,bucket)
        return a=="Surrender"
    def decision(self,hand,up,true,rc,bucket,can_split):
        r=self.r
        row=row_for_hand(hand.cards)
        total_row=row_for_hand(hand.cards,can_split=False)
        can_surrender=r.surrender and not hand.from_split and len(hand.cards)==2
        if can_surrender and self.surrender(row,total_row,up,true,rc,bucket): return "R"
        a=self.playing(row,up,true,rc,bucket)
        if a=="Rp": a="R" if can_surrender else "P"
        if a=="T" or (a=="P" and not can_split): a=self.playing(total_row,up,true,rc,bucket)
        if hand.split_aces: return "P" if a=="P" and can_split else "S"
        if a=="P": return "P" if can_split else "H"
        if a in ("D","Ds") and not allowed_double(hand.cards,r,hand.from_split): return "H" if a=="D" else "S"
        if a in ("R","Rs") and not can_surrender: return "H" if a=="R" else "S"
        return a

def preview_chart(r:Rules,c:SimConfig,true:float,rc:float,initial:bool=True)->Chart:
    """Show legal actions for hypothetical totals, including initial-hand LS."""
    plan=StrategyPlan(r,c)
    bucket=true_count_bucket(true if c.count_mode=="True count" else rc,c.rounding)
    out={}
    for row in ALL_ROWS:
        if row[0]=="P":
            p=row[1:]; cards=[p,p]; totalrow=row_for_hand(cards,False)
        else:
            n=int(row[1:]); totalrow=row
            # Representative hands aren't needed for legal total-based fallback.
            cards=None
        cols={}
        for up in UPCARDS:
            if initial and r.surrender and plan.surrender(row,totalrow,up,true,rc,bucket):
                a="R"
            else:
                a=plan.playing(row,up,true,rc,bucket)
                if a=="Rp": a="R" if initial and r.surrender else "P"
                if a=="T" or (a=="P" and (not initial or row[0]!="P")):
                    a=plan.playing(totalrow,up,true,rc,bucket)
                if a in ("D","Ds"):
                    n=hand_total(cards)[0] if cards else int(row[1:])
                    legal=initial and (r.double_rule==DOUBLE_RULES[0] or (9<=n<=11 if r.double_rule==DOUBLE_RULES[1] else 10<=n<=11))
                    if not legal: a="H" if a=="D" else "S"
                if a in ("R","Rs") and not (initial and r.surrender): a="H" if a=="R" else "S"
            cols[up]=a
        out[row]=cols
    return out

class ShoeExhausted(RuntimeError): pass

class Shoe:
    def __init__(self, r:Rules,c:SimConfig,rng:random.Random,cards:list[str]|None=None):
        self.rules=r; self.cfg=c; self.rng=rng
        self.cards=[]; self.position=0; self.running_count=0.; self.hidden=0
        self.shuffle(cards)
    def shuffle(self,cards=None):
        self.cards=list(cards) if cards is not None else RANKS*(4*self.rules.decks)
        if cards is None: self.rng.shuffle(self.cards)
        self.position=0; self.running_count=float(self.cfg.initial_count); self.hidden=0
    def remaining(self): return len(self.cards)-self.position
    def need_shuffle(self): return self.remaining()<=self.rules.cut_cards
    def deal(self,exposed=True):
        if not self.remaining():
            raise ShoeExhausted("Shoe exhausted during a round.")
        c=self.cards[self.position]; self.position+=1
        if exposed: self.running_count+=self.cfg.count_tags[c]
        else: self.hidden+=1
        return c
    def expose(self,c):
        if self.hidden<=0: raise RuntimeError("No hidden card to expose.")
        self.hidden-=1; self.running_count+=self.cfg.count_tags[c]
    def true_count(self):
        remaining=self.remaining()+(self.hidden if self.cfg.divisor=="Unseen cards" else 0)
        return self.running_count*52/deck_denominator_cards(remaining,self.cfg.deck_rounding)
    def bucket(self):
        x=self.true_count() if self.cfg.count_mode=="True count" else self.running_count
        return true_count_bucket(x,self.cfg.rounding)

@dataclass
class Hand:
    cards:list[str]
    wager:float
    root:int
    from_split:bool=False
    split_aces:bool=False
    surrender:bool=False
    @property
    def is_natural(self): return not self.from_split and natural(self.cards)

@dataclass(slots=True)
class RoundResult:
    profit:float=0.
    initial_action:float=0.
    main_action:float=0.
    insurance_action:float=0.
    insurance_profit:float=0.
    wins:int=0
    losses:int=0
    pushes:int=0
    finals:int=0
    splits:int=0
    doubles:int=0
    surrenders:int=0
    blackjacks:int=0
    decision_counts:dict[tuple[int,str,str,str],int]=field(default_factory=dict)
    @property
    def action(self): return self.main_action+self.insurance_action

def settle_hand(player_cards,dealer_cards,wager,natural=False,blackjack_pay=1.5):
    p=hand_total(player_cards)[0]; d=hand_total(dealer_cards)[0]
    if len(dealer_cards)==2 and d==21: return 0. if natural else -wager
    if natural: return wager*blackjack_pay
    if p>21: return -wager
    return wager if d>21 or p>d else -wager if p<d else 0.

def dealer_play(shoe: Shoe,up,hole,h17:bool):
    cards=[up,hole]
    while True:
        n,soft=hand_total(cards)
        if n<17 or (n==17 and soft and h17): cards.append(shoe.deal())
        else: return cards

def choose_action(hand:Hand,up:str,r:Rules,chart:Chart,can_split:bool)->str:
    pair=len(hand.cards)==2 and card_value(hand.cards[0])==card_value(hand.cards[1])
    row=row_for_hand(hand.cards,can_split=pair)
    total_row=row_for_hand(hand.cards,can_split=False)
    a=chart[row][up]
    can_surrender=r.surrender and not hand.from_split and len(hand.cards)==2
    if a=="Rp": a="R" if can_surrender else "P"
    if a=="T" or (a=="P" and not can_split): a=chart[total_row][up]
    if hand.split_aces: return "P" if a=="P" and can_split else "S"
    if a=="P": return "P" if can_split else "H"
    if a in ("D","Ds") and not allowed_double(hand.cards,r,hand.from_split): return "H" if a=="D" else "S"
    if a in ("R","Rs") and not can_surrender: return "H" if a=="R" else "S"
    return a

def play_round(shoe:Shoe,r:Rules,c:SimConfig,charts:dict[int,Chart],bet:float,trace=False)->RoundResult:
    """One table round, with split siblings dealt sequentially, not in advance."""
    n=r.hands_at_once
    result=RoundResult(initial_action=bet*n,main_action=bet*n)
    first=[shoe.deal() for _ in range(n)]
    up=shoe.deal()
    hands=[Hand([first[i],shoe.deal()],bet,i) for i in range(n)]
    hole=shoe.deal(False) if r.procedure!=PROCEDURES[2] else None
    key=pair_code(up)
    insurance=(bet*n/2 if up=="A" and take_insurance(c,shoe.true_count(),shoe.running_count,shoe.bucket()) else 0.)
    result.insurance_action=insurance
    dealer_bj=hole is not None and natural([up,hole])
    def record(p,w):
        result.profit+=p
        if w<=0: return
        result.finals+=1
        if p>0: result.wins+=1
        elif p<0: result.losses+=1
        else: result.pushes+=1
    result.blackjacks=sum(h.is_natural and bet>0 for h in hands)
    if r.procedure==PROCEDURES[0] and dealer_bj:
        shoe.expose(hole)
        for h in hands: record(0. if h.is_natural else -bet,bet)
        result.insurance_profit=2*insurance; result.profit+=result.insurance_profit
        return result

    # Insurance is purchased before the peek; its loss on a non-natural is
    # accounted for when all hands have ended, independently of the main wager.
    q=deque(hands); completed=[]; created=[1]*n
    while q:
        h=q.popleft()
        if len(h.cards)==1: h.cards.append(shoe.deal())
        while hand_total(h.cards)[0]<21:
            pair=len(h.cards)==2 and card_value(h.cards[0])==card_value(h.cards[1])
            same_rank=not pair or h.cards[0]==h.cards[1]
            can_split=pair and (r.split_mixed_tens or same_rank) and created[h.root]<r.max_hands and (not h.split_aces or r.rsa)
            tc=shoe.bucket()
            a=charts.decision(h,key,shoe.true_count(),shoe.running_count,tc,can_split) if isinstance(charts,StrategyPlan) else choose_action(h,key,r,charts[tc],can_split)
            if trace:
                k=(tc,row_for_hand(h.cards),key,a)
                result.decision_counts[k]=result.decision_counts.get(k,0)+1
            if a=="P":
                a_card,b_card=h.cards
                q.appendleft(Hand([b_card],h.wager,h.root,True,b_card=="A"))
                q.appendleft(Hand([a_card],h.wager,h.root,True,a_card=="A"))
                created[h.root]+=1; result.main_action+=h.wager; result.splits+=int(bet>0)
                break
            if a=="S":
                completed.append(h); break
            if a in ("R","Rs"):
                h.surrender=True; result.surrenders+=int(bet>0); completed.append(h); break
            if a in ("D","Ds"):
                result.main_action+=h.wager; h.wager*=2; result.doubles+=int(bet>0)
                h.cards.append(shoe.deal()); completed.append(h); break
            if a!="H": raise RuntimeError(f"Unresolved action {a}")
            h.cards.append(shoe.deal())
        else:
            completed.append(h)
    # A no-peek procedure must check dealer blackjack even if all players
    # bust/surrender, to settle surrender, original-bet protection and insurance.
    if hole is None: hole=shoe.deal(False)
    dealer_bj=natural([up,hole])
    if dealer_bj:
        shoe.expose(hole)
        if r.dbj_original_only and r.procedure!=PROCEDURES[0]:
            # OBO convention: ALL supplementary main wagers are returned,
            # including on busted split/doubled hands. One main loss per root.
            # Outcomes are attributed to first settled child; others are refunds.
            lost=set()
            for h in completed:
                p=0. if h.is_natural or h.root in lost else -bet
                lost.add(h.root); record(p,h.wager)
        else:
            for h in completed: record(0. if h.is_natural else -h.wager,h.wager)
    else:
        live=any(not h.surrender and not h.is_natural and hand_total(h.cards)[0]<=21 for h in completed)
        if live or r.reveal_unused_hole or r.procedure!=PROCEDURES[0]:
            shoe.expose(hole)
        dealer=dealer_play(shoe,up,hole,r.h17) if live else [up,hole]
        for h in completed:
            p=-h.wager/2 if h.surrender else settle_hand(h.cards,dealer,h.wager,h.is_natural,r.blackjack_pay)
            record(p,h.wager)
    result.insurance_profit=2*insurance if dealer_bj else -insurance
    result.profit+=result.insurance_profit
    return result

def _sigma_and_se(clusters,profits,n,mean):
    """Estimate long-run per-round variance from independent shuffled-shoe clusters."""
    k=len(clusters)
    if k>=2:
        v=k/(k-1)*sum((p-mean*size)**2 for p,size in clusters)/n
    else:
        v=statistics.variance(profits) if n>1 else 0.
    return math.sqrt(max(0.,v)),k

# ==========================================================================
# HIGH-THROUGHPUT SIMULATION CORE
# ==========================================================================
# Numeric ranks retain the original shuffled ordering and distinguish mixed
# ten-value pairs. The reference Shoe/play_round functions remain available
# for fixed-shoe testing and auditability.
_VALUES = (0, 0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 10, 10, 1)
_UP_INDEX = (0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 8, 8, 8, 9)
_RANK_INDEX = dict(zip(RANKS, range(2, 15)))
_HARD_ROW = tuple(max(4, min(20, n))-4 for n in range(32))
_SOFT_ROW = tuple(17+max(12, min(20, n))-12 for n in range(32))
_PAIR_OFFSET = 26
MAX_ROUNDS = 100_000_000

class _FastShoe:
    __slots__ = ("rng", "template", "cards", "size", "position", "running_count",
                 "hidden", "tags", "initial", "unseen", "true_mode", "rounding", "denominators")
    def __init__(self, r, c, rng):
        self.rng = rng
        self.template = list(range(2, 15)) * (4*r.decks)
        self.size = len(self.template)
        self.tags = (0., 0., *(c.count_tags[k] for k in RANKS))
        self.initial = float(c.initial_count)
        self.unseen = c.divisor == "Unseen cards"
        self.true_mode = c.count_mode == "True count"
        self.rounding = ROUNDING.index(c.rounding)
        # One lookup per true-count calculation; a shoe has at most 416 cards.
        self.denominators=tuple(deck_denominator_cards(n,c.deck_rounding) for n in range(self.size+1))
        self.shuffle()
    def shuffle(self):
        self.cards = self.template.copy()
        self.rng.shuffle(self.cards)
        self.position = 0
        self.running_count = self.initial
        self.hidden = 0
    def deal(self, exposed=True):
        pos = self.position
        if pos >= self.size:
            raise ShoeExhausted("Shoe exhausted during a round.")
        card = self.cards[pos]
        self.position = pos+1
        if exposed:
            self.running_count += self.tags[card]
        else:
            self.hidden += 1
        return card
    def expose(self, card):
        if self.hidden <= 0:
            raise RuntimeError("No hidden card to expose.")
        self.hidden -= 1
        self.running_count += self.tags[card]
    def true_count(self):
        n = self.size-self.position+(self.hidden if self.unseen else 0)
        return self.running_count*52/self.denominators[n]
    def bucket(self, true=None):
        x = (self.true_count() if true is None else true) if self.true_mode else self.running_count
        # Clamp before conversion to keep arbitrarily high counts in the tail bins.
        if x >= 10: return 10
        if x <= -10: return -10
        if self.rounding == 0: return int(x)
        if self.rounding == 1: return math.floor(x)
        return int(math.copysign(math.floor(abs(x)+0.5),x))

class _FastPlan:
    """Compile chart cells and ordered thresholds once; common static cells
    need no count calculation at all. Dynamic cells retain raw TC/RC semantics."""
    __slots__ = ("play", "surr", "insurance", "true_mode", "changed")
    def __init__(self, r, c):
        self.changed=False
        ref = StrategyPlan(r,c)
        self.true_mode = c.count_mode == "True count"
        def basis_index(basis):
            return 0 if basis=="True count" or (basis=="Selected count" and self.true_mode) else 2 if basis=="Integer bucket" else 1
        def rules(section,row,up):
            return tuple((basis_index(d.basis),OPS[d.comparison],d.index,d.action,d.otherwise)
                         for d in ref.index.get((section,row,up),()))
        play=[]; surr=[]
        for row in ALL_ROWS:
            for up in UPCARDS:
                base=ref.base[row][up]
                dev=rules("Play",row,up)
                overrides=tuple(c.strategy.get(tc,{}).get(row,{}).get(up) for tc in COUNTS)
                play.append((base,dev,overrides if any(x is not None for x in overrides) else None)
                            if dev or any(x is not None for x in overrides) else base)
                # Surrender is evaluated only for initial hands. Build the
                # combination of total and pair rules with original precedence.
                if row.startswith("P"):
                    totalrow=row_for_hand([row[1:],row[1:]],False)
                else:
                    totalrow=row
                orig=row if row=="P8" else totalrow
                base="Surrender" if c.baseline==BASELINES[0] and bja_surrender(r,orig,up) else "Play"
                dev=(() if row=="P8" else rules("Surrender",totalrow,up)) + (rules("Surrender",row,up) if row!=totalrow else ())
                surr.append((base,dev,None) if dev else base)
        self.play=tuple(play); self.surr=tuple(surr)
        if c.insurance_mode == "Never": self.insurance = None
        elif c.insurance_mode == "Legacy buckets": self.insurance = (2, frozenset(c.insurance))
        else: self.insurance=(basis_index(c.insurance_basis),c.insurance_threshold)
    def resolve(self,cell, shoe):
        if isinstance(cell,str): return cell
        a,rules,overrides=cell
        # Only dynamic chart cells calculate these values.
        tc=shoe.true_count(); rc=shoe.running_count; bucket=shoe.bucket(tc)
        vals=(tc,rc,bucket)
        for idx,op,index,yes,no in rules:
            x=yes if op(vals[idx],index) else no
            if x!="Auto": a=x
        if overrides is not None:
            x=overrides[bucket+10]
            if x is not None: a=x
        if a!=cell[0]: self.changed=True
        return a
    def insured(self, shoe):
        if self.insurance is None: return False
        basis,threshold=self.insurance
        if isinstance(threshold,frozenset): return shoe.bucket() in threshold
        value=shoe.true_count() if basis==0 else shoe.running_count if basis==1 else shoe.bucket()
        return value>=threshold

def _fast_round(shoe, r, plan, bet):
    """Exact round simulation without repeated list scans or hand allocations."""
    n=r.hands_at_once
    rr=RoundResult(initial_action=bet*n,main_action=bet*n)
    deal=shoe.deal; expose=shoe.expose
    positive=bet>0
    # The dealing order, including deferred split siblings, matches play_round.
    if n==1:
        # The initial deal is guaranteed to fit by the cut-card guard.
        pos=shoe.position; cards=shoe.cards; tags=shoe.tags
        if pos+3>shoe.size: raise ShoeExhausted()
        a=cards[pos]; up=cards[pos+1]; b=cards[pos+2]
        shoe.running_count=shoe.running_count+tags[a]+tags[up]+tags[b]
        shoe.position=pos+3
        hands=[(a,b,0,bet,False,False)]
    else:
        first=[deal() for _ in range(n)]
        up=deal()
        hands=[(a,deal(),i,bet,False,False) for i,a in enumerate(first)]
    dv=_VALUES[up]; u=_UP_INDEX[up]
    hole=deal(False) if r.procedure!=PROCEDURES[2] else 0
    insurance=bet*n/2 if up==14 and plan.insured(shoe) else 0.
    rr.insurance_action=insurance
    dealer_bj=bool(hole and dv+_VALUES[hole]==11 and (up==14 or hole==14))
    def record(p,w):
        rr.profit+=p
        if w<=0: return
        rr.finals+=1
        if p>0: rr.wins+=1
        elif p<0: rr.losses+=1
        else: rr.pushes+=1
    if positive:
        for a,b,_,_,_,_ in hands:
            if (a==14 or b==14) and _VALUES[a]+_VALUES[b]==11: rr.blackjacks+=1
    if r.procedure==PROCEDURES[0] and dealer_bj:
        expose(hole)
        for a,b,*_ in hands:
            record(0. if _VALUES[a]+_VALUES[b]==11 and (a==14 or b==14) else -bet,bet)
        rr.insurance_profit=2*insurance
        rr.profit+=rr.insurance_profit
        return rr
    pending=hands; pending.reverse(); completed=[]; created=[1]*n; live=False
    play=plan.play; surr=plan.surr; resolve=plan.resolve
    unrestricted=r.double_rule==DOUBLE_RULES[0]
    min_double=9 if r.double_rule==DOUBLE_RULES[1] else 10
    while pending:
        a,b,root,wager,split,split_aces=pending.pop()
        if not b: b=deal()
        av=_VALUES[a]; bv=_VALUES[b]
        hard=av+bv; ace=(a==14 or b==14); size=2
        soft=ace and hard<=11
        total=hard+10 if soft else hard
        natural_hand=not split and total==21
        surrendered=False; did_split=False
        while total<21:
            totalrow=_SOFT_ROW[total] if soft else _HARD_ROW[total]
            pair=size==2 and av==bv
            row=(_PAIR_OFFSET+_UP_INDEX[a]) if pair else totalrow
            idx=row*10+u
            can_split=pair and (r.split_mixed_tens or a==b) and created[root]<r.max_hands and (not split_aces or r.rsa)
            can_surrender=r.surrender and not split and size==2
            if can_surrender:
                ls=surr[idx]
                if type(ls) is not str: ls=resolve(ls,shoe)
            if can_surrender and ls=="Surrender":
                action="R"
            else:
                action=play[idx]
                if type(action) is not str: action=resolve(action,shoe)
                if action=="Rp": action="R" if can_surrender else "P"
                if action=="T" or (action=="P" and not can_split):
                    action=resolve(play[totalrow*10+u],shoe)
                if split_aces: action="P" if action=="P" and can_split else "S"
                elif action=="P" and not can_split: action="H"
                elif action in ("D","Ds") and (size!=2 or (split and not r.das) or (not unrestricted and not min_double<=total<=11)):
                    action="H" if action=="D" else "S"
                elif action in ("R","Rs") and not can_surrender:
                    action="H" if action=="R" else "S"
            if action=="P":
                pending.append((b,0,root,wager,True,b==14))
                pending.append((a,0,root,wager,True,a==14))
                created[root]+=1; rr.main_action+=wager; rr.splits+=positive
                did_split=True; break
            if action=="S": break
            if action in ("R","Rs"):
                surrendered=True; rr.surrenders+=positive; break
            double=action in ("D","Ds")
            if double:
                rr.main_action+=wager; wager*=2; rr.doubles+=positive
            elif action!="H":
                raise RuntimeError(f"Unresolved action {action}")
            card=deal(); hard+=_VALUES[card]; ace=ace or card==14; size+=1
            soft=ace and hard<=11
            total=hard+10 if soft else hard
            if double: break
        if not did_split:
            completed.append((total,wager,root,natural_hand,surrendered))
            if not surrendered and not natural_hand and total<=21: live=True
    if not hole: hole=deal(False)
    dealer_hard=dv+_VALUES[hole]; dealer_ace=up==14 or hole==14
    dealer_bj=dealer_hard==11 and dealer_ace
    if dealer_bj:
        expose(hole)
        if r.dbj_original_only and r.procedure!=PROCEDURES[0]:
            lost=set()
            for total,wager,root,nat,surrendered in completed:
                p=0. if nat or root in lost else -bet
                lost.add(root); record(p,wager)
        else:
            for total,wager,root,nat,surrendered in completed: record(0. if nat else -wager,wager)
    else:
        if live or r.reveal_unused_hole or r.procedure!=PROCEDURES[0]: expose(hole)
        soft=dealer_ace and dealer_hard<=11
        d=dealer_hard+10 if soft else dealer_hard
        if live:
            while d<17 or (d==17 and soft and r.h17):
                card=deal(); dealer_hard+=_VALUES[card]; dealer_ace=dealer_ace or card==14
                soft=dealer_ace and dealer_hard<=11
                d=dealer_hard+10 if soft else dealer_hard
        for p,wager,root,nat,sur in completed:
            profit=(-wager/2 if sur else wager*r.blackjack_pay if nat else -wager if p>21
                    else wager if d>21 or p>d else -wager if p<d else 0.)
            record(profit,wager)
    rr.insurance_profit=2*insurance if dealer_bj else -insurance
    rr.profit+=rr.insurance_profit
    return rr

class _ShoeMoments:
    """Bounded-memory, centered bivariate Welford moments across shoes."""
    __slots__=("k","mean_p","mean_n","m2_p","m2_n","cov")
    def __init__(self):
        self.k=0; self.mean_p=self.mean_n=self.m2_p=self.m2_n=self.cov=0.
    def add(self, p, n):
        self.k+=1
        dp=p-self.mean_p; dn=n-self.mean_n
        self.mean_p+=dp/self.k; self.mean_n+=dn/self.k
        self.m2_p+=dp*(p-self.mean_p)
        self.m2_n+=dn*(n-self.mean_n)
        self.cov+=dp*(n-self.mean_n)
    def sigma(self, n, mean, single_shoe_profits):
        if self.k>=2:
            # Sum of squared (shoe P&L - global mean * shoe size).
            residual=self.mean_p-mean*self.mean_n
            ss=self.m2_p-2*mean*self.cov+mean*mean*self.m2_n+self.k*residual*residual
            return math.sqrt(max(0., self.k/(self.k-1)*ss/n))
        return math.sqrt(statistics.variance(single_shoe_profits)) if n>1 else 0.

def compare_bja(r,c,progress=None):
    """Matched-shoe estimates. Insurance changes payouts, never card consumption."""
    validate(r,c)
    if c.baseline!=BASELINES[0]: raise ValueError("Select the BJA baseline.")
    basic=replace(c,deviations=[],strategy={})
    full_plan=_FastPlan(r,c); basic_plan=_FastPlan(r,basic)
    full=_FastShoe(r,c,random.Random(c.seed))
    other=_FastShoe(r,basic,random.Random(c.seed))
    limit=max(r.cut_cards,2*r.hands_at_once+1)
    bets=c.bets; rate=r.rounds_per_hour
    k=nf=nb=voids=0; pf=pb=ins=0.
    # Cross-products for paired shoe residuals, constant memory.
    cross=[[0.]*4 for _ in range(4)]
    tick=0
    while min(nf,nb)<c.rounds:
        if k: full.shuffle()
        other.cards=full.cards
        other.position=other.hidden=0; other.running_count=other.initial
        x=y=0.; u=v=0
        while full.size-full.position>limit:
            u+=1
            same=(full.position==other.position and full.hidden==other.hidden and
                  full.running_count==other.running_count)
            full_plan.changed=False
            try:
                rr=_fast_round(full,r,full_plan,bets[full.bucket()])
            except ShoeExhausted:
                voids+=1
                break
            x+=rr.profit
            # Reuse only rounds that began identically and never selected
            # a non-baseline chart cell. Otherwise replay from the saved state.
            if same and not full_plan.changed:
                other.position=full.position; other.hidden=full.hidden
                other.running_count=full.running_count
                v+=1; y+=rr.profit-rr.insurance_profit; ins+=rr.insurance_profit
            elif other.size-other.position>limit:
                v+=1
                try:
                    b=_fast_round(other,r,basic_plan,bets[other.bucket()])
                    y+=b.profit-b.insurance_profit; ins+=b.insurance_profit
                except ShoeExhausted: voids+=1
        while other.size-other.position>limit:
            v+=1
            try:
                b=_fast_round(other,r,basic_plan,bets[other.bucket()])
                y+=b.profit-b.insurance_profit; ins+=b.insurance_profit
            except ShoeExhausted:
                voids+=1
                break
        nf+=u; nb+=v; pf+=x; pb+=y; k+=1
        values=(x,u,y,v)
        for i,a in enumerate(values):
            for j in range(i+1): cross[i][j]+=a*values[j]
        pct=min(100,100*min(nf,nb)//c.rounds)
        if progress and pct>tick: progress(pct/100); tick=pct
    f=pf/nf; b=pb/nb; delta=(f-b)*rate
    ci=None
    if k>=30:
        # Influence of shoe i: (profit_f - f*n_f)/N_f - (profit_b - b*n_b)/N_b.
        w=(1/nf,-f/nf,-1/nb,b/nb)
        var=math.fsum(cross[i][j]*w[i]*w[j]*(1 if i==j else 2)
                      for i in range(4) for j in range(i+1))
        half=1.96*rate*math.sqrt(max(0.,var)*k/(k-1))
        ci=(delta-half,delta+half)
    return dict(basic=b*rate,insured=(pb+ins)/nb*rate,full=f*rate,delta=delta,
                ci=ci,shoes=k,basic_n=nb,full_n=nf,voids=voids)

def run_simulation(rules:Rules,cfg:SimConfig,progress:Callable[[float],None]|None=None)->dict:
    validate(rules,cfg)
    r,c=rules,cfg
    plan=_FastPlan(r,c)
    shoe=_FastShoe(r,c,random.Random(c.seed))
    # 21 fixed bins plus one first-shoe fallback sample (at most 416 rounds).
    bins=[[0,0,0.,0.,0.] for _ in COUNTS]
    moments=_ShoeMoments(); first_shoe_profits=[]
    shoe_profit=0.; shoe_size=0; main=initial=insurance=insurance_profit=0.
    active=shuffles=void_rounds=early_shuffles=cut_shuffles=0
    wins=losses=pushes=finals=splits=doubles=surrenders=blackjacks=0
    sample=[]; cumulative=0.; interval=max(1,c.rounds//500)
    cut=r.cut_cards; minimum=2*r.hands_at_once+2
    n=c.rounds; bets=tuple(c.bets[tc] for tc in COUNTS)
    bucket=shoe.bucket; shuffle=shoe.shuffle; play=_fast_round
    for i in range(n):
        remaining=shoe.size-shoe.position
        cut_reached=cut>0 and remaining<=cut
        if cut_reached or remaining<minimum:
            if shoe_size: moments.add(shoe_profit,shoe_size); first_shoe_profits.clear()
            shoe_size=0; shoe_profit=0.
            shuffle(); shuffles+=1
            if cut_reached: cut_shuffles+=1
            else: early_shuffles+=1
        tc=bucket(); ix=tc+10; wager=bets[ix]
        exhausted=False
        try:
            rr=play(shoe,r,plan,wager)
        except ShoeExhausted:
            rr=RoundResult(); void_rounds+=1; exhausted=True
        played=wager>0 and not exhausted
        active+=played
        wins+=rr.wins; losses+=rr.losses; pushes+=rr.pushes; finals+=rr.finals
        splits+=rr.splits; doubles+=rr.doubles; surrenders+=rr.surrenders; blackjacks+=rr.blackjacks
        initial+=rr.initial_action; main+=rr.main_action; insurance+=rr.insurance_action; insurance_profit+=rr.insurance_profit
        p=rr.profit; cumulative+=p; shoe_profit+=p; shoe_size+=1
        if moments.k==0: first_shoe_profits.append(p)
        b=bins[ix]; b[0]+=1; b[1]+=played; b[2]+=rr.initial_action
        b[3]+=rr.main_action+rr.insurance_action; b[4]+=p
        if exhausted and i+1<n:
            moments.add(shoe_profit,shoe_size); first_shoe_profits.clear()
            shoe_profit=0.; shoe_size=0
            shuffle(); shuffles+=1; early_shuffles+=1
        if (i+1)%interval==0 or i+1==n:
            sample.append((i+1,cumulative))
            if progress: progress((i+1)/n)
    if shoe_size: moments.add(shoe_profit,shoe_size)
    mean=cumulative/n; rate=r.rounds_per_hour
    sigma=moments.sigma(n,mean,first_shoe_profits); k=moments.k
    stats=dict(wins=wins,losses=losses,pushes=pushes,finals=finals,splits=splits,doubles=doubles,surrenders=surrenders,blackjacks=blackjacks)
    buckets={tc:dict(zip(("rounds","active_rounds","initial_action","action","profit"),b)) for tc,b in zip(COUNTS,bins)}
    ev=mean*rate; sd_hour=sigma*math.sqrt(rate); se=sigma/math.sqrt(n)*rate
    def loss_probability(hours):
        if sd_hour==0: return float(ev<0)
        return .5*math.erfc(ev*math.sqrt(hours)/(sd_hour*math.sqrt(2)))
    return {"rounds":n,"initial_hands":n*r.hands_at_once,"active_rounds":active,
            "active_initial_hands":active*r.hands_at_once,"total_profit":cumulative,
            "ev_per_round":mean,"ev_per_player_spot":mean/r.hands_at_once,
            "ev_per_hour":ev,"rounds_per_hour":rate,"hourly_sd":sd_hour,"ev_hour_ci_low":ev-1.96*se,
            "ev_hour_ci_high":ev+1.96*se,"standard_error_hour":se,"shoe_clusters":k,
            "initial_action":initial,"main_action":main,"insurance_action":insurance,
            "insurance_profit":insurance_profit,"total_wagered":main+insurance,
            "avg_initial_bet":initial/(active*r.hands_at_once) if active else 0.,
            "avg_wager_per_round":(main+insurance)/n,
            "return_on_initial":cumulative/initial if initial else None,
            "return_on_action":cumulative/(main+insurance) if main+insurance else None,
            "shuffles":shuffles,"cut_shuffles":cut_shuffles,"early_shuffles":early_shuffles,"void_rounds":void_rounds,"by_count":buckets,"profit_path":sample,
            "loss_probability_by_hours":{h:loss_probability(h) for h in (1,10,100)},
            **stats}

# ==========================================================================
# SETTINGS
# ==========================================================================
from dataclasses import asdict
import json

VERSION=4
def dump_settings(r:Rules,c:SimConfig)->str:
    data=asdict(c); data["insurance"]=sorted(c.insurance)
    rules=asdict(r); rules["cards_remaining"]=r.cut_cards
    return json.dumps({"version":VERSION,"rules":rules,"simulation":data},indent=2,sort_keys=True,allow_nan=False)

def load_settings(raw:bytes|str)->tuple[Rules,SimConfig]:
    if len(raw)>2_000_000: raise ValueError("Settings file exceeds 2 MB.")
    try:
        z=json.loads(raw,parse_constant=lambda x: (_ for _ in ()).throw(ValueError("Non-finite number.")))
        if z["version"] not in (2,3,VERSION): raise ValueError("Unsupported settings version.")
        r=Rules(**z["rules"]); data=z["simulation"]
        data["bets"]={int(k):float(v) for k,v in data["bets"].items()}
        data["strategy"]={int(k):v for k,v in data["strategy"].items()}
        data["insurance"]=set(data["insurance"])
        if z["version"]==2:
            data.update(baseline=BASELINES[1],deviations=[],insurance_mode="Legacy buckets")
        data["deviations"]=[Deviation(**d) for d in data.get("deviations",[])]
        c=SimConfig(**data)
        validate(r,c)
    except (KeyError,TypeError,AttributeError,OverflowError,ValueError) as exc:
        raise ValueError(f"Could not load settings: {exc}") from exc
    return r,c

# ==========================================================================
# STREAMLIT INTERFACE
# ==========================================================================
if __name__ == "__main__":
    from copy import deepcopy
    from dataclasses import asdict, replace
    from html import escape
    import math
    import pandas as pd
    import streamlit as st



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
        if r is None or c is None:
            r,c=simulator_preset()
        for k,v in asdict(r).items(): S["rule_"+k]=v
        S.rule_cards_remaining=r.cut_cards
        S.rate_kind="Table rounds/hour"; S.rate_value=float(r.rounds_per_hour)
        S.sim_rounds=c.rounds; S.sim_seed=c.seed
        S.count_mode=c.count_mode; S.rounding=c.rounding; S.divisor=c.divisor; S.initial_count=float(c.initial_count)
        S.deck_rounding=c.deck_rounding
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
    if "deck_rounding" not in S: S.deck_rounding=DECK_ROUNDING[0]
    if "pending_settings" in S:
        r,c=S.pop("pending_settings"); initialize(r,c); S.pop("last_result",None); S.pop("comparison",None)
        S.notice="Settings loaded."
    if S.get("notice"): st.success(S.pop("notice"))

    def load_preset():
        r,c=simulator_preset(S.preset_choice)
        if S.preset_choice==PRESETS[1]:
            # No betting spread was specified for this strategy; retain the
            # user's last valid wager schedule instead of imposing one.
            c.bets=deepcopy(S.bet_values)
        S.pending_settings=r,c

    def reset_cut():
        S.rule_cards_remaining=S.rule_decks*13

    def change_rate_kind():
        if S.rate_kind=="Initial player hands/hour" and S.rate_value<1:
            S.rate_value=1.

    st.markdown('<div class="hero"><h1>Blackjack EV Simulator</h1><p>Version 3.5 &nbsp;·&nbsp; Threshold strategy &nbsp;·&nbsp; Shoe simulation</p></div>',unsafe_allow_html=True)

    with st.sidebar:
        st.header("Strategy presets")
        st.selectbox("Preset",PRESETS,key="preset_choice")
        st.button("Load preset",on_click=load_preset,width="stretch",
                  help="Load the selected rules and strategy and clear previous results. The father’s preset keeps your current wagers; the original preset restores the original settings.")
        if S.preset_choice==PRESETS[1]:
            st.caption("1 deck · 26 cards cut · A–9 +1 / 10–K −2 · RC insurance ≥ +4 · no playing deviations. Keeps your current wagers; other rules editable.")
        st.divider()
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
        st.number_input("Table rounds to simulate",min_value=1,max_value=MAX_ROUNDS,step=1_000,key="sim_rounds")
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
            deck_rounding=S.deck_rounding,
            baseline=S.baseline,deviations=deepcopy(S.deviations),insurance_mode=S.insurance_mode,
            insurance_threshold=float(S.insurance_threshold),insurance_basis=S.insurance_basis)

    bet_tab,count_tab,play_tab,run_tab,settings_tab=st.tabs(["Betting & insurance","Counting","Strategy & deviations","Simulation & results","Save / load"])

    with bet_tab:
        st.subheader(f"Betting breakpoints · {S.count_mode}")
        st.caption("Wagers use the count before the deal. Insurance uses its own count basis after visible cards are dealt.")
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
        st.selectbox("Deck estimation (round remaining decks)",DECK_ROUNDING,key="deck_rounding",
                     help="Estimate remaining decks before dividing running count by decks remaining. Rounds to the nearest selected increment; halfway ties round up. The minimum estimate is one increment, so the denominator is never zero.")
        estimated=deck_denominator_cards(88,S.deck_rounding)
        st.caption(f"Example: 88 cards remaining ≈ 1.69 decks. Your estimate: {estimated/52:.3g} decks; running count +6 gives true count {6*52/estimated:+.2f}. The integer count convention is applied afterward.")
        st.caption("Deck estimation affects all true-count-based bets, insurance and deviations. Decisions based only on running count are unchanged.")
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
        if S.baseline==BASELINES[2]:
            bb.link_button("Single-deck strategy reference","https://blackjackcoach.net/basic-strategy/single-deck/")
            if r.decks!=1:
                st.warning("The single-deck chart is intended for one deck; using the deck-adjusted baseline for this game.")
            else:
                st.caption("Total-dependent single-deck chart, adjusted for soft 17, double-after-split and surrender. Unusual rules and restricted doubling are approximations.")
        else:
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
            st.caption("BJA 0+ and 0− use strict positive/negative running count. Other indexes use the true count calculated using your selected deck estimate, before integer-bin rounding. Choose Integer bucket and == for a single-count exception.")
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
            st.caption("Enter the calculated true count directly (after deck estimation, before integer rounding). Preview uses the same value for true and running count unless you specify a separate running count. LS marks a surrender threshold.")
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
            st.caption("Large runs use bounded-memory statistics. Runtime still scales with the number of rounds and spots; very large runs can take many minutes or longer, especially on shared cloud hosting.")
        if config_error: st.error(config_error)
        if cfg.baseline==BASELINES[0]:
            with st.expander("Compare BJA strategies",expanded=True):
                st.caption(f"Same shuffled shoes, rules and {cfg.count_mode.lower()} wager schedule. Basic excludes insurance and all overrides. Full uses {sum(d.enabled for d in cfg.deviations)} enabled thresholds, imported overrides and your insurance setting. Both finish the last shoe.")
                if st.button("Compare EV/hour",disabled=config_error is not None):
                    bar=st.progress(0.)
                    try:
                        S.comparison=(config_json,compare_bja(r,cfg,bar.progress))
                    finally:
                        bar.empty()
                if "comparison" in S:
                    signature,z=S.comparison
                    if signature!=config_json:
                        st.warning("Settings changed. Run the comparison again.")
                    else:
                        left,mid,right=st.columns(3)
                        left.metric("Basic only",money(z["basic"]))
                        mid.metric("Basic + configured insurance",money(z["insured"]))
                        right.metric("Full strategy",money(z["full"]))
                        st.markdown(f"**Full minus basic: {z['delta']:+,.2f} USD/hour** · Insurance alone: {z['insured']-z['basic']:+,.2f} · Playing changes with insurance: {z['full']-z['insured']:+,.2f}")
                        if z["ci"] is not None:
                            lo,hi=z["ci"]
                            st.caption(f"Approximate 95% paired interval for full minus basic: {money(lo)} to {money(hi)} per hour." + (" The difference is inconclusive." if lo<=0<=hi else ""))
                        else: st.caption("Too few shoes to estimate uncertainty reliably.")
                        st.caption(f"{z['shoes']:,} matched shoes · Basic: {z['basic_n']:,} rounds · Full: {z['full_n']:,} rounds. Different plays can change how many rounds fit in each shoe.")
                        if z["voids"]: st.warning(f"{z['voids']:,} void rounds across both strategies from shoe exhaustion.")
        if st.button("Run simulation",type="primary",width="stretch",disabled=config_error is not None):
            S.pop("last_result",None)
            bar=st.progress(0.,text="Simulating shoes...")
            try:
                # Throttle UI updates, which otherwise dominate the simulation at large sizes.
                from time import perf_counter
                started=perf_counter()
                last=[-1]
                def update(x):
                    n=int(x*100)
                    if n!=last[0]:
                        elapsed=perf_counter()-started
                        left=elapsed*(1-x)/x if x>0 else 0.
                        bar.progress(x,text=f"Simulating shoes... {n}% · {elapsed:,.1f}s elapsed · approx. {left:,.0f}s remaining")
                        last[0]=n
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
        st.caption("Download a settings file to retain your wager breakpoints, insurance threshold, count tags and deviations. Older version 2 and 3 files can also be imported; they default to exact deck estimation.")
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
