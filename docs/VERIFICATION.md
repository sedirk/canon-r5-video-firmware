# 实机验证与限制 · Verification

v1.0.0 支持初代 EOS R5 固件 2.2.1。以下区分机主观察、存储卡原片检查和电脑模拟。所有机身记录来自同一台机器，不能代表所有卡、电池或环境。

## 录制时的原厂显示

机主在 FHD 29.97p 普通录像中确认亮度直方图、RGB 直方图、电子水平仪和计时均正常。该次显示专测长 64.164 秒，共 1,923 帧。后续联合版本实录 58:59.169，共 106,069 帧，机主反馈录像显示和回放均正常。

这些测试早于发布构建。对照显示专测版，水平仪、模式判定和显示入口源码沿用原实现，录制状态观察处增加了对长录模块的通知。发布构建对原厂 INFO 选择、双轴订阅、刷新、禁用条件和退出恢复做了离线回放。未在最终镜像上重新量化所有显示组合，未测量画面刷新延迟。网页中的取景器是示意图。

## 录像与文件

| 模式 | 机身或文件结果 | 解释 |
| --- | --- | --- |
| 4K DCI 59.94p IPB 标准 | 1:00:00.063133，105,111,117,492 字节 | 同一发布镜像。机主确认自动停录和机内回放 |
| 8K DCI 29.97p IPB 标准 | 1:06:32.655333，235,240,286,112 字节 | 三轨索引和显示时间轴已核对，超过旧版的 29:59.164。未推断停录原因或两小时能力 |
| 8K DCI 29.97p 标准 RAW | 1:00:00.130，107,896 帧 | 早期版本。机主确认自动停录和机内回放。不能外推 RAW 轻 |
| FHD 59.94p | 51:48.138 | 早期 SD 版本。不是本版 CFexpress 的一小时验收 |

**4K DCI 验收细节。** 读取了文件内所有字节。检查 215,788 个 H.264 样本的 NAL 长度和图像切片、7,193 个同步帧及 230,174 个媒体块的索引范围。显示时间戳连续，时间码每帧递增。48 kHz 双声道音频共 172,803,030 对样本，音视频轨时长差约 8.33 微秒。用 FFprobe 在开头、跨 4 GiB、15 分钟、旧停录点附近、45 分钟及结尾共解码 2,368 帧，最后一帧可解码。没有逐帧解码全部图像，也没有把时间戳连续当成画面内容绝不重复的证明。

**模拟和实拍的差异。** 时间模型按 7,193 个完整组估算 215,790 帧。原片最后一组为 28 帧，合计相差两帧，文件仍达到一小时。4 MiB 是该文件实际对齐后的头部长度，8 MiB 是每个 MP4 工作区的预算。不能用文件中剩余填充字节推断当时的内存余量。

## 可以复核的材料

- [本次实录的匿名统计](evidence/recording.json)保留容器、时钟、抽检范围和观察结论。原片、设备信息和完整 ROM 摘要未公开。
- [时间与容量策略](evidence/targets.json)列出 17 个两小时和 8 个一小时目标。[C 测试](../tests/test_release_modes.c)对 23 档 MP4 与 2 档 RAW 分别检查时限和失效回退。
- [发布构建 299 项 ARM 回放](evidence/arm-checks.json)中的 hardware_tested 为 false，指该工具未操作机身。回放使用计算机提供的内存、时钟及接口返回值，不能证明传感器、介质和温度条件。
- 已用同一台相机的两份 2.2.1 存档生成相同镜像。2.2.0 对照与 .FIR 输入均被离线网页拒绝。未在另一台机身上复现。

## English summary

The histogram and level were observed during earlier Full HD 29.97p tests. The release still includes those paths, with an added recording-state notification. A separate 4K DCI 59.94p test used the exact v1 output. The owner confirmed automatic stop and in-camera playback. The entire file was read, all 215,788 AVC sample boundaries and 7,193 sync points were checked, and 2,368 frames were decoded across six windows including the end. Only the selected windows were pixel-decoded.

The 8K DCI MP4 take establishes 1:06:32.655. The one-hour RAW Standard result belongs to an earlier build. No two-hour on-camera acceptance, RAW Light endurance or 4K overlay result is claimed. The [desktop log](evidence/arm-checks.json) describes the emulator run only. No private footage or camera ROM is included.
