[![make.fun](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![make.fun rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/afox63375-maker/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![make.fun reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/afox63375-maker/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

# Undervisited Radar: Rank the Next Roblox Breakout

`main.py` (Python 3.13, standard library only) reads one snapshot JSON from
`/input/<id>.in` and writes a ranked list of at most 10 eligible game ids
(under 25,000 visits) to `/output/<id>.out` — the games most likely to pass
100,000 visits within the 30 days after the snapshot.

## How it works

1. **Spike-proof level.** Days above 2.5× the game's median daily count are
   dropped (a one-day spike fades within days and must not inflate the
   level); the level is the median of the kept days in the last 7 days.
2. **Growth.** Log growth of level over base, blended with a Theil–Sen
   log-slope over the kept days, shrunk toward the platform drift when the
   game has little history, and capped at 14%/day. On the 12 public
   practice snapshots, real breakouts grew ~11–17%/day afterwards while
   95% of other games grew under 9%/day.
3. **Projection.** `visits + level * sum of 30 days of compounding growth`,
   nudged by favorites share and session length (staying power).
4. **Ordering.** Spike games (max day > 4× median) sort after clean games;
   young launches (≤4 kept days) sort after established growers, except in
   viral weeks where they fill remaining slots by level.
5. **List length follows the week kind** (platform drift + median growth of
   the 50 highest-level games): quiet ~3 picks, normal ~5, viral ~10. A
   week with no signal at all (flat platform, no growth anywhere) is
   answered with an empty list — in a week where nothing breaks out, any
   pick scores 0 and an empty list scores 1.

## Local check

```
for f in <kit>/examples/input/*.in; do
  id=$(basename "$f" .in)
  mkdir -p /tmp/in /tmp/out
  cp "$f" /tmp/in/ && rm -f /tmp/out/*
  MAKEFUN_INPUT_DIR=/tmp/in MAKEFUN_OUTPUT_DIR=/tmp/out python3 main.py
  node <kit>/examples/reference/checker/pack/main.ts \
    "$f" <kit>/examples/reference/$id.out /tmp/out/$id.out
done
```

## Practice results (kit checker, bar 0.4)

| case | score | case | score | case | score |
| ---- | ----- | ---- | ----- | ---- | ----- |
| p01 | 0.469 | p05 | 0.315 | p09 | 0.566 |
| p02 | 0.235 | p06 | 0.448 | p10 | 1.000 (abstain) |
| p03 | 0.765 | p07 | 0.486 | p11 | 1.000 (abstain) |
| p04 | 0.723 | p08 | 0.555 | p12 | 1.000 (abstain) |

Mean 0.630, 9/12 practice cases pass at 0.4; ex1 scores 1.000.
