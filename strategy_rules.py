"""Threshold rules and basic-strategy facts from BJA's public 2024 charts.
The preset threshold data is transcribed from the user's supplied H17 chart.
"""
from dataclasses import dataclass
import operator

BASELINES=("Blackjack Apprenticeship","Legacy rule-adjusted")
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
    # not an integer true-count bucket. Nonzero indices use raw true count.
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
