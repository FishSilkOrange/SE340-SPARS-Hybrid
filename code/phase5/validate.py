#!/usr/bin/env python3
"""Validate SPARS_P5 frame identities, controlled decisions, traces and exact RGBA screenshots."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import zlib

CONTROL = "separate hole overlap multi contact tiny alpha text margin2".split()
SCENES = CONTROL + "desktop-X5 shopping-X5 desktop-XT shopping-XT".split()
GROUPS = ["Serial1","Serial2","AABB","Hybrid"]
TRACE = "id generation worker begin_ns draw_end_ns ready_ns submit_ns type x y w h".split()
TEST = "before after hit pending released tested_ns".split()
HERE = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def chunks(events, name):
    rows = []
    for e in events:
        if e["event"] == name:
            require(e["offset"] == len(rows) and 1 <= len(e["rows"]) <= 6, f"{name} chunk mismatch")
            rows.extend(e["rows"])
    return rows


def frame_check(f, strategy, scene, i):
    require((f["strategy"], f["scene"], f["frame"]) == (strategy, scene, i), "frame ID/config")
    require(f["present"] == 0 and f["submitted"] == f["tasks"] > 0 and
            not any(f[k] for k in ("missing","duplicates","invalid","stale")), f"frame {i} identity/present")
    require(f["pending"] <= f["conflicts"] <= f["hits"] <= f["checks"] and
            f["pending_released"] <= f["released"] <= f["conflicts"] and
            f["pending_released"] <= f["pending"] and
            f["released"] <= f["releases"] <= f["eligible"] <= f["hits"] and
            f["pending_released_early"] <= f["released_early"] <= f["early"] < f["tasks"] and
            f["releases"]*2 <= f["member_checks"] <= f["eligible"]*f["max_product"], "counter relations")
    if strategy != "Hybrid":
        require(not any(f[k] for k in ("member_checks","releases","eligible","max_product",
                                       "released_early","pending_released_early")), "unexpected refinement")
    if strategy == "Serial":
        require(f["checks"] == f["early"] == 0, "serial reordered")


def audit_trace(f, trace, tests):
    ids = [r[0] for r in trace]
    n = f["tasks"]
    require(sorted(ids) == list(range(n)), "not a permutation")
    by_id = sorted(trace, key=lambda t:t[0])
    require(len(tests) == f["checks"], "comparison count")
    require([r[6] for r in trace] == sorted(r[6] for r in trace), "submission timeline")
    for r in trace:
        require(len(r) == len(TRACE) and r[1] == 6 and r[2] in (0,1,2)
                and 0 <= r[3] <= r[4] <= r[5] <= r[6], f"bad task {r}")
    hits, releases, pending, freed = [], [], set(), set()
    for a,b,hit,waiting,released,t in tests:
        require(0 <= a < b < n and b-a <= 2 and hit in (0,1) and waiting in (0,1)
                and 0 <= released <= hit and by_id[b][5] <= t <= by_id[b][6], "comparison timing")
        require(t <= by_id[a][6] if waiting else t >= by_id[a][6], "predecessor status")
        if hit:
            hits.append((a,b))
            if waiting:
                pending.add((a,b))
        if released:
            releases.append((a,b))
            if waiting:
                freed.add((a,b))
    require((len(hits),len(set(hits)),len(pending),len(releases),len(set(releases)),len(freed)) ==
            tuple(f[k] for k in ("hits","conflicts","pending","releases","released","pending_released")),
            "pair/event count mismatch")
    # Every inversion must have an actual successful scan of all earlier unresolved tasks.
    live, early, via, pending_via = set(range(n)), 0, 0, 0
    for i in ids:
        head = min(live)
        if i > head:
            early += 1
            last = [row for row in tests if row[1] == i][-(i-head):]
            require(i-head <= 2 and [t[0] for t in last] == list(range(head,i)) and
                    all(t[2] == t[4] and t[3] == int(t[0] in live) for t in last),
                    f"unsupported inversion at {i}")
            via += any(t[4] for t in last)
            pending_via += any(t[3] and t[4] for t in last)
        live.remove(i)
    require((early,via,pending_via) == (f["early"],f["released_early"],f["pending_released_early"]),
            "early count mismatch")
    return by_id


def controlled(scene, strategy, geo, gates, by_id, trace, tests, frame):
    last = 2 if scene == "multi" else 1
    require(len(geo) == len(trace) == last+1 and len(gates) == 1, "controlled task/gate count")
    for i,g in enumerate(geo):
        require((g["id"],g["type"],g["box"]) == (i,by_id[i][7],by_id[i][8:]), "geometry mismatch")
    require(geo[0]["type"] == 0 and geo[0]["box"] == [260,700,1440,400] and
            geo[0]["members"] == [[260,700,400,400],[1300,700,400,400]], "first batch")
    if scene == "multi":
        require(geo[1]["type"] == 4 and geo[1]["members"] == [[780,730,400,340]], "middle task")
    if scene == "text":
        require(geo[last]["type"] == 3 and geo[last]["members"] == [], "text fallback")
    else:
        left = dict(overlap=510,alpha=510,contact=660,tiny=661,margin2=662).get(scene,830)
        require(geo[last]["type"] == (4 if scene == "alpha" else 1) and
                geo[last]["members"] == [[left,1250 if scene=="separate" else 750,300,300]], "foreground")
    gate = gates[0]
    require(gate["frame"] == 6 and by_id[last][5] <= gate["ns"] <= min(r[3] for r in by_id[:-1])
            and gate["why"] == ("published" if strategy=="Serial" else "tested"), "invalid handshake")
    order = [r[0] for r in trace]
    if strategy == "Serial":
        require(order == list(range(last+1)), "serial order")
        return
    hit = int(scene != "separate")
    release = int(strategy == "Hybrid" and scene in ("hole","margin2","multi"))
    require(tests and tests[0][:5] == [0,last,hit,1,release] and tests[0][5] <= gate["ns"],
            "first decision")
    if scene == "multi":
        require(order.index(1) < order.index(2), "crossed true overlap")
        if strategy == "Hybrid":
            require(len(tests) >= 2 and tests[1][:5] == [1,2,1,1,0] and tests[1][5] <= gate["ns"],
                    "second predecessor missing")
    else:
        require(order == ([1,0] if release or not hit else [0,1]), "wrong controlled order")
    if scene in ("separate","text"):
        require(frame["member_checks"] == 0, "unexpected member checks")
    elif strategy == "Hybrid":
        require(frame["member_checks"] > 0, "missing member test")


def read_log(folder, scene, strategy):
    require("com.android.prf/.MainActivity" in (folder/"foreground.txt").read_text(), "foreground app")
    require("Status: ok" in (folder/"start.txt").read_text(), "startup")
    records = [json.loads(line) for line in (folder/"diagnostics.log").read_text().splitlines()
               if line.strip() and not line.startswith("---------")]
    def select(event):
        return [e for e in records if e["event"] == event]
    require(all(e["event"] in {"surface","start","frame","gate","geometry","submit","test","done"}
                for e in records), "unexpected event")
    start, = select("start")
    done, = select("done")
    require(start == dict(event="start",scene=scene,strategy=strategy,workers=3,window=3,
                          seed=340,target=6,margin=2,width=2076,height=2016), "configuration")
    require(done == dict(event="done",scene=scene,strategy=strategy,frame=6,idle=0), "completion")
    views = select("surface")
    require(views and [r["event"] for r in records if r["event"] not in
                     ("surface","gate","geometry","submit","test")] == ["start"]+["frame"]*6+["done"],
            "incomplete recording")
    view = views[-1]
    require(view["w"] == start["width"] and view["h"] == start["height"], "surface size")
    frames, trace, tests = select("frame"), chunks(records,"submit"), chunks(records,"test")
    for i,f in enumerate(frames,1):
        frame_check(f,strategy,scene,i)
    by_id = audit_trace(frames[-1],trace,tests)
    if scene in CONTROL:
        controlled(scene,strategy,select("geometry"),select("gate"),by_id,trace,tests,frames[-1])
    else:
        require(not select("gate") and not select("geometry"), "forced public scheduling")
    return frames,trace,tests,view


W,H = 2076,2152


def decode(path):
    with path.open("rb") as file:
        header = file.read(26)
    require(header.startswith(b"\x89PNG\r\n\x1a\n") and
            struct.unpack(">IIBB",header[16:]) == (W,H,8,6), "expected full-screen RGBA8 PNG")
    raw = subprocess.check_output(["ffmpeg","-v","error","-xerror","-i",str(path),
                                   "-f","rawvideo","-pix_fmt","rgba","-"])
    require(len(raw) == W*H*4, "invalid screenshot data")
    return raw


def check_colors(raw,view,scene):
    def pixel(x,y):
        off = 4*((view["y"]+y)*W+view["x"]+x)
        return tuple(raw[off:off+3])
    blue, red = (32,96,224), (224,32,64)
    if scene not in CONTROL:
        palette = {pixel(x,y) for x in range(100,1300,35) for y in range(100,1550,35)}
        require(len(palette) > 20, "insufficient public scene content")
        return
    require(pixel(400,900) == blue == pixel(1500,900), "missing blue batch")
    if scene == "text":
        require(sum(pixel(x,y)[1] < 100 for y in range(810,990,2) for x in range(840,1080,2)) > 100,
                "missing glyphs")
    elif scene == "alpha":
        for x,bg in [(590,blue),(720,(255,255,255))]:
            expected = [round((128*r+127*b)/255) for r,b in zip(red,bg)]
            require(all(abs(u-v)<=1 for u,v in zip(pixel(x,900),expected)), "incorrect alpha blend")
    else:
        x = dict(overlap=590,contact=810,tiny=811,margin2=812).get(scene,980)
        require(pixel(x,1400 if scene=="separate" else 900)==red, "missing foreground")
        if scene == "multi":
            require(pixel(800,900)==(255,150,32), "missing overlapping middle task")


def save_mask(path,mask):
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    header = struct.pack(">IIBBBBB",W,H,8,0,0,0,0)
    rows = b"".join(b"\0"+mask[y*W:(y+1)*W] for y in range(H))
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",header)+chunk(b"IDAT",zlib.compress(rows))+chunk(b"IEND",b""))


def compare(a,b,view,path):
    # Same comparator for the predeclared translations and all validation runs.
    require(len(a)==len(b)==4*W*H, "comparison dimensions")
    mask = bytearray(W*H)
    changed = visible = 0
    x1,y1 = max(view["left"],view["x"]),max(view["top"],view["y"])
    x2,y2 = min(view["right"],view["x"]+view["w"]),min(view["bottom"],view["y"]+view["h"])
    require(0 <= x1 < x2 <= W and 0 <= y1 < y2 <= H, "invalid application bounds")
    if a != b:
        for y in range(H):
            start,end = y*W*4,(y+1)*W*4
            if a[start:end] == b[start:end]:
                continue
            for x in range(W):
                i = start + 4*x
                if a[i:i+4] != b[i:i+4]:
                    changed += 1
                    visible += x1 <= x < x2 and y1 <= y < y2
                    mask[y*W+x] = 255
    save_mask(path,mask)
    return dict(pixels=W*H,errors=changed,visible_pixels=(x2-x1)*(y2-y1),visible_errors=visible,
                outside_errors=changed-visible,diff=path.name)


def write(path, rows):
    if rows:
        with path.open("w",encoding="utf-8",newline="") as stream:
            writer = csv.DictWriter(stream,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw",type=Path)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--apk",type=Path,help="verify local APK digest for a new run")
    p.add_argument("--groups",nargs="+",choices=GROUPS,default=GROUPS)
    p.add_argument("--scenes",nargs="+",choices=SCENES,default=SCENES)
    args = p.parse_args()
    if args.groups[0]!="Serial1" or len(set(args.groups))!=len(args.groups) or len(set(args.scenes))!=len(args.scenes):
        p.error("Serial1 must be first. Use each group and scene once.")
    out = args.out
    out.mkdir(parents=True,exist_ok=False)
    (out/"diff").mkdir()
    apk = args.apk or HERE/"spars-validation-v2-x86_64-debug.apk"
    if args.apk is not None or apk.is_file():
        digest = hashlib.sha256(apk.read_bytes()).hexdigest()
    else:
        digest, = [line.split()[-1] for line in (HERE/"verification.txt").read_text().splitlines()
                   if line.startswith("SHA-256: ")]
        require(len(digest)==64 and all(c in "0123456789abcdef" for c in digest), "APK metadata")
        print("No APK provided. Cross-checking recorded SHA-256 against verification.txt:", digest)
    summary, frames, submissions, decisions, differences, errors = [], [], [], [], [], []
    for scene in args.scenes:
        reference = None
        for group in args.groups:
            folder = args.raw/group/scene
            strategy = "Serial" if group.startswith("Serial") else group
            key = dict(scene=scene,group=group)
            try:
                device = (folder.parent/"device.txt").read_text()
                require(digest in device and f"strategy={strategy}" in device, "APK or strategy mismatch")
                rows, trace, tests, view = read_log(folder,scene,strategy)
                raw = decode(folder/"screen.png")
                if group == "Serial1":
                    reference, base_view, base_geom = raw, view, sorted((r[0],r[7:]) for r in trace)
                else:
                    require(reference is not None, "no validated Serial1 input")
                    stats = compare(reference,raw,view,out/"diff"/f"{scene}-{group}.png")
                    differences.append(dict(**key,**stats))
                    if stats["errors"]:
                        errors.append(f"{scene}/{group}: {stats['errors']} full-screen mismatches")
                    require(view == base_view and sorted((r[0],r[7:]) for r in trace)==base_geom,
                            "reference surface or task geometry mismatch")
                check_colors(raw,view,scene)
                frames.extend({**key,**r} for r in rows)
                submissions.extend(dict(**key,rank=i,**dict(zip(TRACE,r))) for i,r in enumerate(trace))
                decisions.extend(dict(**key,rank=i,**dict(zip(TEST,r))) for i,r in enumerate(tests))
                summary.append({**key,**rows[-1],"order":" ".join(str(r[0]) for r in trace),
                                "rgba_sha256":hashlib.sha256(raw).hexdigest()})
            except (ValueError,KeyError,TypeError,OSError,IndexError,subprocess.CalledProcessError) as e:
                errors.append(f"{scene}/{group}: {e}")
    if {"tiny","margin2"} <= set(args.scenes):
        first,second = (args.raw/"Serial1"/s for s in ("tiny","margin2"))
        try:
            view = read_log(first,"tiny","Serial")[-1]
            sensitivity = compare(decode(first/"screen.png"),decode(second/"screen.png"),
                                  view,out/"diff"/"sensitivity-tiny-margin2.png")
            write(out/"sensitivity.csv",[dict(reference="Serial1/tiny",test="Serial1/margin2",**sensitivity)])
            require(0 < sensitivity["visible_errors"] == sensitivity["errors"],"one-pixel shift self-test")
        except (ValueError,KeyError,TypeError,OSError,IndexError,subprocess.CalledProcessError) as e:
            errors.append(f"sensitivity: {e}")
    for name,items in [("runs",summary),("frames",frames),("submissions",submissions),
                       ("decisions",decisions),("pixels",differences)]:
        write(out/(name+".csv"),items)
    status = dict(groups=args.groups,scenes=args.scenes,runs=len(summary),frames=len(frames),
                  comparisons=len(differences),errors=errors)
    (out/"validation.json").write_text(json.dumps(status,indent=2)+"\n")
    print(json.dumps(status))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
