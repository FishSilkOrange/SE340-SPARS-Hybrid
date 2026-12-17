# Phase 5 · 固定帧正确性验证

以 [SPARS 固定提交](https://github.com/SJTU-IPADS/Spars-artifacts/tree/2127ad480d0466d1289c1386c6cf1eb761a85c37)为基准，沿用[原许可](../upstream/LICENSE)。[完整补丁](validation.patch)直接应用于上游，包含 Phase 4 的 AABB、Hybrid、三名工作线程、不绑核和三项窗口。新增 Serial 仅等待并收集合批后 ID 最小的未提交任务，工作线程仍并行绘制。计时实验不得复用这里的受控同步和逐任务记录。

## 构建和执行

所有命令均从项目根目录执行。压缩包不含工具链和 APK。若只需复核已有采集，直接运行最后一条 validate.py 命令并把输出改为新目录。新采集前将复建包复制至以下 app 指定的路径，使用新的 raw 与输出目录，避免覆盖已有证据。APK 的离线构建工具见 [Phase 1](../phase1/README.md)。复建脚本核对干净上游，在独立目录复制、应用补丁并编译、检查生成的新包。实测 APK 摘要与签名见 [verification.txt](verification.txt)。因调试签名和本地路径不同，复建包摘要可能改变。验证脚本检查采集的 APK 摘要，压缩包未附 APK 时，默认对照 verification.txt 中的 SHA-256 与每组 device.txt 中记录的包摘要，此流程只验证记录的一致性。复建时可传入 `--apk 路径` 选用实际生成的 APK。

```bash
(cd code/phase5 && sha256sum -c SHA256SUMS)
# Optional local cache. Otherwise configure the SDK, JDK and Gradle as in Phase 1.
if [[ -f .local/se340build/env ]]; then source .local/se340build/env; fi
bash code/phase5/build-validation.sh
```

[采集脚本](../../management/phase5/collect.sh)在 WSL 使用 ADB_EXE 或 adb.exe，核对实验 AVD 名称、API 35、展开状态及内屏显示 ID，按 PID 保留原始日志，检查 JSON、帧数和数据分块。每个场景单独启动，场景名和策略均通过白名单控制。安装后可用 REUSE_DIAGNOSTIC_APK=1 复用同一包，该选项要求设备上的包未更换。

```bash
app=code/phase5/spars-validation-v2-x86_64-debug.apk
raw=management/phase5/raw
STRATEGY=Serial bash management/phase5/collect.sh "$app" "$raw/Serial1"
export REUSE_DIAGNOSTIC_APK=1
STRATEGY=Serial bash management/phase5/collect.sh "$app" "$raw/Serial2"
STRATEGY=AABB bash management/phase5/collect.sh "$app" "$raw/AABB"
STRATEGY=Hybrid bash management/phase5/collect.sh "$app" "$raw/Hybrid"
python3 -B code/phase5/validate.py "$raw" --out management/phase5/validated
```

重试时在组目录参数后追加场景名，原场景记录会移动到 raw/attempts 对应组的带时间戳目录。只在有记录的技术故障时重试。validate.py 可用 `--groups Serial1 Serial2` 和 `--scenes hole multi` 做部分自检，必须以 Serial1 为首组，输出使用新目录。Python 3 和 ffmpeg 即可运行，无须 Pillow 或 NumPy。

## 固定帧和调度

- 固定种子 340，保持解析后的原始渲染树，不更新时钟动画。呈现六帧后等待 Vulkan 队列空闲，停止申请新画面并继续处理窗口事件。采集端收到 done 后再等待 1 秒，核对前台进程并抓取展开内屏。
- 每帧将代号写入原始 DrawTask，经工作线程复制到 DrawResource，生产和 vkCmdDrawIndexed 录入时分别核对。越界或帧号不符的生产记录触发失败并退出。六帧逐帧核对呈现状态、提交数、漏交、重复、越界和跨帧错误。第六帧额外保留任务及所有总框比较的序列。两处上游并发风险仍按 [Phase 4](../phase4/README.md) 记录，代号校验能检出旧资源，无法证明任意交错都安全。
- 仅第六帧的受控场景设置握手。前驱工作线程在绘制前等待。Serial 等后继发布就绪后解除等待。AABB 与 Hybrid 等收集线程观察到第一个就绪的后继并完成该次扫描后解除等待。最长等待 3 秒，超时打印 gate_timeout 后失败退出。多前驱场景的两个前驱可互换，但真实重叠前驱必须先于后继。四个公开布局不启动等待。
- 受控场景使用原 RenderNode、DrawCmd 和合批路径。两个 400×400 蓝色矩形的左上角为 (260,700)、(1300,700)，合批为任务 0。一般情形的后继为半径 150 的红色圆，顶部 y=750。不同图元避免合入同一任务。表中顺序以合批后 ID 表示，Serial 始终按 ID 递增。

| 场景 | 后继布局或条件 | AABB 和 Hybrid 的通过条件 |
|---|---|---|
| separate | 圆左上界 (830,1250) | 都提前，成员比较为零 |
| hole | 圆左边界 830 | AABB 阻塞，Hybrid 解除后提前 |
| overlap | 圆左边界 510 | 真实交叠，均保留原序 |
| multi | 中间增加覆盖圆的橙色圆角矩形，圆变为任务 2 | 两组都须先交 1 后交 2。Hybrid 首次扫描先解除 0→2，再保留 1→2 |
| contact、tiny | 圆左边界 660、661 | 与成员相切或仅隔 1 像素，Hybrid 单侧外扩 2 像素后仍阻塞 |
| margin2 | 圆左边界 662 | 外扩后相切，按原半开区间语义允许 Hybrid 提前 |
| alpha | 左边界 510 的半透明圆角矩形，透明通道为 128/255 | 保留原序，同时验证叠在蓝色及白色上的颜色。原矩形和圆着色器会将透明通道固定为 1 |
| text | 文字 ABC，DroidSans.ttf | 文字框为近似值，保留依赖且不做成员比较 |
| desktop-X5、desktop-XT、shopping-X5、shopping-XT | 原版资源，自然调度 | 任务几何与 Serial1 相同，实际越序具备通过依据，像素一致 |

## 核验与导出

- runs.csv 记录每次启动的第六帧统计、实际录入顺序、完整 RGBA 摘要。frames.csv 含六帧计数。任务级统计沿用 [Phase 4 口径](../phase4/README.md)。submissions.csv 中 rank 是录入顺序，generation 是任务携带的代号，worker 是工作线程号。begin_ns、draw_end_ns、ready_ns、submit_ns 分别对应开始绘制、绘制函数返回、发布就绪前和命令录入后，均相对该帧队列重置结束的单调时钟原点，仅作顺序证据。
- decisions.csv 保留收集线程遇到的每次总框比较。before 和 after 为前驱及后继 ID，hit 表示总框命中，pending 表示前驱尚未收集，released 表示 Hybrid 解除该条依赖。hit=1 且 released=0 时该次尝试阻塞。tested_ns 是本次判断之后的时间。验证器从真实提交顺序重建所有越序，核对窗口、前驱集合、判定结果及计数。受控用例的几何和首轮握手还须满足上表。
- pixels.csv 以 Serial1 为共同参考，对每个场景分别比较 Serial2、AABB、Hybrid，共 39 对。ffmpeg 逐图解码为 RGBA8，无缩放、裁切、配准或容差。全屏 2076×2152，任一通道不同计为一个错误像素，必须为零。另按 SurfaceView 屏幕坐标与系统可见矩形的交集列出应用可见区域的差异。受控前景及蓝色背景位置另查预期颜色，半透明理论混色允许量化带来的单通道 1 级舍入误差，整图比较仍要求精确一致。
- diff 目录保存每对的二值 PNG，黑色表示相同，白色表示差异。sensitivity.csv 另测 Serial1 的 tiny 与 margin2，圆横移 1 像素。要求同一比较器在可见区检测到非零差异且区外一致，不纳入 39 对。validation.json 保留检查范围、记录数和失败原因，出现任何异常返回非零。
