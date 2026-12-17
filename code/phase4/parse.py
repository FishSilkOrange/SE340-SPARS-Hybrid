#!/usr/bin/env python3
"""Validate raw SPARS_P4 output under run/strategy/scene and export CSV."""
import argparse
import csv
import json
from pathlib import Path

SCENES = {f"{name}-{suffix}" for name in ("desktop", "shopping", "services") for suffix in ("X5", "XT")}
HYBRID = "eligible member_checks max_product releases released pending_released released_early pending_released_early".split()
COUNTS = "tasks submitted missing duplicates invalid checks hits conflicts pending early".split() + HYBRID


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def check(r, strategy):
    require(set(r) == set(COUNTS + ["frame", "present", "scene", "strategy", "event"]), "fields")
    require(all(type(r[k]) is int and r[k] >= 0 for k in COUNTS), "negative or non-integer count")
    require(r["present"] == 0 and 0 < r["tasks"] == r["submitted"] and
            not any(r[k] for k in ("missing", "duplicates", "invalid")), "presentation or submission")
    require(r["pending"] <= r["conflicts"] <= r["hits"] <= r["checks"] and
            r["conflicts"] <= 2*r["tasks"], "AABB counts")
    require(r["pending_released"] <= r["released"] <= r["conflicts"] and
            r["pending_released"] <= r["pending"] and
            r["released"]-r["pending_released"] <= r["conflicts"]-r["pending"], "release pairs")
    require(r["released"] <= r["releases"] <= r["eligible"] <= r["hits"] and
            r["releases"]*2 <= r["member_checks"] <= r["eligible"]*r["max_product"] and
            (r["max_product"] >= 2 if r["eligible"] else r["max_product"] == 0), "member comparisons")
    require(r["pending_released_early"] <= r["released_early"] <= r["early"] < r["tasks"] and
            r["pending_released_early"] <= r["pending_released"] and
            r["released_early"] <= r["released"] and r["early"] <= r["checks"], "early commits")
    if strategy == "AABB":
        require(not any(r[k] for k in HYBRID), "unexpected Hybrid operation")


def parse(path):
    strategy, scene = path.parts[-3:-1]
    require(strategy in {"AABB", "Hybrid"} and scene in SCENES, "expected <strategy>/<scene>/log")
    events = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()
              if line.strip() and not line.startswith("---------")]
    require(len(events) == 62, f"expected 62 events, got {len(events)}")
    config = dict(strategy=strategy, scene=scene)
    require(events[0] == dict(**config, event="start", workers=3, window=3, warmup=5, frames=60, margin=2),
            "start/configuration mismatch")
    require(events[-1] == dict(**config, event="done", frames=60), "missing done")
    rows = events[1:-1]
    for frame, r in enumerate(rows, 6):
        require((r["event"], r["strategy"], r["scene"], r["frame"]) == ("frame", strategy, scene, frame),
                f"unexpected event at frame {frame}")
        try:
            check(r, strategy)
        except ValueError as e:
            raise ValueError(f"frame {frame}: {e}") from e
    run = dict(**config, frames=len(rows))
    for field in COUNTS:
        run[field] = (max if field == "max_product" else sum)(r[field] for r in rows)
    run["released_early_frames"] = sum(r["released_early"] > 0 for r in rows)
    run["pending_released_early_frames"] = sum(r["pending_released_early"] > 0 for r in rows)
    return rows, run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    frames, runs, paths = [], [], set()
    for path in args.logs:
        if path.resolve() in paths:
            parser.error(f"duplicate path: {path}")
        paths.add(path.resolve())
        try:
            rows, run = parse(path)
        except (ValueError, OSError, KeyError, TypeError) as e:
            parser.error(f"{path}: {e}")
        key = dict(run_id=len(runs)+1, source="/".join(path.parts[-4:]))
        runs.append({**key, **run})
        frames.extend({**key, **r} for r in rows)
    args.out.mkdir(parents=True, exist_ok=False)
    for name, records in [("frames", frames), ("runs", runs)]:
        with (args.out/(name+".csv")).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
    print(f"Validated {len(runs)} runs and {len(frames)} frames")


if __name__ == "__main__":
    main()
