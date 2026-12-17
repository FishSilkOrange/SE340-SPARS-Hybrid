# SPARS 自主实验：合批后的绘制依赖能否进一步解除？

**直接查看代码**　[Hybrid 核心 C++ 实现](code/phase6/src/utils/DrawResourceCollectorQueue.cpp) · [核心源码目录](code/phase6/src/) · [完整改动补丁](code/phase6/timing.patch) · [性能分析脚本](code/phase6/analyze.py)

从 [第 87 行的总框检查](code/phase6/src/utils/DrawResourceCollectorQueue.cpp#L87) 进入 [第 156 行的 `canRelease`](code/phase6/src/utils/DrawResourceCollectorQueue.cpp#L156)，可以看到一次冲突如何被复核，以及解除后为什么仍要检查其他前驱。[源码说明](code/phase6/src/README.md)给出了四个修改文件的来源和逐字节核对方法。

本项目是操作系统课程的**独立自主实验**，基于 Yuanpei Wu 等人在 OSDI 2025 发表的 [OS Rendering Service Made Parallel with Out-of-Order Execution and In-Order Commit](https://www.usenix.org/conference/osdi25/presentation/wu-yuanpei) 和作者的 [SPARS 开源工程](https://github.com/SJTU-IPADS/Spars-artifacts)。上游固定在 [2127ad480d0466d1289c1386c6cf1eb761a85c37](https://github.com/SJTU-IPADS/Spars-artifacts/tree/2127ad480d0466d1289c1386c6cf1eb761a85c37)，原工程采用 [Apache License 2.0](code/upstream/LICENSE)。

上游的 **AABB** 策略以整个绘制任务的包围盒判断重叠。两个相距较远的图元合批后，总框也会覆盖中间的空白。这里独立实现的 **Hybrid** 策略在总框相交时复查批内成员。只有边界可靠、预留 2 像素余量后所有成员框仍分离，才解除这条依赖，并继续检查其他前驱。下列数据来自本项目的模拟器实验，不能直接推断真实折叠屏手机的帧率或功耗。

**主要结果**　在受控空白场景中，Hybrid 改变了绘制命令的录入顺序。39 对全屏截图逐像素一致。自然调度下，七个场景的 CPU 帧耗时变化方向不一致，未观察到超出重复基线波动的稳定收益。

## 选择复现方式

### 1. 离线核验已有数据

Windows 用户可直接解压附带的 ZIP，或用 `git -c core.autocrlf=false clone` 克隆仓库，避免换行符转换导致校验失败。在 Linux 或 WSL 中使用 Python 3.11，从项目根目录运行。第一条命令只需 Python 标准库，第二条还需在 PATH 中提供 FFmpeg。两条命令均不联网，也不需要模拟器。

```bash
python3 -B verify.py
python3 -B verify.py --full
```

两种模式均检查 SHA-256 清单，从 112 次启动的 128,475 个有效测量帧复算计时表，并用 56 组配对数据重绘[图 5](figure5.svg)。完整模式另复算诊断表和 39 对截图，输出与随附结果逐字节核对。程序在临时目录中计算，不覆盖原始证据。

### 2. 在 Android 模拟器上重新采集

1. 在 Windows 准备 [Pixel 9 Pro Fold 模拟器](management/phase1/README.md)，使用 API 35、Google APIs x86_64 镜像、4 个虚拟 CPU、4 GB 内存及宿主 Vulkan。启动名为 `SE340_Pixel_9_Pro_Fold_35` 的专用 AVD，端口 5580，展开内屏至 2076 × 2152。计时期间接通交流电源。
2. 在 WSL2 配好 [Android 编译环境](code/phase1/README.md)、Git、Python 和 FFmpeg。确保可调用 `powershell.exe`、`wslpath` 和 `adb.exe`，或设置 `ADB_EXE` 指向 Windows 的 adb.exe。首次准备上游源码及编译依赖需要网络。仓库不含 APK、签名密钥、SDK 或构建缓存。
3. 在干净的项目根目录执行下列准备命令，再按需选择正确性验证、性能计时或两者。每阶段独立应用补丁。新采集使用独立目录，请保留已有记录。

```bash
bash code/prepare-upstream.sh
mkdir -p .local
work=$(mktemp -d .local/run.XXXXXX)
echo "$work"
```

**正确性验证**　同一 APK 选择原序参考 Serial、AABB 或 Hybrid。在 9 个受控场景和 4 个公开布局上各采集两次 Serial、一次 AABB、一次 Hybrid。仅受控场景第 6 帧指定后继首先就绪。见[验证方法](code/phase5/README.md)。

```bash
bash code/phase5/build-validation.sh | tee "$work/build5.log"
app5=$(sed -n 's/^APK: //p' "$work/build5.log" | tail -1)
for group in Serial1 Serial2 AABB Hybrid; do
  mode="${group%[12]}"
  STRATEGY="$mode" bash management/phase5/collect.sh "$app5" "$work/raw5/$group" || break
done
python3 -B code/phase5/validate.py "$work/raw5" --apk "$app5" --out "$work/validated"
```

**性能计时**　优化构建保留 4 个公开布局和 3 个受控几何布局，全部采用自然调度。每次启动预热 5 秒、采样 20 秒。每个场景先做 2 对 AABB 重复运行，再做 6 对 AABB 与 Hybrid 比较，两种执行顺序各半。中断后使用同一个 APK 和原输出目录重跑采集命令，按完整配对续采。见[计时方法](code/phase6/README.md)。

```bash
bash code/phase6/build-timing.sh | tee "$work/build6.log"
app6=$(sed -n 's/^APK: //p' "$work/build6.log" | tail -1)
bash management/phase6/collect.sh "$app6" "$work/raw6" all
python3 -B code/phase6/analyze.py "$work/raw6" --apk "$app6" --out "$work/parsed"
python3 -B figure5.py "$work/parsed/pairs.csv" "$work/figure5.svg"
```

## 代码与结果入口

| 问题 | 实现 | 随附证据 |
|---|---|---|
| 原队列遇到了哪些可解除的冲突？ | [旁路观测补丁](code/phase3/observer.patch) | [六轮诊断](management/phase3/parsed/runs.csv) |
| 实际是否越过尚未收集的前驱？ | [双策略队列](code/phase4/hybrid.patch) | [八轮运行](management/phase4/parsed/runs.csv) |
| 顺序变化后图像是否一致？ | [正确性验证](code/phase5/validation.patch) | [录入顺序](management/phase5/validated/submissions.csv)、[依赖判定](management/phase5/validated/decisions.csv)、[像素差异](management/phase5/validated/pixels.csv) |
| 是否缩短了 CPU 帧耗时？ | [计时补丁](code/phase6/timing.patch)、[统计脚本](code/phase6/analyze.py) | [逐轮记录](management/phase6/parsed/runs.csv)、[配对差值](management/phase6/parsed/pairs.csv)、[场景汇总](management/phase6/parsed/scenes.csv) |

在补丁中搜索 `canRelease` 可定位二级检查。数据中的 `hole` 对应报告的 Gap。图 5 取同对运行的 CPU 帧耗时中位数之差（AABB 减 Hybrid），正值表示 Hybrid 较快。A/A 的绝对差用于描述基线波动。重新采集时任务就绪顺序和实测时间会随负载变化。
