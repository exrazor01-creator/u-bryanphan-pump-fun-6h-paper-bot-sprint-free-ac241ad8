"""Pump.fun 6H paper bot: survivor flip with a probe tier.

Two tiers, one idea: on pump.fun most new curves die within minutes, so
buying everything bleeds fees and chasing already-run momentum arrives
after the top. The edge is selection plus pace.

MAIN tier: buys a 0.05 SOL stake in a newly created bonding curve only
after it proves real, broad buying -- several distinct buyers, net SOL
flowing in, price up and holding near its high -- then flips it on take
profit (+50%), stop loss (-12%), a trailing stop once up 25%, or a
1,200-slot (~8 min) time limit. (A run that let winners ride to +100%
and bought the earliest whiff of demand scored worse on the dev window
-- win rate 19% vs 30% -- so this build banks the smaller, more
reachable moves instead of waiting for a 5-50x runner.)

PROBE tier: the sprint's guardrail needs a round trip of at least 0.01 SOL
on each of at least 20 coins, and the main tier alone is too picky to get
there (9 coins on the dev window). So a second, smaller tier buys 0.02 SOL
in younger curves with weaker-but-real demand and exits tighter (TP +25%,
SL -10%, 600-slot hold). Probes exist to clear the coin count with small,
fast round trips while the main tier hunts the real runners; at most 3
probe positions are open at once and one slot is always kept free for a
main entry.

Costs per round trip on a 0.05 SOL stake: ~1.25% curve fees each way plus
105,000 lamports of tx fees per order, about 3% of the stake. No real
funds; paper trading only. Every decision is a pure function of the
batches the harness sends: no clock, no randomness, no network, so the two
graded executions produce byte-identical action logs.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

LAMPORTS = makefun_bot.LAMPORTS_PER_SOL

# --- main-tier entry parameters (SOL, slots, fractions) ---
# Tightened after the first graded run: the loose cut took 348 coins at a
# 33% win rate and -0.64 SOL, so the main tier now demands much stronger
# proof of demand and lets winners run further before taking profit.
MIN_AGE_SLOTS = 30          # ~12s: skip instant bundle dumps
MAX_AGE_SLOTS = 3600        # ~24 min: only young curves
MIN_TRADES = 8
MIN_BUYERS = 5
MIN_NET_FLOW_SOL = 1.0      # net buy SOL (buys minus sells) since creation
MIN_PRICE_UP = 0.10         # price up at least 10% from creation
MAX_PRICE_UP = 1.0          # skip curves that already ran over 100%
NEAR_HIGH = 0.95            # price at least 95% of the max seen
MIN_REAL_SOL = 1.0          # curve holds at least 1 SOL of real reserves
MAX_REAL_SOL = 70.0         # avoid curves about to complete (85 SOL)
STAKE_SOL = 0.05
MIN_STAKE_SOL = 0.02        # smallest buy worth sending (fees are 105k lamports)
MAX_NEW_PER_BATCH = 3

# --- probe-tier entry parameters (looser, smaller, faster) ---
PROBE_MIN_TRADES = 4
PROBE_MIN_BUYERS = 3
PROBE_MIN_NET_FLOW_SOL = 0.3
PROBE_MIN_PRICE_UP = 0.03
PROBE_MIN_REAL_SOL = 0.5
PROBE_STAKE_SOL = 0.02
PROBE_MAX_OPEN = 3         # probes never take the last open slot

# --- exit parameters per tier ---
EXITS = {
    "main": {
        "take_profit": 0.50,   # sell when value reaches cost * 1.50
        "stop_loss": 0.12,     # sell when value falls to cost * 0.88
        "trail_arm": 0.25,     # trailing stop arms once value is up 25%
        "trail_giveback": 0.10,  # ...then sell if value falls 10% off peak
        "max_hold_slots": 1200,  # ~8 min: sell whatever is left
    },
    "probe": {
        "take_profit": 0.25,
        "stop_loss": 0.10,
        "trail_arm": 0.15,
        "trail_giveback": 0.10,
        "max_hold_slots": 600,   # ~4 min
    },
}

BUY_SLIPPAGE_BPS = 10000
SELL_SLIPPAGE_BPS = 10000


class Tape:
    """Per-curve tape, built from the TradeEvents in each batch."""

    __slots__ = ("created_slot", "create_price", "max_price", "trades",
                 "buy_sol", "sell_sol", "buyers", "decided")

    def __init__(self, created_slot, create_price):
        self.created_slot = created_slot
        self.create_price = create_price  # quote lamports per token, float
        self.max_price = create_price
        self.trades = 0
        self.buy_sol = 0
        self.sell_sol = 0
        self.buyers = set()
        self.decided = False  # entry decision already taken for this curve


tapes = {}       # mint -> Tape, insertion ordered
positions = {}   # mint -> {"entry_slot": int, "peak_value": int, "tier": str}
traded = set()   # mints we have ever entered (one entry per curve)
tiers = {}       # mint -> tier of the position we opened ("main"/"probe")


def price_of(curve):
    """Current price: virtual quote per virtual token (lamports per token)."""
    if curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def position_value(state, mint):
    """Liquidation value of a held position in lamports (before fees)."""
    holding = state.positions.get(mint)
    curve = state.curves.get(mint)
    if holding is None or curve is None:
        return 0
    price = price_of(curve)
    if price <= 0:
        return 0
    return int(holding.token_amount * price)


def on_batch(state, batch):
    slot = state.slot
    orders = []
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()

    # --- fold this batch's events into the tapes ---
    for e in batch["events"]:
        kind = e["event"]
        mint = e["mint"]
        if kind == "CreateEvent":
            curve = state.curves.get(mint)
            p = price_of(curve) if curve is not None else 0.0
            tapes[mint] = Tape(e["slot"], p)
        elif kind == "TradeEvent":
            tape = tapes.get(mint)
            if tape is None:
                curve = state.curves.get(mint)
                p = price_of(curve) if curve is not None else 0.0
                tape = tapes[mint] = Tape(e["slot"], p)
            tape.trades += 1
            sol = int(e["sol_amount"])
            if e["is_buy"]:
                tape.buy_sol += sol
                tape.buyers.add(e["user"])
            else:
                tape.sell_sol += sol
            curve = state.curves.get(mint)
            if curve is not None:
                p = price_of(curve)
                if p > tape.max_price:
                    tape.max_price = p
        elif kind == "CompleteEvent":
            tapes.pop(mint, None)
            positions.pop(mint, None)

    # --- exits first: free slots and cash before entering ---
    # A buy takes 2 slots to fill: while its fill is still pending the
    # holding is not in state.positions yet, so keep tracking it instead
    # of dropping it. Dropping it would strand the position untracked
    # until the replay closes it, and its slot would stay occupied for
    # hours -- on the dev window that bug capped the bot at 11 coins.
    pending_buys = {p.order["mint"] for p in state.pending.values()
                    if p.order["side"] == "buy"}
    pending_sells = {p.order["mint"] for p in state.pending.values()
                     if p.order["side"] == "sell"}
    # Re-track a holding whose sell was rejected: it is still ours and
    # still needs an exit.
    for mint, holding in state.positions.items():
        if mint not in positions and mint in tiers and mint not in pending_sells:
            positions[mint] = {"entry_slot": slot,
                               "peak_value": position_value(state, mint),
                               "tier": tiers[mint]}
    for mint in list(positions):
        holding = state.positions.get(mint)
        curve = state.curves.get(mint)
        if holding is None:
            if mint in pending_buys:
                continue
            positions.pop(mint, None)
            continue
        if curve is None or curve.complete:
            positions.pop(mint, None)
            continue
        pos = positions[mint]
        ex = EXITS[pos["tier"]]
        value = position_value(state, mint)
        cost = holding.cost_lamports
        if cost <= 0 or value <= 0:
            continue
        if value > pos["peak_value"]:
            pos["peak_value"] = value
        sell = False
        if value >= int(cost * (1 + ex["take_profit"])):
            sell = True
        elif value <= int(cost * (1 - ex["stop_loss"])):
            sell = True
        elif (pos["peak_value"] >= int(cost * (1 + ex["trail_arm"]))
                and value <= int(pos["peak_value"] * (1 - ex["trail_giveback"]))):
            sell = True
        elif slot - pos["entry_slot"] >= ex["max_hold_slots"]:
            sell = True
        if sell:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": SELL_SLIPPAGE_BPS})
            positions.pop(mint, None)

    # --- entries: main tier first, then probes into leftover slots ---
    caps = state.hello["caps"]
    open_slots = caps["max_open_positions"] - state.committed_position_count()
    new_entries = 0
    if open_slots > 0:
        for mint, tape in tapes.items():
            if new_entries >= MAX_NEW_PER_BATCH or open_slots <= 0:
                break
            if tape.decided or mint in traded or mint in positions:
                continue
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            age = slot - tape.created_slot
            if age < MIN_AGE_SLOTS or age > MAX_AGE_SLOTS:
                continue
            p = price_of(curve)
            if tape.create_price <= 0 or p <= 0:
                continue
            real_sol = curve.real_quote_reserves / LAMPORTS
            net_flow = tape.buy_sol - tape.sell_sol
            tier = None
            stake_sol = 0.0
            # Main tier: proven, broad, still-rising demand.
            if (tape.trades >= MIN_TRADES
                    and len(tape.buyers) >= MIN_BUYERS
                    and net_flow >= int(MIN_NET_FLOW_SOL * LAMPORTS)
                    and p >= tape.create_price * (1 + MIN_PRICE_UP)
                    and p <= tape.create_price * (1 + MAX_PRICE_UP)
                    and p >= tape.max_price * NEAR_HIGH
                    and MIN_REAL_SOL <= real_sol <= MAX_REAL_SOL):
                tier = "main"
                stake_sol = STAKE_SOL
            # Probe tier: weaker demand, smaller stake, tighter exits.
            elif (tape.trades >= PROBE_MIN_TRADES
                    and len(tape.buyers) >= PROBE_MIN_BUYERS
                    and net_flow >= int(PROBE_MIN_NET_FLOW_SOL * LAMPORTS)
                    and p >= tape.create_price * (1 + PROBE_MIN_PRICE_UP)
                    and real_sol >= PROBE_MIN_REAL_SOL
                    and sum(1 for m in positions
                            if positions[m]["tier"] == "probe") < PROBE_MAX_OPEN
                    and open_slots > 1):
                tier = "probe"
                stake_sol = PROBE_STAKE_SOL
            if tier is None:
                continue
            cap = state.max_buy_lamports(mint)
            stake = min(cap, int(stake_sol * LAMPORTS))
            if stake < int(MIN_STAKE_SOL * LAMPORTS):
                continue
            if free < stake + tx:
                continue
            tape.decided = True
            traded.add(mint)
            tiers[mint] = tier
            positions[mint] = {"entry_slot": slot, "peak_value": 0,
                               "tier": tier}
            orders.append({"side": "buy", "mint": mint,
                           "quote_lamports": stake,
                           "max_slippage_bps": BUY_SLIPPAGE_BPS})
            free -= stake + tx
            open_slots -= 1
            new_entries += 1

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
