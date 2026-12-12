# Third-party notices · 第三方来源

This software is released under the GNU General Public License, version 3 or any later version (GPL-3.0-or-later). See [LICENSE](LICENSE). Copyright in contributions remains with their respective authors. No warranty is offered.

We use the option to follow GPLv3 provided by the upstream licenses. The original notices and license choices for the upstream files remain intact.

## Source included in this release

- **[WhiteAvocad0/r-mod](https://github.com/WhiteAvocad0/r-mod/tree/623ddf2adfc260bb100470fb0a983bb2416e534a)**, commit `623ddf2adfc260bb100470fb0a983bb2416e534a`, GPL-2.0-or-later. [The source subset](references/upstream/canon-r5-mod) supplies the entry, resident handoff, page layout, recording observer, platform manifests and build contracts. [File digests](tools/upstream.json) pin this subset. The original [license](references/upstream/canon-r5-mod/LICENSE) and [notices](references/upstream/canon-r5-mod/THIRD_PARTY_NOTICES.md) are preserved. Paths in the latter refer to the complete upstream tree.
- **Magic Lantern**. The entry convention, footer and image checksum logic derive through r-mod from Magic Lantern work including Trammell Hudson's code. The upstream notices identify revision `142472e95054d73640f50789ac0fd66325499d82` and the corresponding files.
- **Changes in this project, 2026-12-13.** The builder selects the two-core handoff from the pinned source and generates a video-specific configuration, linker layout and page set. The project integrates original-camera display selection, level updates, recording time and sample-table policies, local verification and a browser builder. The HTML contains compiled extension sections. Corresponding source and build instructions are shipped with this release. The optional Windows launcher wraps that same HTML and has [source](tools/windows/Launcher.cs).

## References and external tools

[EOS R / R6 research](https://github.com/simoneluconi/magiclantern-eosr/tree/0cd377d50e817f68f1378801d3e13dc8e5187f36) and [Canon R5 extensions](https://github.com/lyz776/canon-r5-extensions/tree/25b3fd4d86f99ed568d1cd4b294eaa9547e42e1b) provided useful comparisons. Release organization draws on [Nikon Z Astro Firmware](https://github.com/sedirk/nikon-z-astro-firmware).

The build uses locally supplied LLVM, Python, Unicorn and optionally the Windows .NET Framework compiler. No compiler, SDK, desktop browser or third-party application is bundled. The screenshots show this project's interface with an original illustrative graphic.

Canon and EOS are trademarks of their respective owners. No proprietary ROM dump, .FIR update, complete camera boot file or private footage is distributed. The project license does not grant rights to Canon firmware. Use your own lawfully obtained input and keep the output private.

本项目采用 GPL-3.0-or-later。上游组件允许选择较新版本的 GPL，原始许可和署名均保留。这里只提供项目源码、扩展代码、校验数据和工具，不附带佳能固件、用户转储、完整启动镜像或私人原片。
