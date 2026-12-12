# Canon EOS R5 Video · Live overlays and extended recording

[简体中文](README.md) · **English**

[![EOS R5](https://img.shields.io/badge/EOS_R5-2.2.1-24292f.svg)](https://asia.canon/en/support/0401103802)
[![Release](https://img.shields.io/badge/Release-v1.0.0-187755.svg)](https://github.com/sedirk/canon-r5-video-firmware/releases/tag/v1.0.0)
[![License](https://img.shields.io/badge/License-GPL--2.0--or--later-blue.svg)](LICENSE)

Keep the native luma or RGB histogram and two-axis electronic level on screen after pressing REC in supported Full HD modes. Record longer takes in a single playable file. Both features ship in one SD-loaded extension and have different mode requirements.

**[Get v1.0.0](https://github.com/sedirk/canon-r5-video-firmware/releases/tag/v1.0.0)** · [Offline HTML builder](https://github.com/sedirk/canon-r5-video-firmware/releases/download/v1.0.0/Canon-R5-221-Video-Patcher.html) · [Mode planner in Chinese](https://github.com/sedirk/canon-r5-video-firmware/releases/download/v1.0.0/r5-mode-guide.html) · [Verification](docs/VERIFICATION.md)

> [!IMPORTANT]
> **Original EOS R5, Canon firmware 2.2.1 only.** You need your own 64 MiB main ROM dump, an already enabled BootDisk flag and a prepared boot SD card. A Canon .FIR update is not a compatible input. The R5 C, R5 Mark II and other versions are unsupported. Read [setup and recovery](docs/GETTING_STARTED.md#english) before use.

## 1. What changes

| Problem | Extension behavior | Evidence |
| --- | --- | --- |
| The histogram disappears at REC | Keeps the selected native luma or RGB histogram visible and updating | Both views observed on camera in FHD 29.97p |
| The level disappears at REC | Preserves the native level and both axes while respecting INFO selection | Tested with the histogram. A later combined FHD take ran for 58:59 |
| The camera stops at 29:59 | Extends the time policy, sample indexes and in-camera playback limits for supported single-file modes | **4K DCI 59.94p ran for 1:00:00.063** with automatic stop and in-camera playback |

**Overlays.** Select the desired INFO layout before recording. The display logic targets normal Full HD IPB Standard at 25, 29.97, 50 and 59.94p. Camera evidence is concentrated at 29.97p. We do not claim overlays for 4K, 8K or RAW.

**Long takes.** Boot from SD and use slot 1 CFexpress for movie recording and playback. The following are targets for 25 combinations under the [stated conditions](docs/GETTING_STARTED.md#english). Heat, power, media speed, free space and index capacity can stop a take earlier.

| Format | Two-hour target | One-hour target |
| --- | --- | --- |
| FHD and 4K UHD AVC | 23.98 / 25 / 29.97p | 50 / 59.94p |
| 4K DCI AVC | 23.98 / 24 / 25 / 29.97p | 50 / 59.94p |
| 8K UHD HEVC | 23.98 / 25 / 29.97p | — |
| 8K DCI HEVC | 23.98 / 24 / 25 / 29.97p | — |
| 8K DCI RAW Standard or RAW Light | — | 29.97p |

MP4 requires IPB Standard, 8-bit SDR and 48 kHz stereo LPCM. The two-hour deadlines have been tested on the desktop only. This release does not add oversampled 4K60, 8K60 or Open Gate.

## 2. Camera results

| Take | Single-file result | Scope |
| --- | --- | --- |
| 4K DCI 59.94p IPB Standard | 105.11 GB, 215,788 frames | Same output as v1. Whole file read, continuous timestamps, six decoded windows. Owner confirmed automatic stop and in-camera playback |
| 8K DCI 29.97p IPB Standard | 1:06:32.655, 119,660 frames | Passed the earlier cut-off. Two hours remain unverified |
| 8K DCI 29.97p RAW Standard | 1:00:00.130 | Earlier build, automatic stop and playback confirmed |
| FHD 29.97p | 64.164 s overlay check and a 58:59.169 combined take | Earlier builds, on-camera display and playback observations |

[Measurements](docs/evidence/recording.json) · [299 ARM checks](docs/evidence/arm-checks.json) · [Per-mode targets](docs/evidence/targets.json)

## 3. Build locally without Python

1. Download the HTML from [Releases](https://github.com/sedirk/canon-r5-video-firmware/releases/tag/v1.0.0). Open it in Chrome or Edge, then select EN. The optional Windows launcher opens the same page.
2. Select your own 67,108,864-byte main ROM. It stays in the browser. Download `AUTOEXEC.BIN` only after the input fingerprints and output SHA-256 pass.
3. Back up your existing boot file on a computer. Put the generated file in the root of your prepared boot SD. Power down and wait for the access light to go out before inserting or removing cards. Make a short disposable test recording and play the end back before attempting a long recording.
4. To stop loading the extension, power down, wait for the light to go out, and swap in a normal card or restore the previous boot file. The existing BootDisk flag remains enabled.

![Offline builder and illustration of Full HD overlays](docs/images/offline-en.png)

> [!WARNING]
> Unofficial and experimental. Losing power or encountering a write error can cost an entire take. Keep an independent backup for important work. Canon thermal and power protections remain in place. Do not share ROMs, Canon updates or generated boot files, including in issues.

## 4. Development and credits

[Build and test](docs/BUILD.md) · [Release notes](CHANGELOG.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)

Based on [r-mod](https://github.com/WhiteAvocad0/r-mod) and work from the Magic Lantern community. The [EOS R / R6 project](https://github.com/simoneluconi/magiclantern-eosr) informed recording research. Release organization follows [Nikon Z Astro Firmware](https://github.com/sedirk/nikon-z-astro-firmware).

Software is available under [GPL-2.0-or-later](LICENSE). Canon and EOS are trademarks of their owners. This project is independent of Canon.
