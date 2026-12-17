# Phase 4 · 在 SPARS 收集队列内切换 AABB 和 Hybrid

[上游代码](https://github.com/SJTU-IPADS/Spars-artifacts/tree/2127ad480d0466d1289c1386c6cf1eb761a85c37)及[许可](../upstream/LICENSE)未改动。[补丁](hybrid.patch)以固定提交为起点，包含 Phase 3 的白名单场景、三个工作线程和取消 CPU 绑定，无须叠加旧补丁。APK 为 x86_64 debug，保留原始 1.6 缩放、合批逻辑、工作分派、队首优先、三项窗口和前驱顺序。策略在每次创建场景时确定，整轮固定。默认 AABB，传入 `--es strategy Hybrid` 才启用二级检查。

## 实际决策

1. 原程序遇到第一个就绪任务时，已逐一存入所有更早的窗口内任务框，含已收集者。按同一顺序恢复对应 ID，检查原始任务级 isOverlap。AABB 遇到命中就阻塞。Hybrid 仅在命中后读取成员。两组都不复制和维护额外的成员框数组。
2. Hybrid 直接使用合批完毕后的屏幕坐标。矩形复用原矩形，圆取圆心及半径对应的外接框，圆角矩形取外接矩形，单图片复用原目标框。三个合批几何数组在 Engine2D 绘制接口中改用常量引用，工作线程与收集线程均只读。绘制任务列表一直存活到呈现后。文字、未知类型、无成员、无效矩形、成员超出总框等情形保留依赖。两端均为单成员也保留依赖。
3. 前驱成员框四边各外扩两像素，与后继各成员框逐对比较，第一处重叠即阻塞。原 isOverlap 允许边缘相切。全分离时仅解除这一条依赖，继续检查后续所有前驱，即便其已处于 COLLECTED。任一依赖仍成立则保持原等待规则。有效边界和余量仍待像素验证。

## 构建与测试

根目录运行，工具环境见 [Phase 1](../phase1/README.md)。构建脚本复制干净源码到新的本地目录并应用补丁，输出新 APK 路径。调试密钥、构建目录等可影响复建摘要。

```bash
(cd code/phase4 && sha256sum -c SHA256SUMS)
# Optional local cache. Otherwise configure the SDK, JDK and Gradle as in Phase 1.
if [[ -f .local/se340build/env ]]; then source .local/se340build/env; fi
bash code/phase4/build-hybrid.sh
python3 -B code/phase4/check_hybrid.py
```

[APK 静态校验](verification.txt)包括签名、包、资源和 JNI 入口。Linux 自检从补丁取真实收集队列和原始 Rect，用简化任务、资源及日志替身指定到达次序。两种策略各检查总框分离、空白放行、间隔略低于两像素、文字、另一前驱阻塞、已收集前驱、真实重叠、单成员、无效值、缺失成员、成员超出总框、两条均可解除的依赖。额外注入重复、缺失和非法 ID 验证计数。自检覆盖队列控制及计数，真实合批、渲染与像素需在 Android 另测。

## 诊断采集

[采集脚本](../../management/phase4/collect.sh)面向指定展开状态的模拟器，从 WSL 使用 ADB_EXE 或 adb.exe。每次策略和场景组合启动新进程。允许 desktop、shopping、services 三类各 X5 和 XT 两种布局，缺省或未知场景回落至 services-X5。以下命令要求输出目录尚未使用。

```bash
apk=code/phase4/spars-hybrid-x86_64-debug.apk
STRATEGY=AABB bash management/phase4/collect.sh "$apk" management/phase4/smoke/AABB
STRATEGY=Hybrid bash management/phase4/collect.sh "$apk" management/phase4/smoke/Hybrid
python3 code/phase4/parse.py management/phase4/smoke/*/*/diagnostics.log --out management/phase4/parsed
```

标签 SPARS_P4。每次完整运行包含 start、预热五帧后连续 6 至 65 帧记录及 done。解析器按父目录核对策略和场景，拒绝缺帧、错误配置、呈现非零状态或任务提交异常。成功后 frames.csv 保存逐帧值，runs.csv 按独立轮次累加，max_product 取最大值，字段后缀 _frames 表示出现相关事件的帧数。

| 字段 | 定义 |
|---|---|
| tasks, submitted, missing, duplicates, invalid | 任务总数及 vkCmdDrawIndexed 录入后按资源任务 ID 记录的提交数、缺失数、重复数、越界数。producer ID 越界会先写 invalid_producer 再中止，原始日志须保留。 |
| present | vkQueuePresentKHR 返回值，成功为 0。 |
| checks, hits, eligible, releases | 总框检查、总框命中、可二级复核、实际解除依赖的次数，重试重复计入。 |
| member_checks, max_product | 实际成员框对比较次数及可复核任务对最大成员数乘积。 |
| conflicts, pending, released, pending_released | 每帧按前驱与后继 ID 去重的冲突对、其中前驱至少一次未收集的对、解除对、解除时至少一次前驱未收集的对。 |
| early, released_early, pending_released_early | 提前收集的任务数，其中同一次成功扫描曾解除至少一条依赖的任务数，再限定至少一条解除时前驱未收集的任务数。此前失败扫描的解除不计入这两列。 |

未收集不等于渲染未完成。两策略遇到的比较可因调度和首次阻塞位置不同而改变。解除数不保证提前提交，提前提交也不能单独说明耗时改善。此 APK 保留逐帧观测，仅用于功能冒烟。

## 并发审查范围

新增策略只在渲染线程读取预先生成的几何。诊断计数只由收集及命令录入的同一线程写入，前驱状态通过原子读取。上游仍存在两处静态风险。工作线程可能在公布 RENDERED 后、计数递增前被抢占。若此时帧已收完，下一帧重置与迟到的递增可能交错。任务池 reset 也在重新填充前重置读取位置，而快速取任务路径不持有相同锁。此次保留两策略共有的原实现。冒烟成功只能说明已测轮次通过，无法排除所有调度下的竞态。
