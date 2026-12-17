#!/usr/bin/env python3
"""Pair-level resumable ADB sampler for the single designated AVD."""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from timing import digest, schedule, read_pair, log_rows, require

ADB = [os.environ.get("ADB_EXE","adb.exe"),"-s","emulator-5580"]
PKG = "com.android.prf"


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def command(args, timeout=40):
    data = subprocess.run(args, capture_output=True, timeout=timeout)
    if data.returncode:
        details=(data.stderr or data.stdout).decode(errors="replace")[-250:].strip()
        raise ValueError(f"{args[3:5]} failed ({data.returncode}): {details}")
    return data.stdout.decode(errors="replace").replace("\r","").strip()


def android(*args,timeout=40):
    return command([*ADB,*args],timeout)


def shell(*args):
    return android("shell",*args)


def running_pid():
    try:
        return shell("pidof",PKG)
    except ValueError:
        return ""


def capture_failure(folder,run):
    pid_path=folder/run["run_id"]/"pid.txt"
    pid=pid_path.read_text().strip() if pid_path.is_file() else ""
    queries={
        "crash.log": ("logcat","-b","crash","-d","-v","threadtime"),
        "failure.log": ("logcat","-b","main","-b","system","-d","-v","threadtime",
                        "SPARS_P6:V","AndroidRuntime:E","prf-android:E","DEBUG:V",
                        "ActivityManager:I","libc:E","Vulkan:E","*:S"),
        "exit-info.txt": ("shell","dumpsys","activity","exit-info",PKG),
    }
    if pid.isdecimal():
        queries["process.log"]=("logcat","-b","main","-b","system","-b","crash","-d",
                                "--pid="+pid,"-v","threadtime")
    for name,query in queries.items():
        try:
            text=android(*query)
            if name=="failure.log":
                text="\n".join(line for line in text.splitlines()
                    if "ActivityManager" not in line or PKG in line or (pid and pid in line))
        except Exception as e:
            text=f"Evidence unavailable: {e}"
        (folder/name).write_text(text+"\n")
    try:
        shell("am","force-stop",PKG)
    except Exception:
        pass


def device():
    require(android("emu","avd","name").splitlines()[0]=="SE340_Pixel_9_Pro_Fold_35","different AVD")
    require(shell("getprop","ro.build.version.sdk")=="35","not API 35")
    require(shell("cmd","device_state","print-state")=="2","not unfolded")
    require(shell("cat","/sys/devices/system/cpu/online")=="0-3","changed CPU configuration")
    require("2076x2152" in shell("wm","size"),"wrong display size")
    require(power_state()=="True","host not on AC power")


def power_state():
    try:
        return command(["powershell.exe","-NoProfile","-NonInteractive","-Command",
                        "(Get-CimInstance -ClassName BatteryStatus -Namespace root\\wmi | Select-Object -First 1).PowerOnline"],10)
    except (ValueError,OSError,subprocess.TimeoutExpired):
        return None


def snapshot():
    info = {"start":now(),"wsl_load":os.getloadavg(),"host_ac_power":power_state()}
    try:
        val = command(["powershell.exe","-NoProfile","-NonInteractive","-Command",
                       "(Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average"],10)
        info["host_cpu_percent"] = float(val)
    except (ValueError,OSError,subprocess.TimeoutExpired):
        info["host_cpu_percent"] = None
    return info


def launch(folder,r):
    folder.mkdir()
    (folder/"run.json").write_text(json.dumps(r,indent=2)+"\n")
    shell("am","force-stop",PKG)
    start=shell("am","start","-W","-n",PKG+"/.MainActivity","--es","scene",r["scene"],
                "--es","strategy",r["strategy"])
    (folder/"start.txt").write_text(start+"\n")
    require("Status: ok" in start,"application launch failed")
    pid=shell("pidof",PKG)
    require(pid.isdecimal(),"invalid PID")
    (folder/"pid.txt").write_text(pid+"\n")
    print(now(),r["run_id"],r["strategy"],"PID",pid,flush=True)
    # Collect system evidence only outside sampling. The APK times its own windows.
    time.sleep(25)
    for _ in range(60):
        raw=android("logcat","-d","--pid="+pid,"-v","raw","-s","SPARS_P6:V")
        (folder/"timing.log").write_text(raw+"\n")
        if '"event":"done"' in raw: break
        require(running_pid()==pid,f"PID {pid} exited before done")
        time.sleep(0.5)
    require(running_pid()==pid,f"PID {pid} changed after done")
    focus="\n".join(s for s in shell("dumpsys","activity","activities").splitlines()
                    if "mResumedActivity" in s or "topResumedActivity" in s)
    (folder/"foreground.txt").write_text(focus+"\n")
    require(PKG+"/.MainActivity" in focus,"not foreground")
    done,rows=log_rows(folder/"timing.log",r)
    print(now(),"validated",len(rows),"frames",flush=True)
    shell("am","force-stop",PKG)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("apk",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("stage",choices=["aa","ab","all"],default="all",nargs="?")
    p.add_argument("--limit",type=int,help="stop after this many new complete pairs")
    a=p.parse_args()
    sha=digest(a.apk)
    out=a.out
    out.mkdir(parents=True,exist_ok=True)
    manifest=out/"apk.sha256"
    if manifest.exists():
        require(manifest.read_text().strip()==sha,"different APK in output directory")
    device()
    manifest.write_text(sha+"\n")
    invocation=out/"sessions"/str(time.time_ns())
    invocation.mkdir(parents=True)
    gpu=[s.strip() for s in shell("dumpsys","SurfaceFlinger").splitlines() if s.strip().startswith("GLES:")]
    (invocation/"device.json").write_text(json.dumps(dict(start=now(),stage=a.stage,apk=a.apk.name,
        sha256=sha,api=35,abi=shell("getprop","ro.product.cpu.abi"),state=2,vcpu=4,
        graphics=gpu,display=shell("wm","size")),indent=2)+"\n")
    installed=android("install","-r","-t",command(["wslpath","-w",str(a.apk.resolve())]),timeout=180)
    require("Success" in installed,"installation failed")
    (invocation/"install.txt").write_text(installed+"\n")
    shell("input","keyevent","KEYCODE_WAKEUP")
    shell("wm","dismiss-keyguard")
    count=0
    for pair in schedule():
        r=pair[0]
        if a.stage=="aa" and r["mode"]!="AA": break
        folder=out/r["pair_id"]
        if (folder/"complete.txt").exists():
            read_pair(folder,pair,sha)
            continue
        if a.stage=="ab" and r["mode"]=="AA":
            raise ValueError("finish the A/A block first")
        if folder.exists():
            failed=out/"attempts"/(folder.name+"-"+str(time.time_ns()))
            failed.parent.mkdir(exist_ok=True)
            shutil.move(folder,failed)
        device()
        folder.mkdir()
        run=pair[0]
        try:
            (folder/"before.json").write_text(json.dumps(snapshot(),indent=2)+"\n")
            for run in pair:
                launch(folder/run["run_id"],run)
            device()
            (folder/"end.txt").write_text(now()+"\n")
            (folder/"complete.txt").write_text(sha+"\n")
            count+=1
        except BaseException as e:
            (folder/"failure.txt").write_text(f"{now()} {type(e).__name__} {e}\n")
            capture_failure(folder,run)
            raise
        if a.limit and count>=a.limit: break
    print(now(),"complete,",count,"new pairs",flush=True)


if __name__=="__main__":
    main()
