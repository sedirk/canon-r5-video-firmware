# 上机前准备与回退 · Setup and recovery

[中文主页](../README.md) · [English](#english)

## 先核对机身

- 只支持初代 EOS R5，机身菜单必须显示 2.2.1。请勿在 R5 C、R5 Mark II 或其他版本上使用。[佳能版本说明](https://asia.canon/en/support/0401103802)
- 准备本人机身导出的 64 MiB 主 ROM、已启用 BootDisk 的机身和一张已准备好的专用 SD 启动卡。主 ROM 通常名为 `gang1NN.bin`。大小正确只是第一步。附加映像、官网 .FIR 和设置备份都不能替代它。
- 若缺少这些前提，请先阅读 [r-mod 针对初代 2.2.1 的准备说明](https://github.com/WhiteAvocad0/r-mod/blob/623ddf2adfc260bb100470fb0a983bb2416e534a/docs/gui.md)。导出 ROM、启用持久化的 BootDisk 和准备启动卡是独立操作。请事先评估机身和卡的风险。本项目不会执行这三项操作，也不会替你升级机身。

## 生成与安装

1. 将重要素材另行备份。确认电池充足，备份原有的启动文件。不要在同一张卡上混用固件升级包、其他启动扩展或准备卡时的活动脚本。
2. 下载并保存 [HTML](https://github.com/sedirk/canon-r5-video-firmware/releases/download/v1.0.0/Canon-R5-221-Video-Patcher.html)，用本地 Chrome 或 Edge 打开。Windows 可改用同版未签名启动器，它把内嵌网页缓存到本机并调用默认浏览器。遇到系统阻止运行时可直接用 HTML，无需管理员权限。
3. 选择主 ROM。校验失败时停止，核对机型、版本和输入。程序仅在最终校验通过后开放下载。输出名应为 `AUTOEXEC.BIN`，大小为 48,576 字节。浏览器可能给重名下载添加序号，请核对实际文件名。
4. 在电脑核对 SHA-256 后，把该文件放入已准备的启动 SD 卡根目录。安全弹出卡。机身关机、访问灯熄灭后装卡。不要通过固件更新菜单加载此文件。

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\AUTOEXEC.BIN
```

预期输出为 `c75c7d6147a6e4f271bd5d4ac79811f47ef3ab0336e6bb09c878451313acfca6`。发布页 SHA256SUMS.txt 用于核对下载工具，和这个本地产物的摘要用途不同。

<a id="recording"></a>
## 第一次试拍

**显示测试**　用普通 FHD 29.97p IPB 标准，先在待机时用 INFO 显示所需的亮度或 RGB 直方图及水平仪。按 REC，缓慢改变曝光和机身倾角，观察直方图及双轴更新。手动停止、回放，再开录。若没有显示，请先核对待机 INFO 配置和拍摄模式。

**长录测试**　SD 用来启动。短片记录和回放都选 ① CFexpress，使用标准单卡记录。验证环境为 exFAT、512 KiB 分配单元。Windows 可用下面的只读命令查看实际盘符和分配单元字节数。请勿为测试直接格式化有素材的卡。

```powershell
Get-Volume | Select-Object DriveLetter, FileSystem, AllocationUnitSize, SizeRemaining
```

- MP4 选 IPB 标准、8 位 SDR、LPCM 48 kHz 16 位双声道。关闭音频压缩、Canon Log、HDR PQ、特殊高帧频、延时、双录和 RAW + MP4。先关闭 HQ 和裁切。
- RAW 只列出 8K DCI 29.97p 标准和轻量两档，单独记录。不同机型、存储布局和附加模式没有相同保证。
- 先完整拍摄和回放一段短片。准备好电源、散热和余量后再越过 29:59。4K DCI 59.94p 实拍一小时约 105 GB，建议按场景留出额外空间。启动时没有成功提示，剩余时间显示不能证明延时已生效。
- 不符合条件时可能沿用原厂时限或提前收尾。发现异常时停止测试，不要反复尝试重要素材。[佳能存储卡注意事项](https://cam.start.canon/zh/C003/manual/html/UG-01_Preparations_0040.html) · [选档页源码](r5-mode-guide.html)

## 停用和问题反馈

停止录像，正常关机，等卡访问灯熄灭。取出启动卡并换普通卡，或在电脑恢复原先备份的文件。这样可以停止加载本扩展，机身已有的 BootDisk 标志仍会保留。若无法正常启动，请停止试用并查阅设备与上游恢复说明。

反馈时请给出机型、版本、启动文件摘要、画幅、帧率、编码、存储设置、停点及是否可回放。不要上传 ROM、生成文件、卡镜像、含序列号的原始记录或私人视频。

<a id="english"></a>
## English

1. Verify **original EOS R5, Canon 2.2.1** in the camera menu. Supply the 67,108,864-byte main ROM from your own camera, usually named `gang1NN.bin`. You also need BootDisk enabled and a prepared boot SD card. Read the [pinned r-mod preparation guide](https://github.com/WhiteAvocad0/r-mod/blob/623ddf2adfc260bb100470fb0a983bb2416e534a/docs/gui.md) if unfamiliar with these separate prerequisites. BootDisk is persistent. Our tools cannot enable it or prepare a card.
2. Back up footage and the previous boot file. Download the HTML and open it locally in Chrome or Edge. The optional unsigned Windows launcher caches that page locally and opens the default browser. No elevation is necessary. Do not mix updates, active setup scripts or other extensions on the boot card.
3. Choose your ROM. Stop if validation fails. Check the downloaded file name, 48,576-byte size and SHA-256 above. Put `AUTOEXEC.BIN` in the root of the prepared SD card. Do not load it through the firmware update menu.
4. Power down and wait for the access light to go out before handling cards. First try Full HD 29.97p IPB Standard. Enable the desired INFO layout before pressing REC. Vary exposure and tilt, stop manually, play back and repeat.
5. For long takes use single recording to slot 1 CFexpress, exFAT with 524,288-byte allocation units. Select the same playback card. Use 8-bit SDR IPB Standard with 48 kHz 16-bit stereo LPCM. Turn off audio compression, Log, HDR PQ, crop, HQ, HFR, time-lapse and dual recording. Record RAW alone for either supported 8K DCI RAW mode.
6. Try a disposable clip first. Verify the last frames and sound. Budget more than the measured 105 GB for one hour of 4K DCI 59.94p. A displayed time estimate alone cannot confirm that the extension loaded. Unexpected power loss can make the entire take unreadable.
7. To disable, stop recording, turn off, wait for the access light to go out and use a normal card or restore your backed-up boot file. This leaves the existing BootDisk flag intact. Keep reports free of footage, ROMs, card images, generated binaries and serial numbers.
