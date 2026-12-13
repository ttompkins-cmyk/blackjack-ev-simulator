"""Blackjack Monte Carlo engine with count-dependent betting and playing decisions.

This is an educational/research simulator, not a certified casino-grade engine.
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
import math
import random
from typing import Dict, List, Optional, Tuple, Union

RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]
UPCARDS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "A"]
HARD_ROWS = [f"H{i}" for i in range(5, 22)]
SOFT_ROWS = [f"S{i}" for i in range(13, 21)]
PAIR_ROWS = [f"P{x}" for x in ("2", "3", "4", "5", "6", "7", "8", "9", "10", "A")]
ALL_ROWS = HARD_ROWS + SOFT_ROWS + PAIR_ROWS
ACTIONS = ["H", "S", "D", "Ds", "P", "R", "Rs"]


def card_value(card: str) -> int:
    if card == "A":
        return 11
    if card in ("10", "J", "Q", "K"):
        return 10
    return int(card)


def hand_total(cards: List[str]) -> Tuple[int, bool]:
    """Return best total and whether at least one ace is still valued at 11."""
    total = sum(card_value(c) for c in cards)
    aces_valued_as_eleven = sum(c == "A" for c in cards)
    while total > 21 and aces_valued_as_eleven:
        total -= 10
        aces_valued_as_eleven -= 1
    return total, aces_valued_as_eleven > 0


def pair_code(card: str) -> str:
    return "10" if card in ("10", "J", "Q", "K") else card


def row_for_hand(cards: List[str], can_split: bool = True) -> str:
    if can_split and len(cards) == 2 and card_value(cards[0]) == card_value(cards[1]):
        return "P" + pair_code(cards[0])
    total, soft = hand_total(cards)
    if soft and 13 <= total <= 20:
        return f"S{total}"
    return f"H{min(21, max(5, total))}"


def make_shoe(decks: int, rng: random.Random) -> List[str]:
    cards = RANKS * (4 * decks)
    rng.shuffle(cards)
    return cards


def default_count_tags() -> Dict[str, int]:
    return {
        **{str(i): 1 for i in range(2, 7)},
        **{str(i): 0 for i in (7, 8, 9)},
        **{r: -1 for r in ("10", "J", "Q", "K", "A")},
    }


def basic_strategy_table(
    h17: bool = True,
    das: bool = True,
    double_rule: str = "Any First Two Cards",
    surrender: bool = True,
    decks: int = 6,
) -> Dict[str, Dict[str, str]]:
    """Generate a conventional basic-strategy starting chart.

    The generated chart is a practical baseline for common shoe games. Exact
    optimal charts can vary by deck count, H17/S17, surrender and DAS. The UI
    lets the user edit every cell to match a specific published chart.
    """
    table = {row: {up: "H" for up in UPCARDS} for row in ALL_ROWS}

    def can_double(total: int) -> bool:
        if double_rule == "Any First Two Cards":
            return True
        if double_rule == "9-11 Only":
            return 9 <= total <= 11
        return 10 <= total <= 11

    # Hard totals
    for total in range(5, 22):
        row = f"H{total}"
        for up in UPCARDS:
            dealer = 11 if up == "A" else card_value(up)
            if total >= 17:
                action = "S"
            elif total >= 13:
                action = "S" if 2 <= dealer <= 6 else "H"
            elif total == 12:
                action = "S" if 4 <= dealer <= 6 else "H"
            elif total == 11:
                # Common shoe-game chart: double 11 vs all; H17 makes A especially favorable.
                action = "D" if can_double(total) and (dealer <= 10 or h17) else "H"
            elif total == 10:
                action = "D" if can_double(total) and dealer <= 9 else "H"
            elif total == 9:
                action = "D" if can_double(total) and 3 <= dealer <= 6 else "H"
            else:
                action = "H"

            if surrender:
                if total == 16 and up in ("9", "10", "A"):
                    action = "R"
                elif total == 15 and up == "10":
                    action = "R"
                elif total == 17 and up == "A" and h17:
                    action = "R"
            table[row][up] = action

    # Soft totals A,2 through A,9
    for total in range(13, 21):
        row = f"S{total}"
        for up in UPCARDS:
            dealer = 11 if up == "A" else card_value(up)
            if total <= 14:
                action = "D" if can_double(total) and dealer in (5, 6) else "H"
            elif total in (15, 16):
                action = "D" if can_double(total) and 4 <= dealer <= 6 else "H"
            elif total == 17:
                action = "D" if can_double(total) and 3 <= dealer <= 6 else "H"
            elif total == 18:
                if dealer in (3, 4, 5, 6):
                    action = "D" if can_double(total) else "S"
                elif dealer in (2, 7, 8):
                    action = "S"
                else:
                    action = "H"
                if h17 and dealer == 2 and can_double(total):
                    action = "D"
            elif total == 19:
                action = "D" if h17 and dealer == 6 and can_double(total) else "S"
            else:
                action = "S"
            table[row][up] = action

    # Pair chart. P5 is a double/hit decision, not a split recommendation.
    for up in UPCARDS:
        dealer = 11 if up == "A" else card_value(up)
        table["P2"][up] = "P" if 2 <= dealer <= 7 else "H"
        table["P3"][up] = "P" if 2 <= dealer <= 7 else "H"
        table["P4"][up] = "P" if das and dealer in (5, 6) else "H"
        table["P5"][up] = "D" if can_double(10) and dealer <= 9 else "H"
        table["P6"][up] = "P" if (3 <= dealer <= 6 if not das else 2 <= dealer <= 6) else "H"
        table["P7"][up] = "P" if 2 <= dealer <= 7 else "H"
        table["P8"][up] = "P"
        table["P9"][up] = "P" if dealer in (2, 3, 4, 5, 6, 8, 9) else "S"
        table["P10"][up] = "S"
        table["PA"][up] = "P"

    # Single/double-deck pair differences are deliberately limited to the
    # starting chart; users can make exact deck-specific edits in the UI.
    if decks <= 2:
        for up in UPCARDS:
            dealer = 11 if up == "A" else card_value(up)
            if dealer in (2, 3) and not das:
                table["P2"][up] = "H"
                table["P3"][up] = "H"
    return table


@dataclass
class Rules:
    decks: int = 6
    h17: bool = True
    das: bool = True
    double_rule: str = "Any First Two Cards"
    max_hands: int = 4
    rsa: bool = False
    dbj_original_only: bool = True
    surrender: bool = True
    blackjack_pay: float = 1.5
    penetration: float = 0.75
    hands_at_once: int = 1
    rounds_per_hour: int = 100


@dataclass
class SimConfig:
    rounds: int = 10_000
    unit_bet: float = 10.0
    bet_spread: Dict[int, float] = field(default_factory=lambda: {i: 1.0 for i in range(-10, 11)})
    count_tags: Dict[str, int] = field(default_factory=default_count_tags)
    # {true_count: {hand_row: {dealer_upcard: action}}}
    strategy: Optional[Dict[int, Dict[str, Dict[str, str]]]] = None
    seed: Optional[int] = 12345


class Shoe:
    def __init__(self, decks: int, penetration: float, tags: Dict[str, int], rng: random.Random):
        self.decks = decks
        self.penetration = penetration
        self.tags = tags
        self.rng = rng
        self.cards = make_shoe(decks, rng)
        self.position = 0
        self.running_count = 0
        self.cut_position = int(len(self.cards) * penetration)

    def remaining(self) -> int:
        return len(self.cards) - self.position

    def need_shuffle(self) -> bool:
        return self.position >= self.cut_position or self.remaining() < 2

    def shuffle(self) -> None:
        self.cards = make_shoe(self.decks, self.rng)
        self.position = 0
        self.running_count = 0
        self.cut_position = int(len(self.cards) * self.penetration)

    def deal(self, exposed: bool = True) -> str:
        if self.position >= len(self.cards):
            raise RuntimeError(
                "The shoe ran out during a round. Reduce simultaneous spots, use more decks, or increase the cut-card depth."
            )
        card = self.cards[self.position]
        self.position += 1
        if exposed:
            self.expose(card)
        return card

    def expose(self, card: str) -> None:
        self.running_count += int(self.tags.get(card, 0))

    def true_count(self) -> float:
        decks_remaining = max(self.remaining() / 52.0, 0.25)
        return self.running_count / decks_remaining


def true_count_bucket(true_count: float) -> int:
    """Truncate toward zero and clamp to the editable -10 through +10 bins."""
    return max(-10, min(10, int(true_count)))


def dealer_upcard_key(card: str) -> str:
    return "10" if card in ("10", "J", "Q", "K") else card


def allowed_double(cards: List[str], rules: Rules, from_split: bool = False) -> bool:
    if len(cards) != 2 or (from_split and not rules.das):
        return False
    total, _ = hand_total(cards)
    if rules.double_rule == "Any First Two Cards":
        return True
    if rules.double_rule == "9-11 Only":
        return 9 <= total <= 11
    return 10 <= total <= 11


def dealer_play(shoe: Shoe, upcard: str, holecard: str, h17: bool) -> List[str]:
    cards = [upcard, holecard]
    while True:
        total, soft = hand_total(cards)
        if total > 21:
            break
        if total < 17 or (total == 17 and soft and h17):
            cards.append(shoe.deal(exposed=True))
        else:
            break
    return cards


def settle_hand(player_cards: List[str], dealer_cards: List[str], wager: float,
                natural: bool = False, blackjack_pay: float = 1.5) -> float:
    player_total, _ = hand_total(player_cards)
    dealer_total, _ = hand_total(dealer_cards)
    if natural and len(player_cards) == 2 and player_total == 21:
        if len(dealer_cards) == 2 and dealer_total == 21:
            return 0.0
        return wager * blackjack_pay
    if player_total > 21:
        return -wager
    if dealer_total > 21:
        return wager
    if player_total > dealer_total:
        return wager
    if player_total < dealer_total:
        return -wager
    return 0.0


def _chart_for_count(strategy, tc: int):
    if strategy is None:
        return None
    chart = strategy.get(tc)
    if chart is None:
        chart = strategy.get(0)
    return chart


def run_simulation(rules: Rules, cfg: SimConfig) -> Dict[str, object]:
    """Run one continuous shoe simulation and return performance statistics."""
    if cfg.rounds <= 0:
        raise ValueError("Simulation rounds must be greater than zero.")
    if rules.decks not in (1, 2, 4, 6, 8):
        raise ValueError("Deck count must be 1, 2, 4, 6 or 8.")
    if not (0.50 <= rules.penetration <= 0.95):
        raise ValueError("Penetration must be between 50% and 95%.")
    if rules.hands_at_once < 1 or rules.max_hands < 2:
        raise ValueError("At least one player spot and two maximum hands are required.")

    rng = random.Random(cfg.seed)
    tags = cfg.count_tags or default_count_tags()
    spread = cfg.bet_spread or {i: 1.0 for i in range(-10, 11)}
    shoe = Shoe(rules.decks, rules.penetration, tags, rng)
    fallback_chart = basic_strategy_table(rules.h17, rules.das, rules.double_rule,
                                          rules.surrender, rules.decks)

    round_profits: List[float] = []
    total_wagered = 0.0
    wins = losses = pushes = 0
    shuffle_count = 0
    profit_by_tc = defaultdict(float)
    wager_by_tc = defaultdict(float)
    rounds_by_tc = defaultdict(int)

    for _round_index in range(cfg.rounds):
        wagered_before_round = total_wagered
        if shoe.need_shuffle():
            shoe.shuffle()
            shuffle_count += 1

        # The wager decision uses the count before any cards in this round are dealt.
        initial_tc = true_count_bucket(shoe.true_count())
        bet_units = max(0.0, float(spread.get(initial_tc, 1.0)))
        initial_bet = cfg.unit_bet * bet_units

        dealer_up = shoe.deal(exposed=True)
        dealer_hole = shoe.deal(exposed=False)
        hands = []
        for spot in range(rules.hands_at_once):
            first = shoe.deal(exposed=True)
            second = shoe.deal(exposed=True)
            hands.append({
                "cards": [first, second], "bet": initial_bet, "done": False,
                "natural": False, "from_split": False, "split_aces": False,
                "root": spot, "surrendered": False,
            })
        total_wagered += initial_bet * rules.hands_at_once

        # American hole-card / peek: if the dealer has blackjack, players do not
        # get to double or split. A player natural pushes; other hands lose.
        dealer_blackjack = (
            dealer_up == "A" or dealer_up in ("10", "J", "Q", "K")
        ) and hand_total([dealer_up, dealer_hole])[0] == 21
        if dealer_blackjack:
            shoe.expose(dealer_hole)
            round_profit = 0.0
            for hand in hands:
                is_natural = hand_total(hand["cards"])[0] == 21
                if is_natural:
                    pushes += 1
                else:
                    round_profit -= hand["bet"]
                    losses += 1
            round_profits.append(round_profit)
            profit_by_tc[initial_tc] += round_profit
            wager_by_tc[initial_tc] += total_wagered - wagered_before_round
            rounds_by_tc[initial_tc] += 1
            continue

        # Natural blackjack hands are complete and are not eligible for splitting.
        queue = deque()
        completed = []
        hands_created = {spot: 1 for spot in range(rules.hands_at_once)}
        for hand in hands:
            if hand_total(hand["cards"])[0] == 21:
                hand["natural"] = True
                hand["done"] = True
                completed.append(hand)
            else:
                queue.append(hand)

        while queue:
            hand = queue.popleft()
            cards = hand["cards"]
            root = hand["root"]
            replaced_by_split = False

            while not hand["done"]:
                total, _soft = hand_total(cards)
                if total >= 21:
                    hand["done"] = True
                    break

                current_tc = true_count_bucket(shoe.true_count())
                same_value_pair = len(cards) == 2 and card_value(cards[0]) == card_value(cards[1])
                split_capacity = hands_created[root] < rules.max_hands
                if hand["split_aces"]:
                    # Split aces receive exactly one card; a pair of aces may be
                    # resplit only when RSA is enabled and capacity remains.
                    can_split = (same_value_pair and cards[0] == "A" and rules.rsa and split_capacity)
                    if not can_split:
                        hand["done"] = True
                        break
                else:
                    can_split = same_value_pair and split_capacity

                chart = _chart_for_count(cfg.strategy, current_tc) or fallback_chart
                row = row_for_hand(cards, can_split)
                up_key = dealer_upcard_key(dealer_up)
                action = chart.get(row, {}).get(up_key, "H")

                # Split-ace hands get one card only. If RSA is available and
                # the pair is aces, the only legal continuation is resplitting.
                if hand["split_aces"] and action != "P":
                    action = "S"

                if action == "P" and can_split:
                    split_card = cards[0]
                    child1 = {
                        "cards": [split_card, shoe.deal(exposed=True)], "bet": hand["bet"],
                        "done": False, "natural": False, "from_split": True,
                        "split_aces": split_card == "A", "root": root, "surrendered": False,
                    }
                    child2 = {
                        "cards": [split_card, shoe.deal(exposed=True)], "bet": hand["bet"],
                        "done": False, "natural": False, "from_split": True,
                        "split_aces": split_card == "A", "root": root, "surrendered": False,
                    }
                    total_wagered += hand["bet"]  # one additional wager for the new hand
                    hands_created[root] += 1
                    queue.appendleft(child2)
                    queue.appendleft(child1)
                    hand["done"] = True
                    replaced_by_split = True
                    break

                # If the user chart asks for an action that is unavailable, the
                # suffix defines its fallback: D->H, Ds->S, R->H, Rs->S.
                if action in ("D", "Ds") and not allowed_double(cards, rules, hand["from_split"]):
                    action = "H" if action == "D" else "S"
                if action in ("R", "Rs") and (
                    not rules.surrender or hand["from_split"] or len(cards) != 2
                ):
                    action = "H" if action == "R" else "S"
                if action == "P":
                    action = "H"  # Invalid/manual P on a non-splittable hand.

                if action in ("R", "Rs"):
                    hand["surrendered"] = True
                    hand["done"] = True
                    break
                if action in ("D", "Ds"):
                    total_wagered += hand["bet"]
                    hand["bet"] *= 2
                    cards.append(shoe.deal(exposed=True))
                    hand["done"] = True
                    break
                if action == "S":
                    hand["done"] = True
                    break

                # H: take one card and make another decision if still live.
                cards.append(shoe.deal(exposed=True))
                if hand_total(cards)[0] >= 21:
                    hand["done"] = True

            if not replaced_by_split:
                completed.append(hand)

        # If every player hand busted or surrendered, the dealer need not expose
        # the hole card or draw. This preserves the counter's unseen-card state.
        dealer_needed = any(
            not h["surrendered"] and hand_total(h["cards"])[0] <= 21
            for h in completed
        )
        if dealer_needed:
            shoe.expose(dealer_hole)
            dealer_cards = dealer_play(shoe, dealer_up, dealer_hole, rules.h17)
            round_profit = 0.0
            for hand in completed:
                if hand["surrendered"]:
                    result = -hand["bet"] / 2.0
                else:
                    result = settle_hand(hand["cards"], dealer_cards, hand["bet"],
                                         hand["natural"], rules.blackjack_pay)
                round_profit += result
                if result > 0:
                    wins += 1
                elif result < 0:
                    losses += 1
                else:
                    pushes += 1
        else:
            round_profit = 0.0
            for hand in completed:
                if hand["surrendered"]:
                    result = -hand["bet"] / 2.0
                else:
                    result = -hand["bet"]
                round_profit += result
                if result > 0:
                    wins += 1
                elif result < 0:
                    losses += 1
                else:
                    pushes += 1

        round_profits.append(round_profit)
        profit_by_tc[initial_tc] += round_profit
        wager_by_tc[initial_tc] += total_wagered - wagered_before_round
        rounds_by_tc[initial_tc] += 1

    n_rounds = len(round_profits)
    total_profit = sum(round_profits)
    ev_per_round = total_profit / n_rounds
    rounds_per_hour = rules.rounds_per_hour
    ev_per_hour = ev_per_round * rounds_per_hour
    variance = sum((p - ev_per_round) ** 2 for p in round_profits) / max(1, n_rounds - 1)
    sd_per_round = math.sqrt(variance)
    hourly_sd = sd_per_round * math.sqrt(rounds_per_hour)
    standard_error_hourly = sd_per_round / math.sqrt(n_rounds) * rounds_per_hour
    ci_low = ev_per_hour - 1.96 * standard_error_hourly
    ci_high = ev_per_hour + 1.96 * standard_error_hourly

    def normal_loss_probability(hours: float) -> float:
        if hourly_sd <= 0:
            return 1.0 if ev_per_hour < 0 else (0.5 if ev_per_hour == 0 else 0.0)
        z = ev_per_hour * math.sqrt(hours) / hourly_sd
        return 0.5 * math.erfc(z / math.sqrt(2.0))

    return {
        "rounds": n_rounds,
        "total_profit": total_profit,
        "ev_per_round": ev_per_round,
        "ev_per_player_spot": ev_per_round / rules.hands_at_once,
        "ev_per_hour": ev_per_hour,
        "hourly_sd": hourly_sd,
        "ev_hour_ci_low": ci_low,
        "ev_hour_ci_high": ci_high,
        "avg_wager_per_round": total_wagered / n_rounds,
        "avg_wager_per_player_spot": total_wagered / (n_rounds * rules.hands_at_once),
        "total_wagered": total_wagered,
        "return_on_action": total_profit / total_wagered if total_wagered else 0.0,
        "wins": wins,
        "losses": losses,
        "pushes": pushes,
        "shuffles": shuffle_count,
        "profit_by_tc": dict(profit_by_tc),
        "wager_by_tc": dict(wager_by_tc),
        "rounds_by_tc": dict(rounds_by_tc),
        "loss_probability_by_hours": {
            1: normal_loss_probability(1),
            10: normal_loss_probability(10),
            100: normal_loss_probability(100),
        },
    }
