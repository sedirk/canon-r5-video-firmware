# Canon EOS R5 录像显示与单文件长录扩展

**简体中文** · [English](README_EN.md)

[![EOS R5](https://img.shields.io/badge/EOS_R5-2.2.1-24292f.svg)](https://asia.canon/en/support/0401103802)
[![Release](https://img.shields.io/badge/Release-v1.0.0-187755.svg)](https://github.com/sedirk/canon-r5-video-firmware/releases/tag/v1.0.0)
[![License](https://img.shields.io/badge/License-GPL--2.0--or--later-blue.svg)](LICENSE)

在初代 EOS R5 上，按下 REC 后仍能查看原厂亮度或 RGB 直方图和双轴电子水平仪。长录功能让支持的档位越过 29 分 59 秒，保留一个可在机内回放的文件。两个功能装在同一份 SD 卡启动文件里，适用档位不同。

**[下载 v1.0.0](https://github.com/sedirk/canon-r5-video-firmware/releases/tag/v1.0.0)** · [离线生成器 HTML](https://github.com/sedirk/canon-r5-video-firmware/releases/download/v1.0.0/Canon-R5-221-Video-Patcher.html) · [录制选档与容量计算](https://github.com/sedirk/canon-r5-video-firmware/releases/download/v1.0.0/r5-mode-guide.html) · [验收记录](docs/VERIFICATION.md)

> [!IMPORTANT]
> 仅适用于 **初代 EOS R5，原厂固件 2.2.1**。需本人机身的 64 MiB 主 ROM、已启用 BootDisk 的机身和已准备好的 SD 启动卡。官方 .FIR 升级包不能作为输入。R5 C、R5 Mark II 及其他固件均不支持。请先阅读[准备与回退](docs/GETTING_STARTED.md)。

## 1. 两项核心能力

| 拍摄问题 | v1 的处理 | 已有实机证据 |
| --- | --- | --- |
| 开录后直方图消失，难以继续判断曝光 | 在支持的 FHD 普通 IPB 档保留待机已选的原厂亮度或 RGB 直方图，沿用 INFO 显示选择 | FHD 29.97p 已确认两种图在 REC 中可用 |
| 开录后水平仪消失，移动机位难以找平 | 保留原厂电子水平仪的显示和双轴更新 | 与直方图共同实测，另有 58:59 的联合长录反馈 |
| 29:59 停录，长镜头被打断 | 调整录像时限、索引容量和机内回放检查，单次开录连续写入一个文件 | **4K DCI 59.94p 单文件 1:00:00.063**，自动停止，机内回放通过 |

**显示范围**　FHD 普通 IPB 标准，25、29.97、50、59.94p 有显示逻辑，实机验收集中在 29.97p。请在开录前用 INFO 调出所需信息。4K、8K、RAW 的显示不在本版承诺范围内。

**长录范围**　用 SD 启动，短片记录和回放选 ① CFexpress。按下表设置并满足[存储与音频条件](docs/GETTING_STARTED.md#recording)后，共 25 个候选组合。下表给出程序目标，供电、温度、写卡速度、容量或索引余量可能让录像提前结束。

| 画幅与编码 | 目标两小时 | 目标一小时 |
| --- | --- | --- |
| FHD、4K UHD，AVC | 23.98 / 25 / 29.97p | 50 / 59.94p |
| 4K DCI，AVC | 23.98 / 24 / 25 / 29.97p | 50 / 59.94p |
| 8K UHD，HEVC | 23.98 / 25 / 29.97p | — |
| 8K DCI，HEVC | 23.98 / 24 / 25 / 29.97p | — |
| 8K DCI，RAW 标准或 RAW 轻 | — | 29.97p |

MP4 使用 IPB 标准、8 位 SDR 和 48 kHz 双声道 LPCM。两小时目标已在电脑上验证时间逻辑，尚无两小时机身验收。未加入 4K60 超采样、8K60 或 Open Gate。

## 2. 实拍与验证

| 机身测试 | 单文件结果 | 核验范围 |
| --- | --- | --- |
| 4K DCI 59.94p IPB 标准 | 105.11 GB，215,788 帧 | 与 v1 相同的启动文件。全片通读，时间戳连续，六处解码，机主确认自动停止和回放 |
| 8K DCI 29.97p IPB 标准 | 1:06:32.655，119,660 帧 | 已超越旧版停点，未达到两小时测试终点 |
| 8K DCI 29.97p 标准 RAW | 1:00:00.130 | 早期版本自动停录并通过回放 |
| FHD 29.97p | 64.164 秒显示测试、58:59.169 联合长录 | 早期版本验证原厂显示，长录通过回放 |

[实录数据与测试边界](docs/VERIFICATION.md) · [299 项 ARM 检查](docs/evidence/arm-checks.json) · [25 档时限](docs/evidence/targets.json)

## 3. 本地生成，无需 Python

1. 从 [Releases](https://github.com/sedirk/canon-r5-video-firmware/releases/tag/v1.0.0) 下载 HTML，在 Chrome 或 Edge 中打开。Windows 也可以选用随附的启动器。两者使用同一个离线页面。
2. 选择本人机身导出的 67,108,864 字节主 ROM。输入只在浏览器本地处理。通过机型、版本、代码指纹和成品 SHA-256 校验后，手动保存 `AUTOEXEC.BIN`。
3. 在电脑备份原启动文件。仅在已准备的启动 SD 卡根目录放入生成文件。正常关机并等访问灯熄灭后装卡。用非重要素材短录、回看片尾，再安排长拍。
4. 停用时正常关机，等访问灯熄灭，取出启动卡换普通卡，或恢复原启动文件。机身已有的 BootDisk 设置会保留。

![离线工具与 FHD 录制显示示意](docs/images/offline.png)

> [!WARNING]
> 这是非官方实验性扩展。异常停机可能使整段单文件无法恢复。保留原厂温控和供电保护，重要拍摄请准备独立备份。仓库不分发佳能 ROM、官方升级包或生成后的启动文件。请勿把这些文件上传到 Issues。

## 4. 开发、复核与致谢

- [编译和离线测试](docs/BUILD.md) · [v1.0.0 发布说明](CHANGELOG.md) · [第三方来源](THIRD_PARTY_NOTICES.md)
- 构建基础来自 [r-mod](https://github.com/WhiteAvocad0/r-mod) 和 Magic Lantern 社区。长录研究参考了 [EOS R / R6 项目](https://github.com/simoneluconi/magiclantern-eosr)，项目组织参考 [Nikon Z Astro Firmware](https://github.com/sedirk/nikon-z-astro-firmware)。
- 本项目代码按 [GPL-2.0-or-later](LICENSE) 发布。Canon、EOS 及相关商标归各自权利人所有。本项目与佳能无隶属或背书关系。
