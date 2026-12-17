//
// Created by richardwu on 10/31/24.
//

#ifndef PRF_DRAWTASK_H
#define PRF_DRAWTASK_H

#include <cstdint>
#include <cmath>
#include <string>
#include <vector>

#include "DrawResource.h"
#include "pipeline_helper.h"
#include "paint/Paint.h"
#include "rects/Rect.h"
#include "circles/Circle.h"
#include "image/Image.h"
#include "text/Text.h"
#include "rrects/RRect.h"
#include "../renderTree/DrawCmd.h"
#include "../renderTree/RenderNode.h"

#define BATCH_SUCCESSFUL 0
#define BATCH_FAIL_OVERLAP 1
#define BATCH_FAIL_NO_OVERLAP 2

class DrawCmd;
class RenderNode;
class DrawResource;

enum DrawTaskType : uint16_t
{
    RECTS_DRAWTASK,
    CIRCLES_DRAWTASK,
    IMAGE_DRAWTASK,
    TEXTS_DRAWTASK,
    RRECTS_DRAWTASK,
};

std::string getDrawTaskTypeString(DrawTaskType type);

/* 一个绘制任务需要的资源（输入）*/
class DrawTask {
private:
    uint32_t taskId_; // TODO: 当前收集者按照taskId_的顺序线性收集
public:
    uint32_t generation = 0;
    DrawTask(uint32_t taskId, Rect &boundingBox);
    uint32_t getTaskId();
    std::string getTypeName();

    /* 不同种类的DrawTask需要重写的函数 */
    virtual DrawTaskType getType() = 0;
    virtual DrawResource draw() = 0;

    // 该任务的绘制范围，为了合批和乱序插入
    // Reuse the renderer's absolute geometry. Zero disables refinement, e.g. text.
    virtual size_t memberCount() const { return 0; }
    virtual Rect memberBounds(size_t) const { return boundingBox_; }
    Rect boundingBox_; // TODO: public for convenience

    /**
     * 合批一个DrawCmd，若不重写，默认不可以合批
     * @param drawCmd 要合批的指令
     * @param cmdBoundingBox 该指令的boundingBox
     * @return BATCH_SUCCESSFUL 或 BATCH_FAIL_OVERLAP 或 BATCH_FAIL_NO_OVERLAP
     */
    virtual uint32_t batchWith(DrawCmd *drawCmd, Rect &cmdBoundingBox, RenderNode *renderNode);
};

class RectsDrawTask : public DrawTask
{
private:
    std::vector<Rect> rects_;
    std::vector<Paint> paints_;
public:
    size_t memberCount() const override { return rects_.size(); }
    Rect memberBounds(size_t i) const override { return rects_[i]; }
    RectsDrawTask(uint32_t taskId, Rect &boundingBox, std::vector<Rect> &rects, std::vector<Paint> &paints);
    DrawTaskType getType() override;
    DrawResource draw() override;
    uint32_t batchWith(DrawCmd *drawCmd, Rect &cmdBoundingBox, RenderNode *renderNode) override;
    static void createGraphicsPipeline(android_app *androidAppCtx, VkDevice device, VkExtent2D extent2D,
                                VkRenderPass renderPass, VulkanPipelineInfo *pipelineInfo);
};

class CirclesDrawTask : public DrawTask
{
private:
    std::vector<Circle> circles_;
    std::vector<Paint> paints_;
public:
    size_t memberCount() const override { return circles_.size(); }
    Rect memberBounds(size_t i) const override {
        const auto &c = circles_[i];
        return Rect::MakeXYWH(c.x_-c.r_, c.y_-c.r_, 2*c.r_, 2*c.r_);
    }
    CirclesDrawTask(uint32_t taskId, Rect &boundingBox, std::vector<Circle> &circles, std::vector<Paint> &paints);
    DrawTaskType getType() override;
    DrawResource draw() override;
    uint32_t batchWith(DrawCmd *drawCmd, Rect &cmdBoundingBox, RenderNode *renderNode) override;
    static void createGraphicsPipeline(android_app *androidAppCtx, VkDevice device, VkExtent2D extent2D,
                                       VkRenderPass renderPass, VulkanPipelineInfo *pipelineInfo);
};

class ImageDrawTask : public DrawTask
{
private:
    Paint paint_;
public:
    Image image_; // TODO: for convenience
    // Single image: its task bounds already are its destination rectangle.
    size_t memberCount() const override { return 1; }
    ImageDrawTask(uint32_t taskId, Rect &boundingBox, Image &image, Paint &paint);
    DrawTaskType getType() override;
    DrawResource draw() override;
    // uint32_t batchWith(DrawCmd *drawCmd, Rect &cmdBoundingBox, RenderNode *renderNode) override; // 图片绘制无法合批
//    static void createGraphicsPipeline(android_app *androidAppCtx, VkDevice device, VkExtent2D extent2D,
//                                       VkRenderPass renderPass, VulkanPipelineInfo *pipelineInfo);
};

class TextsDrawTask : public DrawTask
{
private:
    std::vector<Text> texts_;
    std::vector<Paint> paints_;
public:
    TextsDrawTask(uint32_t taskId, Rect &boundingBox, std::vector<Text> &texts, std::vector<Paint> &paints);
    DrawTaskType getType() override;
    DrawResource draw() override;
    uint32_t batchWith(DrawCmd *drawCmd, Rect &cmdBoundingBox, RenderNode *renderNode) override;
//    static void createGraphicsPipeline(android_app *androidAppCtx, VkDevice device, VkExtent2D extent2D,
//                                       VkRenderPass renderPass, VulkanPipelineInfo *pipelineInfo);
};

class RRectsDrawTask : public DrawTask
{
private:
    std::vector<RRect> rrects_;
    std::vector<Paint> paints_;
public:
    size_t memberCount() const override { return rrects_.size(); }
    Rect memberBounds(size_t i) const override {
        const auto &r = rrects_[i];
        if (!std::isfinite(r.r_) || r.r_ < 0) return Rect::MakeXYWH(0,0,0,0);
        return Rect::MakeXYWH(r.x_, r.y_, r.w_, r.h_);
    }
    RRectsDrawTask(uint32_t taskId, Rect &boundingBox, std::vector<RRect> &rrects, std::vector<Paint> &paints);
    DrawTaskType getType() override;
    DrawResource draw() override;
    uint32_t batchWith(DrawCmd *drawCmd, Rect &cmdBoundingBox, RenderNode *renderNode) override;
    static void createGraphicsPipeline(android_app *androidAppCtx, VkDevice device, VkExtent2D extent2D,
                                       VkRenderPass renderPass, VulkanPipelineInfo *pipelineInfo);
};

#endif //PRF_DRAWTASK_H
