# v1.0.0 · 2026-12-13

**首个公开实验版，支持初代 Canon EOS R5 原厂固件 2.2.1。**

- 本版授权更新为 [GPL-3.0-or-later](LICENSE)。离线生成器、Windows 启动器、源码包和下载校验值已更新，生成的相机启动文件与更新前逐字节相同。
- 在支持的 FHD 普通 IPB 设置中，开录后保留已选择的原厂亮度或 RGB 直方图、双轴电子水平仪。早期联合版已通过 FHD 29.97p 实拍。
- 为 23 个 MP4 与 2 个 RAW 组合设置一小时或两小时单文件目标。4K DCI 59.94p IPB 标准原片 1:00:00.063，机主确认自动停止和机内回放。两小时目标尚未经实机验收。
- 将 SD 的历史回退参数和 CFexpress 的现行配置分开记录，增加缺失的 25 档策略测试。仅构建已验证的公开配置，拒绝不匹配的输入和输出。
- 提供双语离线生成器、可选 Windows 启动器、中文选档页、校验摘要与可复核的源代码。用户需自行准备主 ROM、机身 BootDisk 与 SD 启动卡。

**First public experimental release for the original EOS R5 running 2.2.1.**

- Updated v1.0.0 to [GPL-3.0-or-later](LICENSE). The HTML builder, Windows launcher, source archive and checksums were refreshed. The generated camera boot file remains byte-identical.
- Native luma/RGB histograms and dual-axis level during supported Full HD recording. Earlier on-camera tests confirmed the display behavior at 29.97p.
- The released image recorded a single 4K DCI 59.94p IPB Standard file lasting 1:00:00.063. Automatic stop and playback were confirmed. The 25 mode policies include two-hour deadlines tested only on the desktop.
- Separate CFexpress and legacy SD metadata, added policy regression tests, pinned source and output verification, an offline bilingual builder, an optional Windows launcher and a Chinese recording planner.

[中文说明](README.md) · [English guide](README_EN.md) · [Verification](docs/VERIFICATION.md)
