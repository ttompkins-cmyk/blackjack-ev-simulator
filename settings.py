"""Versioned, portable settings; no secrets or executable content."""
from dataclasses import asdict
import json
from blackjack_engine import Rules,SimConfig,validate
from strategy_rules import Deviation,BASELINES

VERSION=3
def dump_settings(r:Rules,c:SimConfig)->str:
    data=asdict(c); data["insurance"]=sorted(c.insurance)
    rules=asdict(r); rules["cards_remaining"]=r.cut_cards
    return json.dumps({"version":VERSION,"rules":rules,"simulation":data},indent=2,sort_keys=True,allow_nan=False)

def load_settings(raw:bytes|str)->tuple[Rules,SimConfig]:
    if len(raw)>2_000_000: raise ValueError("Settings file exceeds 2 MB.")
    try:
        z=json.loads(raw,parse_constant=lambda x: (_ for _ in ()).throw(ValueError("Non-finite number.")))
        if z["version"] not in (2,VERSION): raise ValueError("Unsupported settings version.")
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
