"""Undervisited Radar: rank the next Roblox breakout.

Reads one snapshot JSON from /input/<id>.in, writes {"ranked": [...]} to
/output/<id>.out (paths from MAKEFUN_INPUT_DIR / MAKEFUN_OUTPUT_DIR, or
argv[1]/argv[2] when given for local testing). Python stdlib only.

Method (fitted on the 12 public practice snapshots):
  * Eligible games only (visits < 25,000). A breakout must reach 100,000
    visits within 30 days, so we estimate each game's 30-day future.
  * Spike-proof level: drop days above 2.5x the median daily count (a
    one-day spike that fades within days must not inflate the level),
    then level = median of the kept days in the last 7 days.
  * Growth: log(level / base) / 7 blended with a Theil-Sen log-slope over
    the kept days, shrunk toward the platform drift when few days of
    history exist (a 2-day launch's slope is meaningless), capped at
    14%/day (breakouts in practice grew ~11-17%/day; 95% of other games
    grew under 9%/day).
  * Projection: visits + level * sum of 30 days of compounding growth,
    nudged by favorites share and session length (staying power).
  * Spike games (max day > 4x median) sort after clean games; young
    launches (<=4 kept days) sort after established growers, except in
    viral weeks where they fill the remaining slots by level.
  * List length follows the inferred week kind (platform drift +
    median growth of the top-50 games by level): quiet ~3 picks,
    normal ~5, viral ~10. A week with no signal at all (drift ~0 and
    no growth anywhere) is answered with an empty list: in a week where
    nothing breaks out, any pick scores 0 and an empty list scores 1.
"""
import json
import math
import os
import sys

ELIGIBLE_MAX = 25000
TARGET = 100000
HORIZON = 30
GROWTH_CAP = 0.14
GROWTH_FLOOR = -0.02
MIN_PICK_PROJ = 60000
YOUNG_LEVEL_MIN = 400


def median(vals):
    v = sorted(vals)
    n = len(v)
    if n == 0:
        return 0.0
    if n % 2:
        return float(v[n // 2])
    return 0.5 * (v[n // 2 - 1] + v[n // 2])


def theil_sen(xs, ys):
    """Median pairwise log-slope: robust to a spike day or two."""
    slopes = []
    n = len(xs)
    for i in range(n):
        xi, yi = xs[i], ys[i]
        for j in range(i + 1, n):
            if xs[j] != xi:
                slopes.append((ys[j] - yi) / (xs[j] - xi))
    return median(slopes) if slopes else 0.0


def analyze(game, drift):
    """Spike-proof features + 30-day projection for one game."""
    daily = game["daily_visits"]
    n_days = len(daily)
    visits = game["visits"]
    nz = [(i, v) for i, v in enumerate(daily) if v > 0]
    if not nz:
        return None
    med_all = median([v for _, v in nz])
    spike = (max(v for _, v in nz) / med_all) if med_all > 0 else 1.0
    # Drop spike days (one huge day that fades); keep the rest.
    kept = [(i, v) for i, v in nz if v <= 2.5 * med_all]
    if len(kept) < 3:
        kept = nz
    win = min(7, n_days)
    last = [v for i, v in kept if i >= n_days - win]
    first = [v for i, v in kept if i < win]
    level = median(last) if last else median([v for _, v in kept])
    base = median(first) if first else level
    growth = math.log(level / base) / 7.0 if base > 0 and level > 0 else 0.0
    xs = [i for i, _ in kept]
    ys = [math.log(v) for _, v in kept]
    slope = theil_sen(xs, ys)
    # Shrink the growth estimate toward the platform drift when the
    # game has little history (a 2-day launch's slope proves nothing).
    n_kept = len(kept)
    w = n_kept / (n_kept + 4.0)
    g = w * (0.5 * growth + 0.5 * slope) + (1.0 - w) * drift
    g = max(GROWTH_FLOOR, min(GROWTH_CAP, g))
    total = 0.0
    rate = level
    for _ in range(HORIZON):
        total += rate
        rate *= 1.0 + g
    proj = visits + total
    fav = game["favorites"] / visits if visits else 0.0
    sess = game["avg_session_min"]
    # Staying-power nudge: favorites share and session length.
    score = proj * (1.0 + 0.5 * max(0.0, fav - 0.05)
                    + 0.3 * max(0.0, sess - 14.0) / 10.0)
    return {
        "id": game["id"],
        "level": level,
        "g": g,
        "proj": proj,
        "score": score,
        "spike": spike,
        "is_spike": spike > 4.0,
        "n_kept": n_kept,
        "fav": fav,
        "sess": sess,
    }


def platform_drift(games):
    """Per-day log growth of the whole platform's daily visits."""
    first = sum(sum(g["daily_visits"][:7]) for g in games)
    last = sum(sum(g["daily_visits"][7:]) for g in games)
    if first <= 0 or last <= 0:
        return 0.0
    return math.log(last / first) / 7.0


def decide(games):
    """Return the ranked pick list (at most 10 eligible game ids)."""
    eligible = [g for g in games if g["visits"] < ELIGIBLE_MAX]
    if not eligible:
        return []
    drift = platform_drift(games)
    feats = []
    for g in eligible:
        f = analyze(g, drift)
        if f is not None:
            feats.append(f)
    if not feats:
        return []
    # Tiny snapshots (the brief's example has 2 games, 1 eligible): the
    # projection thresholds below are calibrated for 14-day series, so
    # just take the single best game by score.
    if len(feats) <= 3:
        best = sorted(feats, key=lambda f: (-f["score"], f["id"]))[0]
        return [best["id"]]
    # Median growth of the 50 highest-level games: the week-kind signal.
    top50 = sorted(feats, key=lambda f: (-f["level"], f["id"]))[:50]
    med_g = median([f["g"] for f in top50])
    # A week where nothing breaks out is slower and weaker still:
    # platform flat and no game growing anywhere -> abstain.
    if drift < 0.010 and med_g < 0.005:
        return []
    solid100 = [f for f in feats if not f["is_spike"] and f["n_kept"] >= 10
                and f["proj"] >= 100000]
    if drift >= 0.035:
        k, viral = 10, True
    elif med_g >= 0.02 or len(solid100) >= 4:
        k, viral = 5, False
    else:
        k, viral = 3, False

    def tier(f):
        if f["is_spike"]:
            return 2
        if f["n_kept"] <= 4:
            return 1
        return 0

    ordered = sorted(feats, key=lambda f: (tier(f), -f["score"], f["id"]))
    picks = [f["id"] for f in ordered
             if tier(f) == 0 and f["proj"] >= MIN_PICK_PROJ][:k]
    if len(picks) < k and viral:
        # Viral weeks: young launches with a big first day do break out,
        # so they fill the remaining slots, biggest level first.
        have = set(picks)
        young = [f for f in feats if f["id"] not in have
                 and f["n_kept"] <= 4 and not f["is_spike"]
                 and f["level"] >= YOUNG_LEVEL_MIN]
        young.sort(key=lambda f: (-f["level"], f["id"]))
        for f in young:
            if len(picks) >= k:
                break
            picks.append(f["id"])
    if len(picks) < k:
        have = set(picks)
        for f in ordered:
            if len(picks) >= k:
                break
            if f["id"] not in have and f["proj"] >= MIN_PICK_PROJ:
                picks.append(f["id"])
    return picks[:10]


def main():
    if len(sys.argv) >= 3:
        in_path, out_path = sys.argv[1], sys.argv[2]
    else:
        in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
        out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
        names = sorted(n for n in os.listdir(in_dir) if n.endswith(".in"))
        if not names:
            return 0
        stem = names[0][:-3]
        in_path = os.path.join(in_dir, names[0])
        out_path = os.path.join(out_dir, stem + ".out")
    with open(in_path, "r", encoding="utf-8") as fh:
        snap = json.load(fh)
    picks = decide(snap.get("games", []))
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"ranked": picks}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
