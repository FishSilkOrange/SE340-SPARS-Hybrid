# Phase 3 · SPARS 提交队列旁路诊断

上游为 [Spars-artifacts 固定提交](https://github.com/SJTU-IPADS/Spars-artifacts/tree/2127ad480d0466d1289c1386c6cf1eb761a85c37)，许可见 [LICENSE](../upstream/LICENSE)。[补丁](observer.patch)覆盖九个文件。独立副本使用三个工作线程，主渲染线程及工作线程均取消 CPU 绑定，保留原始场景资源、1.6 缩放、分派、合批、三项窗口、首次冲突停止和队首优先规则。APK 只按原始 AABB 决策。观测需要内存、计数及日志，可能影响完成次序，限于识别机会。

## 复建和检查

在项目根目录运行。构建依赖见 [Phase 1](../phase1/README.md)。脚本校验上游提交和干净状态，只修改新建的工作副本。其他环境可自行指定同版工具并省略离线选项。调试签名、构建目录等可使复建 APK 摘要不同。

```bash
(cd code/phase3 && sha256sum -c SHA256SUMS)
# Optional local cache. Otherwise configure the SDK, JDK and Gradle as in Phase 1.
if [[ -f .local/se340build/env ]]; then source .local/se340build/env; fi
bash code/phase3/build-observer.sh
python3 code/phase3/check_observer.py
```

[静态校验](verification.txt)包括包名、资源、SPIR-V、ABI、签名及 JNI 场景入口。最后一条命令单独在 Linux 临时目录用 g++ 和补丁中的收集队列及原版 Rect 做逻辑自检。测试用替身代替 Vulkan 资源与 Android 日志，指定输入顺序并等待阻塞分支，覆盖合批空白、余量回退、文字回退、还有前驱、前驱已收集，校验同帧重复命中去重及原始提交顺序。脚本不产生实验样本。

## Android 采集与导出

见[宿主端采集脚本](../../management/phase3/collect.sh)。安装构建脚本输出的 x86_64 debug APK。每次启动前停止上一进程，传入字符串 extra `scene`，其值仅允许 desktop-X5、desktop-XT、shopping-X5、shopping-XT、services-X5、services-XT。缺省或未知值回落至 services-X5，核对实际日志中的场景名。日志按进程过滤，保留原始文件。

```bash
adb shell am force-stop com.android.prf
adb shell am start -W -n com.android.prf/.MainActivity --es scene shopping-X5
adb logcat -d --pid="$(adb shell pidof com.android.prf | tr -d '\r\n')" -v raw -s SPARS_P3:I > diagnostics.log
python3 code/phase3/parse.py --scene shopping-X5 diagnostics.log --out parsed-single
python3 code/phase3/parse.py management/phase3/primary/*/diagnostics.log --out parsed-primary
```

等待第 65 帧输出 done 事件再导出。每个文件须有一条 start、连续 6 至 65 帧、单个 done，前 5 帧预热。解析器核对场景、配置、呈现返回码及计数约束。可用上级目录名标注预期场景或传入 --scene。指定新输出目录，全部通过后生成 frames.csv 和 runs.csv。run_id 按本次传入文件顺序编号。每轮独立汇总计数，max_batch 和 max_product 取峰值，candidate_frames 统计有候选的帧数。冲突对去重仅限同一帧。candidate_ratio 按 candidates 除以 conflicts 计算，按轮汇总时使用总和之比。pending_ratio 限定为有未收集前驱的相应子集，分母为零记 N/A。

## 口径

| 日志字段 | 含义 |
|---|---|
| frame, present | 场景初始化后第几次执行到呈现，及 vkQueuePresentKHR 返回值。成功为 0。 |
| tasks, batches, members, max_batch | 合批后的任务数、含多条命令的任务数、成员命令总数、单任务最大成员数。 |
| windows, visited, ready | 原队列进入扫描的次数、窗口实际访问过的非队首任务数、在扫描中就绪的非队首任务数。后两项按帧内 ID 去重。 |
| checks, pairs, hits, conflicts | 原始 AABB 比较次数、比较对数、首次冲突命中次数、冲突对数。每次扫描最多命中一次。对数按帧内前驱与后继 ID 去重。 |
| eligible, candidates | 可检查成员框的去重冲突对数，以及其中成员框全部分离的对数。 |
| member_checks, max_product | 对每个符合条件的冲突对只复核一次，记实际成员比较次数与最大成员数乘积 m×n，遇重叠即停止。 |
| early | 原规则实际提前收集的任务数，排除扫描间隙变就绪的队首任务。 |
| pending, pending_candidates | 每帧至少一次命中时前驱尚未 COLLECTED 的冲突对数和候选对数。已渲染也可能尚未收集。解析器以对应总数减去这两项得到仅在已收集时命中的 collected_only 及 collected_only_candidates。 |
| candidate_tasks, releasable, pending_releasable | 至少一次出现候选的后继任务数、至少一次所有前驱都通过旁路检查的后继任务数、后者中至少一次首个阻塞前驱尚未收集且通过全部复核的任务数。均在同帧内按后继 ID 去重。 |
| extra_checks, extra_members | 仅用于推断能否放行的额外总框及成员比较次数，独立于实际统计。 |
| ex_a, ex_b, ex_m, ex_n, ex_type_a, ex_type_b | 取一个候选对的前后任务 ID、成员数和类型。无候选时 ID 与类型均为 -1，数量为 0。类型 0 矩形、1 圆、2 图片、4 圆角矩形。 |

## 两项限制

1. 成员绝对框取自首次封装与成功合批的命令。仅检查至少一个任务含多个成员、两端均属于上表支持类型且成员矩形有限、宽高为正的冲突对。文字、未知类型及无效边界保留依赖。与静态筛查一致，将前驱每个成员框四边各外扩 2 像素后按原 isOverlap 比较，边缘相切视为分离。余量仍须像素验证。
2. 原队列把已收集的前驱框也放入比较列表，旁路原样保留。实际冲突仅统计每次扫描遇到的第一个。呈现后，若该对成员全分离，已比较的更早前驱都通过了原判定，仅需继续检查其后至后继之前的所有前驱，包括已收集者。该推断固定当时队列状态，不能预测改动后的调度、实际新增提前提交或加速。任务对与任务数不可直接相减。
