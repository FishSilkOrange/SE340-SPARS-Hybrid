# SPARS 官方项目的 x86_64 调试构建

本阶段仅验证上游源码与可安装包的结构、内容及签名。运行时 Vulkan、Spade2D、帧时间及图像正确性需另行验证。

## 来源与边界

- 上游为 [SJTU-IPADS/Spars-artifacts](https://github.com/SJTU-IPADS/Spars-artifacts/tree/2127ad480d0466d1289c1386c6cf1eb761a85c37)，对应 Wu 等的 OSDI 2025 论文。许可证保留在 `code/upstream/LICENSE`。
- `code/upstream` 是原始浅克隆。独立工作副本 `code/experiment/Spars` 来自原始 Spars 目录，复制时剔除 .idea、.cxx、.gradle、build 和 local.properties，避免旧构建缓存和绝对路径影响重建。校验结果见 sources.txt。
- 使用 WSL2 Linux x86_64 上的 JDK 17、Gradle 7.3.3、Android Gradle Plugin 4.2.2、Android SDK Platform 31、Build Tools 30.0.2、NDK 23.1.7779620 与 CMake 3.18.1。使用与 Wrapper 指定版本一致的已校验 Gradle 二进制分发包。构建工具与模拟器独立。运行目标为 API 35 的 x86_64 模拟器。
- 首次准备的 Build Tools 30.0.3 没有满足 AGP 默认要求，已从 Google 官方源按仓库索引核验并补充 30.0.2。AndroidX、GameActivity、Prefab 依赖由 Gradle 从原工程声明的仓库解析。

## 复核步骤

在项目根目录运行。首次构建需要网络及既有的 Android SDK 工具。配置 JAVA_HOME、ANDROID_HOME，并将 JDK 17 和 Gradle 7.3.3 的 bin 目录加入 PATH。首次解压后请先按根目录说明执行 `bash code/prepare-upstream.sh`。

```bash
git -C code/upstream rev-parse HEAD
git -C code/upstream fsck --full --no-dangling
python3 code/phase1/check_sources.py
bash code/phase1/build-stock.sh
```

依赖已缓存时可以用 `bash code/phase1/build-stock.sh --offline`。只检查刚构建的 APK 时运行 `python3 code/phase1/check_apk.py code/experiment/Spars/prf/app/build/outputs/apk/debug/app-debug.apk`。检查器需要干净的上游检出、Python 3、Git、SDK Build Tools 和 Linux 下的 NDK 23.1.7779620（用于 spirv-val）。构建脚本会核对输入文件，后续若修改了实验代码，请另行从 pinned revision 提取工作副本复核官方原版。不要覆盖实验修改。调试包签名使用本地调试证书，跨机器重建的哈希值可能不同。
