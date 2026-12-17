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
    size_t memberCount() const { return observedMembers.size(); }
    Rect memberBounds(size_t i) const { return observedMembers.at(i); }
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
#include <limits>
using namespace std::chrono_literals;
int main() {
    DrawResourceCollectorQueue queue;
    auto finish = [&](unsigned i){ queue.produce(std::make_shared<DrawResource>(DrawResource{i})); };
    auto consume = [&](unsigned i) {
        auto task = queue.consume();
        assert(task->taskId_ == i);
        queue.recordSubmission(task->taskId_);
    };
    auto box = [](float x){ return Rect::MakeXYWH(x,0,2,2); };
    for (bool hybrid : {false, true}) {
        queue.setHybrid(hybrid);
        for (std::string kind : {"separate", "hole", "margin", "text", "second", "collected",
                                 "overlap", "single", "invalid", "missing", "outside", "two"}) {
            DrawTaskList list;
            auto add = [&](std::vector<Rect> members, Type type = RECTS_DRAWTASK) {
                Rect total = members[0];
                for (const auto &r : members) total = getLargerRect(total, r);
                list.tasks.push_back(std::make_shared<DrawTask>(DrawTask{total, members, type}));
            };
            if (kind == "collected") add({box(20)});
            if (kind == "single") add({box(4)});
            else add({box(0), box(8)});
            if (kind == "second") add({box(4)}, IMAGE_DRAWTASK);
            if (kind == "two") add({box(0), box(12)}, CIRCLES_DRAWTASK);
            float x = kind == "margin" ? 3.99f : kind == "overlap" ? 7 :
                      kind == "separate" ? 14 : 4;
            add({box(x)}, kind == "text" ? TEXTS_DRAWTASK : IMAGE_DRAWTASK);
            auto &first = list.tasks.front()->observedMembers;
            if (kind == "invalid") first[0] = box(std::numeric_limits<float>::quiet_NaN());
            if (kind == "missing") first.clear();
            if (kind == "outside") first[0] = box(-12);
            queue.reset(&list);
            if (kind == "collected") { finish(1); consume(1); }
            const unsigned last = list.getTaskNum()-1;
            finish(last);
            const bool allow = kind == "separate" ||
                (hybrid && (kind == "hole" || kind == "two" || kind == "collected"));
            if (allow) {
                consume(last);
                finish(0); consume(0);
                if (kind == "two") { finish(1); consume(1); }
            } else {
                auto result = std::async(std::launch::async, [&]{ consume(0); });
                assert(result.wait_for(100ms) == std::future_status::timeout);
                finish(0);
                result.get();
                if (kind == "second" || kind == "two") { finish(1); consume(1); }
                consume(last);
            }
            queue.report(kind.c_str(), 6, 0);
        }
    }
    // Deliberately corrupt the instrumented ID stream to check all three counters.
    DrawTaskList list;
    list.tasks.resize(2);
    queue.reset(&list);
    for (unsigned i : {0,0,7}) queue.recordSubmission(i);
    queue.report("badids", 6, 0);
}
"""


def exercise(work):
    cpp = work / CPP
    for name in ("utils/DrawResourceCollectorQueue.cpp", "utils/DrawResourceCollectorQueue.h",
                 "engine2d/rects/Rect.cpp", "engine2d/rects/Rect.h"):
        (cpp/name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SOURCE/name, cpp/name)
    subprocess.run(["git", "apply", "--include=" + str(CPP/"utils/*"), HERE/"hybrid.patch"],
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
    return list(map(json.loads, output.splitlines()))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        rows = exercise(Path(temp))
    bad = rows.pop()
    if (bad["missing"], bad["duplicates"], bad["invalid"]) != (1, 1, 1):
        raise ValueError(bad)
    from parse import check
    if len(rows) != 24:
        raise ValueError("incomplete run")
    for r in rows:
        name, hybrid = r["scene"], r["strategy"] == "Hybrid"
        check(r, r["strategy"])
        releases = {"hole": 1, "second": 1, "collected": 1, "two": 2}.get(name, 0) if hybrid else 0
        actual = int(releases > 0 and name != "second")
        expected = (releases, actual, actual if name != "collected" else 0,
                    actual + int(name in ("collected", "separate")))
        if tuple(r[k] for k in ("released", "released_early", "pending_released_early", "early")) != expected:
            raise ValueError(r)
        if name in ("text", "separate", "invalid", "missing", "single", "outside") and r["member_checks"]:
            raise ValueError(r)
        if hybrid and name == "second" and (r["conflicts"] != 2 or r["releases"] < 2):
            raise ValueError(r)
        print("PASS", r["strategy"], name)
    print("PASS submission counters")
