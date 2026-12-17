#!/usr/bin/env python3
"""Local queue logic only. Synthetic inputs, no APK run, graphics or timing."""
from pathlib import Path
import json
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
CPP = Path("Spars/prf/app/src/main/cpp")
SOURCE = HERE.parent / "upstream" / CPP
TASKS = """
#pragma once
#include "../engine2d/rects/Rect.h"
#include <vector>
#include <memory>
enum Type { RECTS_DRAWTASK, CIRCLES_DRAWTASK, IMAGE_DRAWTASK, TEXTS_DRAWTASK, RRECTS_DRAWTASK };
struct DrawTask {
    Rect boundingBox_;
    std::vector<Rect> observedMembers;
    Type type;
    Type getType() { return type; }
};
struct DrawTaskList {
    std::vector<std::shared_ptr<DrawTask>> tasks;
    unsigned getTaskNum() { return tasks.size(); }
    std::shared_ptr<DrawTask> getDrawTask(unsigned i) { return tasks.at(i); }
};
"""
LOG = """
#pragma once
#include <cstdio>
#define ANDROID_LOG_INFO 4
#define __android_log_print(level, tag, ...) do { printf(__VA_ARGS__); puts(""); } while (false)
"""
MAIN = """
#include "utils/DrawResourceCollectorQueue.h"
#include <future>
#include <cassert>
using namespace std::chrono_literals;
int main() {
    DrawResourceCollectorQueue queue;
    auto box = [](int x){ return Rect::MakeXYWH(x, 0, 2, 2); };
    auto finish = [&](unsigned i){ queue.produce(std::make_shared<DrawResource>(DrawResource{i})); };
    for (std::string kind : {"hole", "margin", "text", "second", "collected"}) {
        DrawTaskList list;
        auto add = [&](std::vector<Rect> members, Type type = RECTS_DRAWTASK) {
            Rect total = members[0];
            for (const auto &r : members) total = getLargerRect(total, r);
            list.tasks.push_back(std::make_shared<DrawTask>(DrawTask{total, members, type}));
        };
        if (kind == "collected") add({box(20)});
        add({box(0), box(8)});
        if (kind == "second") add({box(4)}, IMAGE_DRAWTASK);
        add({box(kind == "margin" ? 3 : 4)}, kind == "text" ? TEXTS_DRAWTASK : IMAGE_DRAWTASK);
        queue.reset(&list);
        if (kind == "collected") {
            finish(1);
            assert(queue.consume()->taskId_ == 1);
        }
        finish(list.getTaskNum() - 1);
        auto result = std::async(std::launch::async, [&]{ return queue.consume()->taskId_; });
        assert(result.wait_for(100ms) == std::future_status::timeout);
        finish(0);
        assert(result.get() == 0);
        if (kind == "second") finish(1);
        if (kind == "second") assert(queue.consume()->taskId_ == 1);
        assert(queue.consume()->taskId_ == list.getTaskNum()-1);
        queue.report(kind.c_str(), 6, 0);
    }
}
"""


def exercise(work):
    cpp = work / CPP
    for name in ("utils/DrawResourceCollectorQueue.cpp", "utils/DrawResourceCollectorQueue.h",
                 "engine2d/rects/Rect.cpp", "engine2d/rects/Rect.h"):
        (cpp/name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SOURCE/name, cpp/name)
    subprocess.run(["git", "apply", "--include=" + str(CPP/"utils/*"), HERE/"observer.patch"],
                   cwd=work, check=True)
    shutil.copyfile(HERE.parent/"test_support/engine2d/DrawResource.h", cpp/"engine2d/DrawResource.h")
    for name, content in [("drawTaskContainer/DrawTaskList.h", TASKS),
                          ("android/log.h", LOG), ("check.cpp", MAIN)]:
        (cpp/name).parent.mkdir(parents=True, exist_ok=True)
        (cpp/name).write_text(content)
    subprocess.run(["g++", "-pthread", "-std=c++17", "-include", "stdexcept", "-I.", "check.cpp",
                    "utils/DrawResourceCollectorQueue.cpp", "engine2d/rects/Rect.cpp", "-o", "check"],
                   cwd=cpp, check=True)
    output = subprocess.check_output(["./check"], cwd=cpp, timeout=10, text=True)
    return {r["scene"]:r for r in map(json.loads, output.splitlines())}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        rows = exercise(Path(temp))
    for name, expected in {
        "hole": (1, 1, 1, 1, 0, 0),
        "margin": (1, 0, 1, 0, 0, 0),
        "text": (0, 0, 1, 0, 0, 0),
        "second": (1, 1, 1, 0, 1, 0),
        "collected": (1, 1, 0, 1, 0, 1),
    }.items():
        row = rows[name]
        observed = tuple(row[k] for k in ("eligible", "candidates", "pending", "releasable", "extra_checks", "early"))
        if observed != expected or row["conflicts"] != 1 or row["hits"] < 2:
            raise ValueError(row)
        print("PASS", name)
