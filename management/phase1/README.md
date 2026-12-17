# 第一阶段设备记录

在 Windows 上使用 Android SDK 模拟器 37.1.11，Pixel 9 Pro Fold 设备配置，Android 15 API 35 Google APIs x86_64 版本 9。系统镜像安装在既有 SDK 中，独立 AVD 数据保存在 D 盘 SE340/device 目录。AVD 管理工具报告镜像目录内没有可选 devices.xml，最终使用 SDK 自带的 pixel_9_pro_fold 配置，运行时已确认铰链、双屏、机型及展开尺寸。

- [主机启动与 Vulkan 记录](boot-summary.txt) 显示 WHPX 可用，图形后端为 gfxstream，host 模式使用 NVIDIA GeForce RTX 5060 Laptop GPU。日志中主机 1.4.357 与来宾上限 1.3.0 属不同层级。
- [运行参数](avd-runtime.txt) 与 [ADB 实测](adb.txt) 记录了 4 vCPU、4096 MiB、390 dpi、2076 × 2152、状态 2 OPENED。来宾 Vulkan feature 4206592 即 1.3.0。此信息仅确认能力声明。
- [指定内屏采集](display0.png) 与 [显示编号](display-ids.txt)。每次采集前确认展开状态和物理编号。重新创建虚拟设备后，物理编号可能变化。
- [工程与 APK 说明](../../code/phase1/README.md)。正式工程文件和设备证据分开保存。

## 在 Windows PowerShell 复用本次配置

以下命令按本机 SDK 位置编写。端口 5580 空闲时使用，若已启动请跳过启动命令。先核对名称再操作。无窗口模式仍可通过 ADB 截屏；演示时移除 -no-window 选项并另开非计时轮次。直接点击 Device Manager 启动时，内存和图形模式可能采用不同默认值。

```powershell
$sdk = Join-Path $env:USERPROFILE 'Android\Sdk'
$adb = Join-Path $sdk 'platform-tools\adb.exe'
$name = 'SE340_Pixel_9_Pro_Fold_35'
Start-Process -FilePath "$sdk\emulator\emulator.exe" -ArgumentList @('-avd',$name,'-port','5580','-gpu','host','-memory','4096','-no-window','-no-audio','-no-snapshot')
& $adb -s emulator-5580 wait-for-device
& $adb -s emulator-5580 emu avd name
& $adb -s emulator-5580 shell getprop sys.boot_completed
& $adb -s emulator-5580 shell cmd device_state print-state
& $adb -s emulator-5580 shell wm size
& $adb -s emulator-5580 shell dumpsys SurfaceFlinger --display-id
```

等待 sys.boot_completed 为 1 后再执行应用测试。避免 Windows PowerShell 文本重定向损坏二进制截屏，可在设备临时目录输出指定屏幕的 PNG 后用 adb pull 取回。
