# Hybrid 核心源码

这里列出的四个文件均为课程实验修改版。它们取自 [Wu 等人的 SPARS 工程](https://github.com/SJTU-IPADS/Spars-artifacts/tree/2127ad480d0466d1289c1386c6cf1eb761a85c37/Spars/prf/app/src/main/cpp)，沿用原始 [Apache License 2.0](../../upstream/LICENSE)。固定提交为 `2127ad480d0466d1289c1386c6cf1eb761a85c37`。

| 修改后的文件 | 课程实验的改动 |
|---|---|
| [DrawResourceCollectorQueue.cpp](utils/DrawResourceCollectorQueue.cpp) | 在原三项窗口的总框命中处调用 `canRelease`。若所有成员框均分离则继续检查剩余前驱。加入任务身份核查与实际提前收集计数。 |
| [DrawResourceCollectorQueue.h](utils/DrawResourceCollectorQueue.h) | 增加策略开关、二级检查接口和帧内状态。 |
| [DrawTask.h](engine2d/DrawTask.h) | 提供原有几何数据的只读成员边界和帧代号。文字等不确定边界回退到原有规则。 |
| [VulkanMain.cpp](VulkanMain.cpp) | 选择策略及场景，固定输入，设置独立上传命令池，测量从任务准备至 Vulkan 提交返回的 CPU 帧耗时。 |

这些文件按原工程的相对路径排列，方便在 GitHub 阅读。构建时使用[完整补丁](../timing.patch)，其中还包含 Java 启动参数、工作线程和上传同步等修改。不要再次向本目录应用补丁。

## 核对源码

在仓库根目录运行以下命令。第一条需要联网，若已准备上游仓库可跳过。第二条从固定 Git 提交读取四个原文件，在临时目录中应用相应补丁，再与这里的版本逐字节比较。

```bash
bash code/prepare-upstream.sh
python3 -B code/phase6/check_snapshot.py
```

[构建、采集与分析步骤](../README.md)
