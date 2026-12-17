# Phase 6 · 两种策略的成对计时

[完整补丁](timing.patch)相对于 [SPARS 上游固定版本](https://github.com/SJTU-IPADS/Spars-artifacts/tree/2127ad480d0466d1289c1386c6cf1eb761a85c37)，原许可见 [LICENSE](../upstream/LICENSE)。所有命令从项目根目录运行。

## 复算保存的设备记录

仅依赖 Python 3 标准库。选择新的输出目录。默认按全部 56 对验收。中途排查时可追加 `--partial`，只读已完整配对的记录。压缩包不附实测 APK。若本地没有包，程序核对 [verification.txt](verification.txt) 的 SHA-256、整轮目录摘要与每对完成标记。这只能确认采集记录中的摘要一致。提供 `--apk 文件路径` 时会直接计算该文件的摘要并核对。

```bash
python3 -B code/phase6/analyze.py management/phase6/raw --out recomputed6
python3 -B figure5.py recomputed6/pairs.csv recomputed6/figure5.svg
```

分析程序验证场景、策略、渲染尺寸、任务总数、预热与采样时长、时间戳单调性、原始日志块连续性、前台应用和配置。发现采样缺失时停止，不以异常值规则删减慢帧。

| 文件 | 口径 |
|---|---|
| frames.csv | 预热后的帧编号、相对于首个测量帧的起点、CPU 区间纳秒数、实际提前收集任务数，以及其中经二级解除而提前的任务数 |
| runs.csv | 独立进程的帧时间中位数、P95、帧数、预热和测量时长、操作次数。P95 在升序序列的零基索引 (n−1)×0.95 处线性插值 |
| pairs.csv | 相邻两次启动组成一对，AB 统一报告 AABB 减 Hybrid 的毫秒差及 AABB/Hybrid，用 order 区分执行先后。AA 按第一轮减第二轮 |
| scenes.csv | 每个场景分别对 6 个配对差值和比值取中位数。AA 另报两个绝对差的中位数与最大值。两轮 AA 仅用于描述波动 |

## 复建和新采集

解压后先按根目录说明执行 `bash code/prepare-upstream.sh`。工具要求见 [Phase 1](../phase1/README.md)。优化版使用 Gradle release、NDK Clang -O2、保留原有 Vulkan 断言，签名使用本地调试证书。构建机缺少 Android 测试运行库的离线缓存，因此脚本跳过 lintVitalRelease，编译后另做包、资源、ABI、着色器及签名校验。在本机缓存完备时可加 --offline。

```bash
bash code/phase6/build-timing.sh
# Set app to the path printed by the build script.
bash management/phase6/collect.sh "$app" new-timing-data all
python3 -B code/phase6/analyze.py new-timing-data --apk "$app" --out new-analysis
```

使用 WSL 的 ADB_EXE 或 adb.exe，目标为实验指定的 emulator-5580。all 先做每场景 2 对 AA，再做每场景 6 对 AB，顺序按场景和配对编号交错。可传 aa 或 ab 分段执行，ab 先检查 AA 是否完成。--limit 1 只执行下一个未完成的配对。每对开始前记录 Windows 处理器负载快照和 WSL 的负载均值，无法访问 Windows 计数器时记录 null，并记录宿主是否接入 AC 电源；宿主不在 AC 供电时脚本拒绝启动，避免掉电降频污染时序。独立启动后预热 5 秒，测量 20 秒。进程内使用单调时钟。测量首帧为预热开始至少 5 秒后的第一帧，纳入起点落在测量半开区间内的所有完整帧，最后一帧可能在边界之后结束。

**中断后使用同一 APK、同一模拟器配置、同一输出目录重复原命令。** 脚本复核完成标记和原始记录后跳过完整配对。未完成或失败的整对移入 attempts 归档，从该对第一轮重测。更换 APK 应使用空目录。遇到启动或图形故障应先核查失败证据。

## 范围和计时边界

保留 Phase 5 的固定种子 340、原始绘制树、三工人和三项窗口。公开布局为 desktop-X5、shopping-X5、desktop-XT 和 shopping-XT。三个几何布局 separate、overlap、hole 仅改变圆的位置。自然调度，无就绪握手、人工延迟、截图或逐次比较计时。SPARS_P6 在首帧前记录配置。计时在取得图像并重置栅栏后、进入原 EndToEndDuration 标记处开始，到 vkQueueSubmit 返回时停止。包含合批、绘制及并行收集、帧代号和身份检查，排除后面的 GPU 栅栏和呈现等待。记录的是主线程经历的该区间时长，不能等同于 CPU 占用量或实际显示帧率。

每帧共用的任务代号从原始绘制任务传到资源与录入处。重复、越界、旧帧、任务数改变或呈现失败使该轮无效。每帧时间和两个轻量计数暂存内存，测量结束后按最多 12 帧一批输出。更详细的冲突诊断使用 [Phase 3](../phase3/README.md) 和 [Phase 4](../phase4/README.md) 的独立运行。

## 初版崩溃及两策略共同修正

预检记录显示第一对的第二次启动在上传纹理时崩溃，堆栈经过模拟器 Vulkan 命令池跟踪与命令缓冲分配。上游图像、字形上传与主命令录入共用同一命令池，临界区只覆盖上传提交。v2 给图像和字形共用一个独立的上传池，在两类资源的布局转换和复制辅助函数中使用同一互斥锁，范围从临时命令缓冲分配到录入、提交、等待及释放。主提交发生在全部资源就绪并收集之后。该修改用于两种策略，未改变测量边界、场景、合批和队列决策。修正针对已发现的风险，无法从一次堆栈确定全部根因。预检记录已在本地归档，不参与汇总。
