"""Reproducible blackjack shoe simulation. Money values are net profit in USD."""
from __future__ import annotations

from dataclasses import dataclass, field
from collections import deque
from typing import Callable
import math
import random
import statistics
from strategy_rules import (Deviation, bja_deviations, bja_play_chart, bja_surrender, choose_threshold, count_value, BASELINES, BASES, COMPARISONS, PLAY_ACTIONS, SURRENDER_ACTIONS)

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
    if type(c.rounds) is not int or not 1<=c.rounds<=2_000_000: raise ValueError("Simulation must contain 1 to 2,000,000 rounds.")
    if set(c.bets)!=set(COUNTS) or any(not math.isfinite(x) or x<0 or x>1_000_000 for x in c.bets.values()): raise ValueError("Each count needs a finite non-negative dollar bet (maximum $1,000,000).")
    if set(c.count_tags)!=set(RANKS) or any(not math.isfinite(x) or abs(x)>100 for x in c.count_tags.values()): raise ValueError("Provide a finite tag (-100 to 100) for every rank.")
    if not math.isfinite(c.initial_count) or c.count_mode not in ("True count","Running count") or c.rounding not in ROUNDING or c.divisor not in ("Unseen cards","Physical shoe"): raise ValueError("Invalid counting configuration.")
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
        self.base=bja_play_chart(r) if c.baseline==BASELINES[0] else baseline_for(r)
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
        return self.running_count*52/max(1,remaining)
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

@dataclass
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

def run_simulation(rules:Rules,cfg:SimConfig,progress:Callable[[float],None]|None=None)->dict:
    validate(rules,cfg)
    r,c=rules,cfg
    charts=StrategyPlan(r,c)
    shoe=Shoe(r,c,random.Random(c.seed))
    buckets={tc:{"rounds":0,"active_rounds":0,"initial_action":0.,"action":0.,"profit":0.} for tc in COUNTS}
    stats={k:0 for k in ("wins","losses","pushes","finals","splits","doubles","surrenders","blackjacks")}
    profits=[]; clusters=[]; shoe_profit=0.; shoe_size=0; main=initial=insurance=insurance_profit=0.
    active=0; shuffles=0; void_rounds=0; early_shuffles=0; cut_shuffles=0
    sample=[]; cumulative=0.; interval=max(1,c.rounds//500)
    for i in range(c.rounds):
        cut_reached=r.cut_cards>0 and shoe.need_shuffle()
        # A new round needs all initial cards, including the dealer's second card.
        # This is an explicit safety shuffle, separately reported from normal cut-card shuffles.
        if cut_reached or shoe.remaining()<2*r.hands_at_once+2:
            if shoe_size: clusters.append((shoe_profit,shoe_size))
            shoe_size=0; shoe_profit=0.
            shoe.shuffle(); shuffles+=1
            if cut_reached: cut_shuffles+=1
            else: early_shuffles+=1
        tc=shoe.bucket(); wager=c.bets[tc]
        # A zero wager deals a shadow hand; it contributes time but not wager outcomes.
        exhausted=False
        try:
            rr=play_round(shoe,r,c,charts,wager)
        except ShoeExhausted:
            # Model a void/refund (including insurance); do not mix new cards into
            # an old hand. Keep the elapsed round in the EV denominator and report it.
            rr=RoundResult(); void_rounds+=1; exhausted=True
        active+=int(wager>0 and not exhausted)
        for k in stats: stats[k]+=getattr(rr,k)
        initial+=rr.initial_action; main+=rr.main_action; insurance+=rr.insurance_action; insurance_profit+=rr.insurance_profit
        profits.append(rr.profit); cumulative+=rr.profit; shoe_profit+=rr.profit; shoe_size+=1
        b=buckets[tc]; b["rounds"]+=1; b["active_rounds"]+=int(wager>0 and not exhausted)
        b["initial_action"]+=rr.initial_action; b["action"]+=rr.action; b["profit"]+=rr.profit
        if exhausted and i+1<c.rounds:
            clusters.append((shoe_profit,shoe_size)); shoe_profit=0.; shoe_size=0
            shoe.shuffle(); shuffles+=1; early_shuffles+=1
        if (i+1)%interval==0 or i+1==c.rounds:
            sample.append((i+1,cumulative))
            if progress: progress((i+1)/c.rounds)
    if shoe_size: clusters.append((shoe_profit,shoe_size))
    n=c.rounds; mean=cumulative/n; rate=r.rounds_per_hour
    sigma,k=_sigma_and_se(clusters,profits,n,mean)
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
