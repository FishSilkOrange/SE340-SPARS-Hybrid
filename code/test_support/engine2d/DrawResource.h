#pragma once
// Test double: a completion notification carries an ID, no Vulkan handles.
#include <atomic>
#include <cstdint>
struct DrawResource { uint32_t taskId_; };
