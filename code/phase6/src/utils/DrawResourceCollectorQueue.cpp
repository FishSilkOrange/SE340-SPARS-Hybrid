//
// Created by richardwu on 11/25/24.
//

#include "DrawResourceCollectorQueue.h"
#include <cstdlib>
#include <android/log.h>
#include <cmath>
#include <algorithm>

void DrawResourceCollectorQueue::reset(DrawTaskList *drawTaskList) // 调用时务必确保queue_为空
{
    uint32_t len = drawTaskList->getTaskNum();
    drawResourceQueue_.resize(len); // 不必管原有值

    delete[] statusList_; // delete nullptr是可以的，为nop
    statusList_ = new std::atomic<DrawResourceStatus>[len];
    for (size_t i = 0; i < len; ++i) {
        statusList_[i].store(DrawResourceStatus::RENDERING);
    }

    possibleToCollect_.store(false);
    taskRendered_.store(0);

    drawTaskList_ = drawTaskList;
    priorityReturned_ = 0;
    seen_.assign(len, 0);
    submitted_ = early = releasedEarly = 0;
    generation_ = len ? drawTaskList->getDrawTask(0)->generation : 0;
}

void DrawResourceCollectorQueue::produce(const std::shared_ptr<DrawResource>& drawResource)
{
    // 工作线程在插入过程中无锁
    uint32_t taskId = drawResource->taskId_;
    if (taskId >= drawResourceQueue_.size() || drawResource->generation != generation_) {
        __android_log_print(ANDROID_LOG_ERROR, "SPARS_P6",
            R"({"event":"invalid_producer","task":%u,"tasks":%zu})",
            taskId, drawResourceQueue_.size());
        std::abort(); // Never index out of bounds or report this as a valid frame.
    }
    drawResourceQueue_[taskId] = drawResource;
    statusList_[taskId].store(DrawResourceStatus::RENDERED);
    taskRendered_.fetch_add(1);

    // 通过共享锁唤起收集（shared_lock在工作线程之间不会竞争）
    std::shared_lock<std::shared_mutex> lk(mtx_);
    possibleToCollect_.store(true); // 使用原子变量是因为多个producer会写入
    itemAdded_.notify_one();

}

std::shared_ptr<DrawResource> DrawResourceCollectorQueue::consume()
{
    while(true) {

        if (priorityReturned_ >= drawResourceQueue_.size()) {
            throw std::runtime_error("DrawResourceCollectorQueue::consume out of range error!");
        }

        DrawResourceStatus status = statusList_[priorityReturned_].load();

        // 如果头部任务渲染完成，直接返回
        if (status == DrawResourceStatus::RENDERED) {
            statusList_[priorityReturned_].store(DrawResourceStatus::COLLECTED);
            return drawResourceQueue_[priorityReturned_++];
        }
        else if (status == DrawResourceStatus::RENDERING) {
            // 有后续已渲染完成任务，可以考虑提前。在已经堆积太多时不考虑
            uint32_t taskRendered = taskRendered_.load();
            if (taskRendered > priorityReturned_ && taskRendered <= priorityReturned_ + MAX_COLLECT_REORDER) {
                std::vector<Rect> bbxs; // 所有需要检查的bbx
                for (uint32_t i = priorityReturned_; i < priorityReturned_ + MAX_COLLECT_REORDER; i++) {
                    // 提前失败
                    if (i >= drawTaskList_->getTaskNum()) {
                        break;
                    }

                    DrawResourceStatus curr = statusList_[i].load();

                    // 试图让该节点提前收集
                    if (curr == DrawResourceStatus::RENDERED) {
                        bool canCollectNow = true, released = false;
                        uint32_t j = priorityReturned_;
                        for (Rect bbx : bbxs) {
                            const auto before = j++;
                            if (!isOverlap(bbx, drawTaskList_->getDrawTask(i)->boundingBox_)) continue;
                            if (hybrid_ && canRelease(*drawTaskList_->getDrawTask(before),
                                                      *drawTaskList_->getDrawTask(i))) {
                                released = true;
                                continue;
                            }
                            canCollectNow = false;
                            break;
                        }
                        if (canCollectNow) {
                            if (i > priorityReturned_) {
                                ++early;
                                releasedEarly += released;
                            }
                            statusList_[i].store(DrawResourceStatus::COLLECTED);
                            return drawResourceQueue_[i]; // 不必去管priorityReturned_
                        } else {
                            break; // 提前失败
                        }
                    }
                    // 这是个需要被检查的bbx
                    else {
                        bbxs.push_back(drawTaskList_->getDrawTask(i)->boundingBox_);
                    }
                }
                // 提前失败
            }
        } else {
            // 头部任务之前已经COLLECTED
            priorityReturned_++;
            continue;
        }

        { // 锁范围
            std::unique_lock<std::shared_mutex> lk(mtx_);
            while (!possibleToCollect_.load()) {
                itemAdded_.wait(lk);
            }
            possibleToCollect_.store(false);
        }
    }
}


namespace {
bool valid(const Rect &r) {
    // Express end points in screen coordinates and reject degenerate extents.
    return std::isfinite(r.x_) && std::isfinite(r.y_) &&
           std::isfinite(r.x_ + r.w_) && std::isfinite(r.y_ + r.h_) &&
           r.x_ + r.w_ > r.x_ && r.y_ + r.h_ > r.y_;
}
bool known(DrawTask &task) {
    switch (task.getType()) {
        case RECTS_DRAWTASK: case CIRCLES_DRAWTASK:
        case IMAGE_DRAWTASK: case RRECTS_DRAWTASK: break;
        default: return false;
    }
    const Rect &box = task.boundingBox_;
    const size_t n = task.memberCount();
    if (!n || !valid(box)) return false;
    for (size_t i = 0; i < n; ++i) {
        const Rect r = task.memberBounds(i);
        if (!valid(r) || r.x_ < box.x_ || r.y_ < box.y_ ||
            r.x_ + r.w_ > box.x_ + box.w_ || r.y_ + r.h_ > box.y_ + box.h_) return false;
    }
    return true;
}
}

bool DrawResourceCollectorQueue::canRelease(DrawTask &a, DrawTask &b) {
    const auto m = a.memberCount(), n = b.memberCount();
    if ((m <= 1 && n <= 1) || !known(a) || !known(b)) return false;
    for (size_t i = 0; i < m; ++i) {
        const Rect r = a.memberBounds(i);
        // Same one-sided 2 px padding and half-open comparison as Phase 3.
        const Rect padded = Rect::MakeXYWH(r.x_-2, r.y_-2, r.w_+4, r.h_+4);
        if (!valid(padded) || !(padded.x_ < r.x_ && padded.y_ < r.y_ &&
            padded.x_ + padded.w_ > r.x_ + r.w_ && padded.y_ + padded.h_ > r.y_ + r.h_))
            return false;
        for (size_t j = 0; j < n; ++j) {
            if (isOverlap(padded, b.memberBounds(j))) return false;
        }
    }
    return true;
}

void DrawResourceCollectorQueue::recordSubmission(const DrawResource &resource) {
    const auto id = resource.taskId_;
    if (id >= seen_.size() || seen_[id] || resource.generation != generation_) {
        __android_log_print(ANDROID_LOG_ERROR, "SPARS_P6", "invalid submission %u", id);
        std::abort();
    }
    seen_[id] = 1;
    ++submitted_;
}
