#!/usr/bin/env python3
"""Recheck unmodified Android logs before reporting frame-, run-, pair- and scene-level tables."""
from pathlib import Path
import argparse
import csv
import math
import statistics
from timing import APK, SCENES, SECOND, digest, read_pair, require, schedule

median = statistics.median


def quantile(values, p):
    ordered = sorted(values)
    i = (len(ordered)-1)*p
    lo = math.floor(i)
    return ordered[lo]+(ordered[math.ceil(i)]-ordered[lo])*(i-lo)


def run_summary(r,done,rows):
    ms = [row[1]/1e6 for row in rows]
    return dict(**r, status="ok", frames=len(rows), tasks=done["tasks"],
                warm_frames=done["warm_frames"], warm_s=done["warm_ns"]/SECOND,
                measure_s=done["measure_ns"]/SECOND, cpu_frame_median_ms=median(ms),
                cpu_frame_p95_ms=quantile(ms,0.95), early=sum(t[2] for t in rows),
                released_early=sum(t[3] for t in rows), released_early_frames=sum(t[3]>0 for t in rows))


def paired(runs):
    first = runs[0]
    a,b = runs[::-1] if first["order"]=="BA" else runs
    out = {k:first[k] for k in ("scene","mode","pair_id","order")}
    out.update(run_a=a["run_id"],run_b=b["run_id"],status="ok")
    for q in ("median","p95"):
        key=f"cpu_frame_{q}_ms"
        out[f"a_{q}_ms"] = a[key]
        out[f"b_{q}_ms"] = b[key]
        out[f"delta_{q}_ms"] = a[key]-b[key]
        out[f"ratio_{q}"] = a[key]/b[key]
    return out


def aggregate(scene,pairs):
    aa = [p for p in pairs if p["mode"]=="AA" and p["scene"]==scene]
    ab = [p for p in pairs if p["mode"]=="AB" and p["scene"]==scene]
    out = dict(scene=scene,aa_pairs=len(aa),ab_pairs=len(ab),ab_order=sum(p["order"]=="AB" for p in ab),
               ba_order=sum(p["order"]=="BA" for p in ab))
    for q in ("median","p95"):
        spacing = [abs(p[f"delta_{q}_ms"]) for p in aa]
        out[f"aa_abs_{q}_ms"] = median(spacing) if spacing else ""
        out[f"aa_max_abs_{q}_ms"] = max(spacing) if spacing else ""
        for key in (f"a_{q}_ms",f"b_{q}_ms",f"delta_{q}_ms",f"ratio_{q}"):
            out[key] = median(p[key] for p in ab) if ab else ""
        out[f"hybrid_wins_{q}"] = sum(p[f"delta_{q}_ms"]>0 for p in ab)
    return out


def save(path,records):
    with path.open("w",encoding="utf-8",newline="") as out:
        writer=csv.DictWriter(out,fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw",type=Path)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--apk",type=Path,help="verify local APK digest for a new run")
    p.add_argument("--partial",action="store_true",help="only summarize pairs with a completion marker")
    args=p.parse_args()
    if args.apk is not None or APK.is_file():
        sha=digest(args.apk or APK)
    else:
        sha, = [line.split()[-1] for line in (APK.parent/"verification.txt").read_text().splitlines()
                if line.startswith("SHA-256: ")]
        require(len(sha)==64 and all(c in "0123456789abcdef" for c in sha),"APK metadata")
        print("No APK provided. Cross-checking recorded SHA-256 against verification.txt:",sha)
    require((args.raw/"apk.sha256").read_text().strip()==sha,"unexpected APK")
    frames,runs,pairs=[],[],[]
    for pair in schedule():
        folder=args.raw/pair[0]["pair_id"]
        if args.partial and not (folder/"complete.txt").exists(): continue
        for r,(done,rows) in zip(pair,read_pair(folder,pair,sha)):
            runs.append(run_summary(r,done,rows))
            for frame,(t,dt,early,released) in enumerate(rows,done["warm_frames"]+1):
                frames.append(dict(**r,frame=frame,start_ns=t,cpu_frame_ns=dt,
                                   early=early,released_early=released))
        pairs.append(paired(runs[-2:]))
    require(pairs,"no complete pairs")
    scenes=[aggregate(s,pairs) for s in SCENES]
    if not args.partial:
        require(len(runs)==112 and len(pairs)==56 and all(
            s["aa_pairs"]==2 and s["ab_order"]==s["ba_order"]==3 for s in scenes),"incomplete design")
    args.out.mkdir(parents=True,exist_ok=False)
    for name,rows in [("frames",frames),("runs",runs),("pairs",pairs),("scenes",scenes)]:
        save(args.out/(name+".csv"),rows)
    print("Validated",len(frames),"measured frames,",len(runs),"launches,",len(pairs),"pairs")


if __name__=="__main__":
    main()
