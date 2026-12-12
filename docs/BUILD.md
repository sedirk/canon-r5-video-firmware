# Build and verification · 构建与复核

一般使用只需下载 HTML。以下命令用于从源码重建同一个公开版本，供开发者审计。所有命令从仓库根目录运行。使用本地磁盘上的工作目录，不要直接在相机卡上运行。目录名称允许空格。

## Without a camera or ROM · 无机身测试

Python 3.11+ and a C11 compiler. No network, card or personal fixtures are needed. The pinned r-mod files are included in source archives.

```sh
python -B -m unittest discover -s tests
python -B experiments/high-resolution/mode_guide.py --check
clang -std=c11 -O2 -Wall -Wextra -Werror -DR5_UHD_LONG=1 -Isrc tests/test_release_modes.c src/r5_uhd_trial.c src/r5_crm_trial.c -o test-modes
```

Run `./test-modes` on Linux/macOS or `.\test-modes.exe` on Windows. The host executable checks 25 mode policies, unsupported combinations and stop behavior. It does not start camera code.

## Rebuild with a private main ROM · 机主本地构建

Tested on Windows x64, Python 3.12, Unicorn 2.1.4 and LLVM 22.1.3. The LLVM directory must contain clang, ld.lld, llvm-nm, llvm-readobj, llvm-objcopy and llvm-objdump. The original EOS R5 must run 2.2.1. Use your own camera's matching 64 MiB main ROM and keep it private. Never substitute a Canon update file.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install unicorn==2.1.4
& $py -B make_package.py --rom "D:\Private\main.rom" --llvm "C:\LLVM\bin"
```

Replace both example paths. After installing the dependencies the rebuild is offline. A successful run creates a fresh `dist/<run>/AUTOEXEC.BIN`. It must have 48,576 bytes and SHA-256 `c75c7d6147a6e4f271bd5d4ac79811f47ef3ab0336e6bb09c878451313acfca6`. Keep all files under build, local and dist private. Intermediate files can contain the camera startup page, source paths and ROM hashes. If any command fails, do not install intermediate output.

构建脚本验证固定的上游源码，再校验机主主 ROM 的版本、签名、206 个区域及 66 个页面。构建仅开放 `single_uhd120_display`。部分源码保留历史分支，用于回退逻辑和模拟对照。校验器还会核对镜像、符号与源文件集合，并运行 299 项 ARM 模拟。只有校验成功才向 dist 输出。

## Audit the browser build · 网页生成过程

1. [tools/r5_build.py](../tools/r5_build.py) compiles and links the public source with the owner's verified startup page. It rejects an unexpected output hash.
2. [tools/make_patcher.py](../tools/make_patcher.py) verifies that exactly seven declared branch edits transform the local page into the linked page. It exports two compiled extension segments while excluding the entire 4,096-byte startup page and the final checksum. The check inventory and segment digests are in [patches/v1.json](../patches/v1.json).
3. [ui/engine.js](../ui/engine.js) checks the owner's input locally, sources the omitted page from that input and verifies the final image digest. The [HTML template](../ui/patcher.template.html) makes the download available only after validation. Its content policy blocks network connections.
4. To compare the committed HTML and recipe with your local build, pass the actual build directory to `python -B tools/make_patcher.py build/<run> --rom <private-ROM> --check`. Omit `--check` only when intentionally regenerating those files.
5. The optional Windows launcher embeds the same HTML. From Windows PowerShell run `.\tools\windows\build.ps1 -OutPath "$PWD\Canon-R5-221-Video-Patcher.exe"` with an unused output path. It uses the installed .NET Framework compiler. Run with `--verify-only` to check its embedded resource without opening a browser. Download checksums apply to the distributed executable. A newly compiled launcher may have different compiler metadata.

An independent rebuild still requires a private ROM. No tooling here flashes a camera, enables BootDisk, prepares a disk or writes to a selected camera card.
