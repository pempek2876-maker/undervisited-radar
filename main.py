#!/usr/bin/env python3
"""Undervisited Radar: rank the next Roblox breakout.

Reads one snapshot (JSON: {"snapshot_date": ..., "games": [...]}) from
/input/<id>.in (or argv[1]) and writes {"ranked": [...]} (at most 10
eligible game ids, likeliest first) to /output/<id>.out (or argv[2]).

Method (fitted on the kit's 12 public practice snapshots):
- A breakout needs visits + 30-day visits >= 100,000. The winners are
  games on a *sustained* multi-day exponential climb: the median daily
  log-change of their daily visits stays positive for many days, while
  one-day spikes (flat baseline, one huge day, then decay) and fading
  launches have a median daily change near zero or negative.
- For each eligible game (visits < 25,000): take the nonzero tail of its
  daily visits, take the median of its day-over-day log changes, shrink
  that growth toward 0 when the tail is short (few days of evidence),
  cap it at +15%/day, and project 30 days of visits at that rate from
  the current level (median of the last 3 days). Score = projected
  30-day visits / visits still needed to reach 100,000.
- Only pick games whose projected ratio is >= 1.2, at most 10, best
  first. Weak picks dilute the DCG score, so they are dropped.
- Week gate: if the whole platform's daily visits are flat (recent
  3-day mean / first-half mean < 1.10), the week is a no-breakout week
  and the answer is the empty list (any pick scores 0 there).

Deterministic, stdlib only, no network, no randomness.
"""
import glob
import json
import math
import os
import statistics
import sys

GCAP = 0.15      # max daily growth credited, per day
FLOOR = 1.2      # min projected/needed ratio to pick a game
SHRINK_K = 4.0   # tail-length shrinkage: w = (m-1)/((m-1)+K)
DRIFT_GATE = 1.10  # platform drift below this -> empty list
MAX_PICKS = 10
TARGET = 100000
ELIGIBLE_BELOW = 25000
HORIZON = 30


def median3(vals):
    return statistics.median(vals[-3:])


def project(level, growth):
    """Sum of 30 days of visits starting at level, growing `growth`/day."""
    total = 0.0
    cur = level
    for _ in range(HORIZON):
        cur *= (1.0 + growth)
        total += cur
    return total


def rank_games(games):
    # Platform drift: total daily visits across ALL games in the snapshot.
    n_days = 0
    for g in games:
        d = g.get("daily_visits") or []
        if len(d) > n_days:
            n_days = len(d)
    if n_days == 0:
        return []
    totals = [0] * n_days
    for g in games:
        d = g.get("daily_visits") or []
        for i, v in enumerate(d):
            totals[i] += v
    half = max(1, n_days // 2)
    early = sum(totals[:half]) / half
    recent = sum(totals[-3:]) / min(3, n_days)
    drift = (recent / early) if early > 0 else 0.0
    if drift < DRIFT_GATE:
        return []

    scored = []
    for g in games:
        visits = g.get("visits", 0)
        if not isinstance(visits, (int, float)) or visits >= ELIGIBLE_BELOW:
            continue
        d = g.get("daily_visits") or []
        first = 0
        while first < len(d) and not d[first]:
            first += 1
        tail = d[first:]
        m = len(tail)
        if m == 0:
            continue
        # Level: median of the last 3 days of the full series (zeros
        # included), exactly as validated on the practice snapshots.
        level = median3(d)
        if level <= 0:
            continue
        if m >= 2:
            changes = [math.log(tail[i + 1] + 1) - math.log(tail[i] + 1)
                       for i in range(m - 1)]
            med = statistics.median(changes)
            w = (m - 1) / ((m - 1) + SHRINK_K)
            growth = med * w
        else:
            growth = 0.0
        growth = max(-0.5, min(growth, GCAP))
        need = TARGET - visits
        if need <= 0:
            continue
        ratio = project(level, growth) / need
        scored.append((ratio, str(g["id"])))
    # Sort exactly as validated: ratio descending, id descending on ties.
    scored.sort(reverse=True)
    return [gid for ratio, gid in scored if ratio >= FLOOR][:MAX_PICKS]


def find_paths():
    if len(sys.argv) >= 3:
        return sys.argv[1], sys.argv[2]
    if len(sys.argv) == 2:
        inp = sys.argv[1]
        return inp, os.path.join(os.path.dirname(inp) or ".",
                                 os.path.splitext(os.path.basename(inp))[0] + ".out")
    # Outside the grader's container, MAKEFUN_INPUT_DIR and
    # MAKEFUN_OUTPUT_DIR stand in for /input and /output (the process
    # driver sets them to host scratch dirs; the sandbox mounts them at
    # /input and /output). This is how the house entries do it.
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    ins = sorted(glob.glob(os.path.join(in_dir, "*.in")))
    if not ins:
        ins = sorted(glob.glob("/input/*.in"))
    if not ins:
        ins = sorted(glob.glob("input/*.in"))
    if not ins:
        return None, None
    inp = ins[0]
    stem = os.path.splitext(os.path.basename(inp))[0]
    return inp, os.path.join(out_dir, stem + ".out")


def main():
    in_path, out_path = find_paths()
    if in_path is None:
        out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "answer.out"), "w", encoding="utf-8") as f:
            f.write('{"ranked": []}')
        return
    with open(in_path, "r", encoding="utf-8") as f:
        snap = json.load(f)
    games = snap.get("games", []) if isinstance(snap, dict) else []
    ranked = rank_games(games)
    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"ranked": ranked}, separators=(",", ":")))


if __name__ == "__main__":
    main()
