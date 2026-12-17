// Copyright 2016 Google Inc. All Rights Reserved.
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

#include "VulkanMain.hpp"

#include "log.h"

// Vulkan相关
#include "vulkan/utils.h"
#include "vulkan/instance.h"
#include "vulkan/surface.h"
#include "vulkan/physical_device.h"
#include "vulkan/queue_family_index.h"
#include "vulkan/device.h"
#include "vulkan/queue.h"
#include "vulkan/swapchain.h"
#include "vulkan/render_pass.h"
#include "vulkan/frame_buffers.h"
#include "vulkan/command_pool.h"
#include "vulkan/command_buffers.h"
#include "vulkan/sync_objects.h"
#include "vulkan/pipeline_cache.h"

#include "engine2d/image_layout.h"
#include "engine2d/BufferManager.h"
#include "engine2d/PipelineManager.h"
#include "engine2d/ImageManager.h"
#include "engine2d/Engine2D.h"

#include "renderTree/RenderNode.h"
#include "renderTree/AnimationsList.h"

#include "drawTaskContainer/DrawTaskList.h"

#include "renderWorker/RenderWorkerPool.h"

#include "treeParser/TreeParser.h"
#include "config.h"

#include <vulkan_wrapper.h>

#include <cassert>
#include <cstring>
#include <vector>
#include <cstdlib>
#include <chrono>
#include <android/trace.h>
#include <android/log.h>
#include <jni.h>
#include <atomic>
#include <sstream>

namespace {
const char *const scenes[] = {"desktop-X5","desktop-XT","shopping-X5","shopping-XT",
                              "separate","overlap","hole"};
std::atomic<unsigned> chosen{0};
std::atomic<bool> chooseHybrid{false};
const char *currentScene = nullptr;
const char *strategy = nullptr;
using Ns = long long;
constexpr Ns SECOND = 1000000000LL;
Ns clockNs() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
struct Sample { Ns start, elapsed; unsigned early, releasedEarly; };
std::vector<Sample> samples;
Ns firstStart = 0, measureStart = 0;
unsigned generation = 0, taskCount = 0, warm = 0;
bool finished = false;
void exportSamples(Ns elapsed) {
    // No logging, formatting or IPC during the timed segment.
    for (size_t i=0; i<samples.size(); i+=12) {
        std::ostringstream s;
        s << "{\"event\":\"batch\",\"offset\":" << i << ",\"rows\":[";
        for (size_t j=i; j<samples.size() && j<i+12; ++j) {
            const Sample &r = samples[j];
            if (j != i) s << ",";
            s << "[" << r.start << "," << r.elapsed << "," << r.early << "," << r.releasedEarly << "]";
        }
        s << "]}";
        __android_log_print(ANDROID_LOG_INFO, "SPARS_P6", "%s", s.str().c_str());
    }
    __android_log_print(ANDROID_LOG_INFO,"SPARS_P6",
        R"({"event":"done","scene":"%s","strategy":"%s","tasks":%u,"warm_frames":%u,"warm_ns":%lld,)"
        R"("frames":%zu,"measure_ns":%lld,"status":"ok"})",
        currentScene,strategy,taskCount,warm,measureStart-firstStart,samples.size(),elapsed);
    finished = true;
}
}

// Run before GameActivity starts its native thread. Only constants enter a path.
extern "C" JNIEXPORT void JNICALL
Java_com_android_prf_MainActivity_setScene(JNIEnv *env, jclass, jstring name, jboolean hybrid) {
    chooseHybrid.store(hybrid == JNI_TRUE);
    chosen.store(0);
    if (!name) return;
    const char *key = env->GetStringUTFChars(name, nullptr);
    if (!key) return;
    for (unsigned i = 0; i < sizeof(scenes)/sizeof(*scenes); ++i) {
        if (std::strcmp(key, scenes[i]) == 0) chosen.store(i);
    }
    env->ReleaseStringUTFChars(name, key);
}

VulkanDeviceInfo deviceInfo;
VulkanSwapchainInfo swapchainInfo;
VulkanRenderInfo renderInfo;
VkCommandPool uploadPool = VK_NULL_HANDLE;

RenderWorkerPool renderWorkerPool;

RenderNode *rootNode; // 所需绘制内容（渲染树）的根节点
AnimationsList animationsList; // 所有动画列表
uint64_t frameIndex = 0; // TODO: 移入vsync


// Generate original commands. IDs and batches still come from DrawTaskList.
RenderNode *validationTree(const std::string &name) {
    auto *root = new RenderNode(nullptr,0,0,0,1940,1750);
    Paint blue, red, orange;
    blue.setColor(0xff2060e0);
    red.setColor(name == "alpha" ? 0x80e02040 : 0xffe02040);
    orange.setColor(0xffff9620);
    for (int x : {260,1300}) {
        Rect r = Rect::MakeXYWH(x,700,400,400);
        root->addDrawCmd(std::make_shared<RectDrawCmd>(blue,r));
    }
    if (name == "multi") {
        auto mid = RRect::MakeXYWHR(780,730,400,340,40);
        root->addDrawCmd(std::make_shared<RRectDrawCmd>(orange,mid));
    }
    if (name == "alpha") {
        auto front = RRect::MakeXYWHR(510,750,300,300,40);
        root->addDrawCmd(std::make_shared<RRectDrawCmd>(red,front));
    } else if (name == "text") {
        auto label = Text::MakeText(845,825,90,"ABC","/system/fonts/DroidSans.ttf");
        root->addDrawCmd(std::make_shared<TextDrawCmd>(red,label));
    } else {
        float left = name == "overlap" ? 510 : name == "contact" ? 660 :
                     name == "tiny" ? 661 : name == "margin2" ? 662 : 830;
        auto front = Circle::MakeXYR(left+150, name == "separate" ? 1400 : 900, 150);
        root->addDrawCmd(std::make_shared<CircleDrawCmd>(red,front));
    }
    return root;
}

RenderNode *testRenderTree() {
    /* 根节点 */
    RenderNode *rootNode = new RenderNode(nullptr, 0, 0, 0, 1000, 2000);

    for(int i = 0; i < 700; i++) {
        /* 节点 */
        RenderNode *rectNode = new RenderNode(rootNode, i+1, rand()%900, rand()%1900, 300, 100);
        rootNode->addChild(rectNode);

        // 选取一个随机图元
        int g = rand() % 5;

        if (g == 0) {
            Paint paint;
            paint.setColor(rand());
            RRect rrect = RRect::MakeXYWHR(0, 0, 300, 100, 20);
            auto rrectCmd = std::make_shared<RRectDrawCmd>(paint, rrect);
            rectNode->addDrawCmd(rrectCmd);
        } else if (g == 1) {
            Paint paint;
            paint.setColor(rand());
            Text text = Text::MakeText(30, 20, 50, "AAABBB", "/system/fonts/DroidSans.ttf");
            auto textCmd = std::make_shared<TextDrawCmd>(paint, text);
            rectNode->addDrawCmd(textCmd);
        } else if (g == 2) {
            Paint paint;
            Image image = Image::MakeImage(Rect::MakeXYWH(50, 0, 100, 100), "Texture/icon1.png");
            auto imageCmd = std::make_shared<ImageDrawCmd>(paint, image);
            rectNode->addDrawCmd(imageCmd);
        } else if (g == 3) {
            Paint paint;
            paint.setColor(rand());
            Rect rect = Rect::MakeXYWH(0, 0, 300, 100);
            auto rectCmd = std::make_shared<RectDrawCmd>(paint, rect);
            rectNode->addDrawCmd(rectCmd);
        } else if (g == 4) {
            Paint paint;
            paint.setColor(rand());
            Circle circle = Circle::MakeXYR(50, 50, 50);
            auto circleCmd = std::make_shared<CircleDrawCmd>(paint, circle);
            rectNode->addDrawCmd(circleCmd);
        }

    }
    return rootNode;
}

/*
 * setImageLayout():
 *    Helper function to transition color buffer layout
 */
void setImageLayout(VkCommandBuffer cmdBuffer, VkImage image,
                    VkImageLayout oldImageLayout, VkImageLayout newImageLayout,
                    VkPipelineStageFlags srcStages,
                    VkPipelineStageFlags destStages);

// InitVulkan: Vulkan状态的初始化
//   Initialize Vulkan Context when android application window is created
//   upon return, vulkan is ready to draw frames
bool InitVulkan(android_app *app) {

    // 获取libvulkan.so中含有的vulkan函数
    if (!InitVulkan()) {
        LOGE("Vulkan is unavailable, install vulkan and re-start");
        return false;
    }

    // 依次创建vulkan全局数据结构
    deviceInfo.instance_ = getInstance();
    deviceInfo.surface_ = getSurface(deviceInfo.instance_, app->window);
    deviceInfo.physicalDevice_ = getPhysicalDevice(deviceInfo.instance_, deviceInfo.surface_);
    deviceInfo.queueFamilyIndex_ = getQueueFamilyIndex(deviceInfo.physicalDevice_);
    deviceInfo.device_ = getDevice(deviceInfo.physicalDevice_, deviceInfo.queueFamilyIndex_);
    deviceInfo.queue_ = getQueue(deviceInfo.device_, deviceInfo.queueFamilyIndex_);

    // 创建交换链
    getSwapChain(deviceInfo.surface_, deviceInfo.physicalDevice_, deviceInfo.queueFamilyIndex_, deviceInfo.device_, &swapchainInfo);

    // 创建render pass
    renderInfo.renderPass_ = getRenderPass(deviceInfo.device_, swapchainInfo.displayFormat_);

    // 依次创建Image、imageView、FrameBuffer
    getFrameBuffers(deviceInfo.device_, renderInfo.renderPass_, &swapchainInfo);

    // 创建指令池
    renderInfo.cmdPool_ = getCommandPool(deviceInfo.device_, deviceInfo.queueFamilyIndex_);

    // 创建指令缓冲（为帧缓冲中的每一帧）
    getCommandBuffers(deviceInfo.device_, swapchainInfo.swapchainLength_, renderInfo.cmdPool_, &renderInfo);

    // 创建同步原语
    getImageAvailableSemaphore(deviceInfo.device_, &renderInfo);
    getRenderFinishedFence(deviceInfo.device_, &renderInfo);

    // 创建管线缓存
    // renderInfo.pipelineCache_ = getPipelineCache(deviceInfo.device_);


// ============================ 以下为2d引擎资源管理 ============================

    // 初始化2D引擎绘制接口类
    // Uploads may run while the collector is recording the main command buffer.
    uploadPool = getCommandPool(deviceInfo.device_, deviceInfo.queueFamilyIndex_);
    Engine2D::init(app, &deviceInfo, &swapchainInfo, &renderInfo, uploadPool);


// ============================ 以下为渲染线程管理 ==============================
    renderWorkerPool.init();
    renderWorkerPool.start();

// ============================ 以下为所需绘制内容 ==============================
    TreeParser treeParser;
    int32_t width, height;
    currentScene = scenes[chosen.load()];
    const bool hybrid = chooseHybrid.load();
    strategy = hybrid ? "Hybrid" : "AABB";
    renderWorkerPool.setHybrid(hybrid);
    if (generation || finished) std::abort(); // Never combine distinct surfaces in one run.
    samples.reserve(8192);
    std::srand(340);
    rootNode = chosen.load() >= 4 ? validationTree(currentScene) : treeParser.parse(app, std::string("RSTree/") + currentScene + ".txt", width, height, &animationsList);
//    rootNode = testRenderTree();
//    LOGI("%s", rootNode->dumpTree().c_str());

    deviceInfo.initialized_ = true;

    // Let the emulator schedule all threads without device-specific pinning.
    __android_log_print(ANDROID_LOG_INFO, "SPARS_P6",
        R"({"event":"start","scene":"%s","strategy":"%s","workers":%d,"window":%d,"warmup":5,"measure":20,"margin":2,"seed":340,"width":%u,"height":%u})",
        currentScene, strategy, RENDER_THREAD_COUNT, MAX_COLLECT_REORDER,
        swapchainInfo.displaySize_.width, swapchainInfo.displaySize_.height);

    return true;
}

// IsVulkanReady():
//    native app poll to see if we are ready to draw...
bool IsVulkanReady() {
    return deviceInfo.initialized_;
}

void DeleteVulkan() {
    renderWorkerPool.join();

    vkDestroySemaphore(deviceInfo.device_, renderInfo.imageAvailableSemaphore_, nullptr);
    vkDestroyFence(deviceInfo.device_, renderInfo.renderFinishedFence_, nullptr);

    vkFreeCommandBuffers(deviceInfo.device_, renderInfo.cmdPool_, renderInfo.cmdBuffer_.size(),
                         renderInfo.cmdBuffer_.data());
    renderInfo.cmdBuffer_.clear();

    vkDestroyCommandPool(deviceInfo.device_, renderInfo.cmdPool_, nullptr);
    vkDestroyRenderPass(deviceInfo.device_, renderInfo.renderPass_, nullptr);
    DeleteSwapChain(deviceInfo.device_, &swapchainInfo);

    Engine2D::del(); // 删除Engine2D维护的BufferManager和PipelineManager和ImageManager

    vkDestroyCommandPool(deviceInfo.device_, uploadPool, nullptr);
    vkDestroyDevice(deviceInfo.device_, nullptr);
    vkDestroyInstance(deviceInfo.instance_, nullptr);

    deviceInfo.initialized_ = false;
}

// Draw one frame
bool VulkanDrawFrame(android_app *app) {
    if (finished) return true;
    ++generation;

    ATrace_beginSection("MyVulkanDrawFrame");

    // 获取图片index
    uint32_t nextIndex;
    // Get the framebuffer index we should draw in
    CALL_VK(vkAcquireNextImageKHR(deviceInfo.device_, swapchainInfo.swapchain_,
                                  UINT64_MAX, renderInfo.imageAvailableSemaphore_, VK_NULL_HANDLE,
                                  &nextIndex));
    CALL_VK(vkResetFences(deviceInfo.device_, 1, &renderInfo.renderFinishedFence_));

    ATrace_beginSection("EndToEndDuration");
    const Ns beginNs = clockNs();
    // Fixed trees and seed as in Phase 5. No wall-clock animation.
    // 生成DrawTaskContainer数据结构
    ATrace_beginSection("generateDrawTask");
    DrawTaskList drawTaskList;
    drawTaskList.generateFromRenderTree(rootNode);
    for (unsigned i=0; i<drawTaskList.getTaskNum(); ++i)
        drawTaskList.getDrawTask(i)->generation = generation;
    ATrace_endSection();

    // 填写绘制命令
    // 首先，重置该帧在上次轮转时使用的资源
    CALL_VK(vkResetCommandBuffer(renderInfo.cmdBuffer_[nextIndex], 0));
    Engine2D::resetFrame(nextIndex);

    // 渲染（生成VkCommandBuffer）
    renderWorkerPool.renderAll(deviceInfo, swapchainInfo, renderInfo, nextIndex, &drawTaskList);

    // 提交指令
    VkPipelineStageFlags waitStageMask =
            VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT;
    VkSubmitInfo submit_info = {.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO,
            .pNext = nullptr,
            .waitSemaphoreCount = 1,
            .pWaitSemaphores = &renderInfo.imageAvailableSemaphore_,
            .pWaitDstStageMask = &waitStageMask,
            .commandBufferCount = 1,
            .pCommandBuffers = &renderInfo.cmdBuffer_[nextIndex],
            .signalSemaphoreCount = 0,
            .pSignalSemaphores = nullptr};
    CALL_VK(vkQueueSubmit(deviceInfo.queue_, 1, &submit_info, renderInfo.renderFinishedFence_));
    const Ns endNs = clockNs();
    ATrace_endSection();

    // Wait timeout set to 1 second
    CALL_VK(vkWaitForFences(deviceInfo.device_, 1, &renderInfo.renderFinishedFence_, VK_TRUE, 1000000000));


    // 递交显示
    ATrace_beginSection("SendPresent");
    VkResult result;
    VkPresentInfoKHR presentInfo{
            .sType = VK_STRUCTURE_TYPE_PRESENT_INFO_KHR,
            .pNext = nullptr,
            .waitSemaphoreCount = 0,
            .pWaitSemaphores = nullptr,
            .swapchainCount = 1,
            .pSwapchains = &swapchainInfo.swapchain_,
            .pImageIndices = &nextIndex,
            .pResults = &result,
    };
    const VkResult present = vkQueuePresentKHR(deviceInfo.queue_, &presentInfo);
    ATrace_endSection();

    ATrace_endSection();
    const auto &q = renderWorkerPool.stats();
    if (!firstStart) {
        firstStart = beginNs;
        taskCount = drawTaskList.getTaskNum();
    }
    if (present != VK_SUCCESS || result != VK_SUCCESS || !q.complete() ||
        !taskCount || drawTaskList.getTaskNum() != taskCount || endNs <= beginNs) {
        __android_log_print(ANDROID_LOG_ERROR,"SPARS_P6","bad frame %u",generation);
        std::abort();
    }
    if (beginNs-firstStart < 5*SECOND) {
        ++warm;
    } else {
        if (!measureStart) measureStart = beginNs;
        if (beginNs-measureStart < 20*SECOND)
            samples.push_back({beginNs-measureStart,endNs-beginNs,q.early,q.releasedEarly});
        const Ns elapsed = clockNs()-measureStart;
        if (elapsed >= 20*SECOND) exportSamples(elapsed);
    }
    return true;
}
