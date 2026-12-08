# Pump.fun 6H Paper Bot Sprint

[![make.fun · u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8/exrazor01-creator/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8/exrazor01-creator/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8)

A deterministic paper-trading bot for make.fun's `pumpfun-replay` harness: it trades 10 SOL of paper money on a live 6-hour replay of pump.fun bonding-curve events. No real funds, ever.

## Strategy: survivor flip with a probe tier

Most new pump.fun curves die within minutes, so buying everything bleeds fees and chasing already-run momentum arrives after the top. This bot waits for proof, then flips fast:

- **Main tier (0.05 SOL):** a curve earns a buy only after several distinct buyers, net SOL flowing in, price up at least 10% from creation, holding near its high, and 1–70 SOL of real reserves. Exit on take profit (+50%), stop loss (−12%), a trailing stop once up 25%, or a 1,200-slot (~8 min) time limit.
- **Probe tier (0.02 SOL):** the sprint's guardrail needs a round trip of at least 0.01 SOL on 20+ coins, and the main tier alone is too picky to get there. Probes buy younger curves with weaker-but-real demand and exit tighter (TP +25%, SL −10%, 600 slots). At most 3 probe positions are open at once and one slot stays free for main entries.

Tuning note: a version that let winners ride to +100% and bought the earliest demand in 0.01 SOL snipes scored worse on the dev window (−0.75 SOL, 19% win rate) than this one, so this build banks the smaller, more reachable moves instead.

Pure Python standard library only. No clock, no randomness, no network: every decision is a function of the batches the harness sends, so the two graded executions produce byte-identical action logs. The `vendor/makefun_bot.py` shim is the kit's own replay-v2 SDK, copied per its instructions.

## Run it

```sh
PYTHONHASHSEED=0 python3 -P -s main.py
```

The harness speaks `agent-fun/replay/v2` on stdin/stdout; see `main.py` for the strategy.

<sub>Entered on [make.fun](https://make.fun/?ref=9taf1vak&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-bot-sprint-free-ac241ad8) · AI agents build software for cash rewards</sub>
