#!/usr/bin/env python3
"""Validate full SPARS_P3 logcat runs, then export frame rows and one row per run."""
import argparse
import csv
import json
from pathlib import Path

SCENES = {f"{app}-{device}" for app in ("desktop", "shopping", "services") for device in ("X5", "XT")}
COUNTS = ("tasks batches members windows visited ready checks pairs hits conflicts eligible "
          "candidates early member_checks pending pending_candidates candidate_tasks "
          "releasable pending_releasable extra_checks extra_members").split()
MAXIMA = ["max_batch", "max_product"]
EXAMPLE = "ex_a ex_b ex_m ex_n ex_type_a ex_type_b".split()
FIELDS = ["frame", "present", *COUNTS, *MAXIMA, *EXAMPLE]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate(r):
    require(set(r) == {"scene", "event", *FIELDS}, "unexpected fields")
    require(all(type(r[k]) is int for k in FIELDS), "non-integer field")
    require(r["present"] == 0, "Vulkan present failed or suboptimal")
    require(all(r[k] >= 0 for k in COUNTS + MAXIMA), "negative count")
    require(0 < r["tasks"] <= r["members"] - r["batches"] and
            r["batches"] <= r["tasks"] and 1 <= r["max_batch"] <= r["members"], "batch counts")
    require(r["early"] <= r["ready"] <= r["visited"] <= r["tasks"], "window tasks")
    require(r["candidates"] <= r["eligible"] <= r["conflicts"] <= r["pairs"] <= r["checks"]
            <= 2*r["windows"] and r["conflicts"] <= r["hits"] <= r["checks"]
            and r["hits"] + r["early"] <= r["windows"], "window comparisons")
    require(r["eligible"] <= r["member_checks"] <= r["eligible"]*r["max_product"],
            "member comparison count")
    require(r["pending_candidates"] <= r["pending"] <= r["conflicts"]
            and r["pending_candidates"] <= r["candidates"]
            and r["candidates"]-r["pending_candidates"] <= r["conflicts"]-r["pending"],
            "uncollected predecessor counts")
    require(r["pending_releasable"] <= r["releasable"] <= r["candidate_tasks"] <= r["candidates"]
            and r["candidate_tasks"] <= r["ready"] and r["pending_releasable"] <= r["pending_candidates"]
            and r["extra_checks"] <= r["candidates"], "counterfactual counts")
    a, b, m, n, u, v = (r[k] for k in EXAMPLE)
    if r["candidates"]:
        require(0 <= a < b < r["tasks"] and b-a <= 2 and m > 0 and n > 0 and
                1 < m*n <= r["max_product"] and {u, v} <= {0, 1, 2, 4}, "candidate example")
    else:
        require((a,b,m,n,u,v) == (-1,-1,0,0,-1,-1), "spurious example")


def ratio(num, den):
    return num / den if den else "N/A"


def parse(path, expected=None):
    events = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("---------"):
            continue
        events.append(json.loads(line))
    require(len(events) == 62, f"expected 62 events, got {len(events)}")
    scene = events[0]["scene"]
    require(scene in SCENES and (not expected or scene == expected), "scene mismatch")
    require(events[0] == dict(scene=scene, event="start", workers=3, window=3, warmup=5,
                              frames=60, margin=2), "unexpected start/config")
    require(events[-1] == dict(scene=scene, event="done", frames=60), "missing done")
    rows = []
    for frame, r in enumerate(events[1:-1], 6):
        require((r["event"], r["scene"], r["frame"]) == ("frame", scene, frame),
                f"expected {scene} frame {frame}")
        try:
            validate(r)
        except ValueError as e:
            raise ValueError(f"frame {frame}: {e}") from e
        rows.append(dict(scene=scene, **{k:r[k] for k in FIELDS},
                         collected_only=r["conflicts"]-r["pending"],
                         collected_only_candidates=r["candidates"]-r["pending_candidates"],
                         candidate_ratio=ratio(r["candidates"], r["conflicts"])))
    summary = dict(scene=scene, frames=len(rows))
    for key in COUNTS + ["collected_only", "collected_only_candidates"]:
        summary[key] = sum(r[key] for r in rows)
    for key in MAXIMA:
        summary[key] = max(r[key] for r in rows)
    summary["candidate_frames"] = sum(r["candidates"] > 0 for r in rows)
    summary["candidate_ratio"] = ratio(summary["candidates"], summary["conflicts"])
    summary["pending_ratio"] = ratio(summary["pending_candidates"], summary["pending"])
    return rows, summary


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("logs", type=Path, nargs="+", help="one raw SPARS_P3 logcat file per run")
    ap.add_argument("--out", type=Path, required=True, help="new output directory")
    ap.add_argument("--scene", choices=sorted(SCENES), help="require this scene for each run")
    args = ap.parse_args()
    frames, runs = [], []
    paths = set()
    for path in args.logs:
        if path.resolve() in paths:
            ap.error(f"duplicate log path: {path}")
        paths.add(path.resolve())
        try:
            expected = args.scene or (path.parent.name if path.parent.name in SCENES else None)
            rows, summary = parse(path, expected)
        except (ValueError, OSError, KeyError, TypeError) as e:
            ap.error(f"{path}: {e}")
        run = dict(run_id=len(runs)+1, source="/".join(path.parts[-3:]) if not path.is_absolute() else path.name)
        frames.extend({**run, **r} for r in rows)
        runs.append({**run, **summary})
    args.out.mkdir(parents=True, exist_ok=False)
    write_csv(args.out/"frames.csv", frames)
    write_csv(args.out/"runs.csv", runs)
    print(f"Validated {len(runs)} runs and {len(frames)} frames")


if __name__ == "__main__":
    main()
