# RustDesk Android 柜机竖屏版

本分支以 RustDesk **1.5.3**（`95cca3f661f635b3cc85c04935fe8d96d8f432ef`）的源码快照为基线。上游旧历史曾有已删除的签名文件，所以本分支从内容相同的干净快照另起历史，不改 Fork 的 `master`。

## 修改与源码（AGPL-3.0）

保留上游版权、许可证和通知（见 [LICENCE](LICENCE)）。本定制版继续按上游 AGPL-3.0 提供。2026-12-02 整理发布分支，修改包括：

- `MainService.kt` 和 `CaptureGeometry.kt`：识别物理采集与系统逻辑方向，修正厂商竖屏采集；普通屏幕沿用原行为。
- `RgbaFrameTransformer.kt`：复用缓冲区，移除行尾填充并旋转画面。
- `InputService.kt`：对齐单击、长按和拖动坐标，滚轮行为不变。
- Android 构建脚本及 JUnit 测试：对 1.5.3 官方 armv7 APK 验哈希，复用其中未修改的 Flutter 资源、Dart AOT、Flutter 引擎和 Rust 库。只重编 Android 层及其插件，不编译 Dart 或 Rust。产物中复用文件逐个与官方包验哈希。

发布 APK 时请一并指向对应标签的完整源码、此构建脚本和上游 1.5.3 的源码与依赖；不要把只含二进制的下载地址当成源码地址。签名私钥不属于公开源码，不随制品分发。

## GitHub Actions

- 工作流：**Build Cabinet Android APK**。手动构建传 `version=1.5.3-cabinet.1`、`version_code=7101`。GitHub 要求默认分支也有工作流文件，网页才提供 **Run workflow**；如果默认 `master` 不动且尚无该文件，先用下面的标签方式。启用手动入口后选 `cabinet-1.5.3` 运行。
- 标签例子：`git tag cabinet-1.5.3-cabinet.1`，再 `git push origin refs/tags/cabinet-1.5.3-cabinet.1`。默认 versionCode 为 `7100 + N`；也可显式使用 `cabinet-1.5.3-cabinet.1-7101`。升级时递增 versionCode；给需要发布的提交打标签。
- 首次在 Fork 里使用 Actions，先在 **Actions** 页确认启用工作流。每次产出 APK 和 `SHA256SUMS.txt`。标签触发还会创建 Release。没有配齐签名时输出未签名 APK，标签 Release 标为预发布，不可装机。配齐但签名/指纹不对会失败，不会发布。

在仓库 **Settings → Secrets and variables → Actions → New repository secret** 添加：

| Secret | 内容 |
| --- | --- |
| `CABINET_KEYSTORE_BASE64` | 正式 PKCS#12 签名文件的整文件 Base64 |
| `CABINET_KEYSTORE_PASSWORD` | 签名库口令 |
| `CABINET_KEY_ALIAS` | 正式签名的别名 |
| `CABINET_KEY_PASSWORD` | 该别名的密钥口令 |

签名只在单测通过后的独立步骤执行，不把私钥传给 Gradle，不上传签名文件。`apksigner` 核验正式证书与柜屏守护要求的 SHA-256 一致。

## 本地构建（Windows / Linux）

准备 Python 3.10+、JDK 17、Flutter 3.24.5、Android `platforms;android-36` 和 `build-tools;36.0.0`。SDK 可通过 `ANDROID_HOME` / `ANDROID_SDK_ROOT` 指定（Windows 也会查 Android Studio 的默认位置）。第三方 Android 插件还会用到 API 31、32、33、34 和 Build Tools 35.0.0；缺少时可先用 `sdkmanager` 安装，云端会自动补齐。Flutter 可通过 `FLUTTER_ROOT`、PATH 或 `--flutter-sdk` 指定，不用修改工程路径。

```text
python cabinet/build_android.py all --version 1.5.3-cabinet.1 --version-code 7101
```

可用 `--official-apk` 指定已下载的官方包，仍会校验摘要。默认自动下载。和 CI 一样，没设置签名环境变量就是未签名包；如需本地正式签名，在当前进程环境中安全注入上面四项，不使用命令行明文或仓库里的配置文件。产物在 `cabinet/out/`。
