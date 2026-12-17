"""Shared fixed schedule and strict SPARS_P6 log decoding. No timing filters."""
from pathlib import Path
import hashlib
import json

TASKS = {"desktop-X5":103,"shopping-X5":114,"desktop-XT":143,"shopping-XT":131,
         "separate":2,"overlap":2,"hole":2}
SCENES = list(TASKS)
SECOND = 1000000000
APK = Path(__file__).resolve().parent/"spars-timing-x86_64-release.apk"


def digest(apk):
    return hashlib.sha256(Path(apk).read_bytes()).hexdigest()


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def schedule():
    for mode, count in [("AA",2),("AB",6)]:
        for k in range(count):
            for index,scene in enumerate(SCENES):
                order = "AA" if mode=="AA" else ("AB" if (k+index)%2==0 else "BA")
                pair_id = f"{mode}-{k+1:02d}-{scene}"
                yield [dict(mode=mode,scene=scene,order=order,pair_id=pair_id,
                            run_id=f"{pair_id}-{i}",position=i,strategy={"A":"AABB","B":"Hybrid"}[letter])
                       for i,letter in enumerate(order,1)]


def log_rows(path,run):
    events = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()
              if line.strip() and not line.startswith("---------")]
    require(len(events)>=3,"incomplete log")
    start,done = events[0],events[-1]
    scene,strategy = run["scene"],run["strategy"]
    require(start==dict(event="start",scene=scene,strategy=strategy,workers=3,window=3,
                        warmup=5,measure=20,seed=340,margin=2,width=2076,height=2016),"wrong start/config")
    require((done["event"],done["scene"],done["strategy"],done["tasks"],done["status"])==
            ("done",scene,strategy,TASKS[scene],"ok"),"invalid end/config")
    require(done["warm_frames"]>0 and done["warm_ns"]>=5*SECOND and
            done["measure_ns"]>=20*SECOND,"short measurement")
    rows = []
    for e in events[1:-1]:
        require(e["event"]=="batch" and e["offset"]==len(rows) and
                1<=len(e["rows"])<=12,"log gap or duplicate")
        rows.extend(e["rows"])
    require(len(rows)==done["frames"] and rows[0][0]==0,"frame count or origin")
    prev = 0
    for t,dt,early,released in rows:
        require(all(type(x) is int for x in (t,dt,early,released)) and
                prev<=t<20*SECOND and dt>0 and t+dt<=done["measure_ns"],"bad timestamp or duration")
        require(0<=released<=early<TASKS[scene] and (not released or strategy=="Hybrid"),
                "bad early count")
        prev = t+dt
    return done,rows


def read_pair(folder,pair,sha):
    require((folder/"complete.txt").read_text().strip()==sha,"wrong APK or incomplete pair")
    results=[]
    for r in pair:
        run=folder/r["run_id"]
        require(json.loads((run/"run.json").read_text()) == r,"wrong run manifest")
        require("Status: ok" in (run/"start.txt").read_text() and
                "com.android.prf/.MainActivity" in (run/"foreground.txt").read_text(),"application state")
        results.append(log_rows(run/"timing.log",r))
    return results
