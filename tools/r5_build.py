"""Build local EOS R5 2.2.1 RAM experiments. No raw media or installation API."""
# SPDX-License-Identifier: GPL-2.0-or-later
# Public v1.0.0: pinned vendored sources, one profile and an exact-output check.
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import r5_rom as rom

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "221"
UP = rom.UPSTREAM
XP = UP / "src/experimental/xpan"
RES = XP / "resident"
PIN = "623ddf2adfc260bb100470fb0a983bb2416e534a"

PLAY35_PROFILES = ("single35_play", "single35_display")
SINGLE35_PROFILES = ("single35", *PLAY35_PROFILES)
DUAL_RATE_PROFILES = ("single60_display", "single65_display", "single90_display")
CAPACITY_PROFILE = "single_capacity_display"
CAPACITY_DIAGNOSTIC = "single_capacity_diag"
WRITER_DIAGNOSTIC = "single_writer_diag"
EARLY_WRITER_DIAGNOSTIC = "single_writer_early_diag"
WRITER_DIAGNOSTICS = (WRITER_DIAGNOSTIC, EARLY_WRITER_DIAGNOSTIC)
DIAGNOSTIC_PROFILES = (CAPACITY_DIAGNOSTIC, *WRITER_DIAGNOSTICS)
WRITER_RATE_PROFILE = "single_writer_rate_display"
PAL_CAPACITY_PROFILE = "single_pal_capacity_display"
UHD_PROFILE = "single_uhd35_display"
UHD_LONG = "single_uhd120_display"
UHD_PROFILES = (UHD_PROFILE, UHD_LONG)
PAL_PROFILES = (PAL_CAPACITY_PROFILE, *UHD_PROFILES)
CAPACITY_PROFILES = (CAPACITY_PROFILE, *DIAGNOSTIC_PROFILES, WRITER_RATE_PROFILE, *PAL_PROFILES)
RATE_PROFILES = (*DUAL_RATE_PROFILES, *CAPACITY_PROFILES)
PLAYBACK_PROFILES = (*PLAY35_PROFILES, *RATE_PROFILES)
SINGLE_FILE_PROFILES = (*SINGLE35_PROFILES, *RATE_PROFILES)
LEVEL_PROFILES = ("hist_level", "single35_display", *RATE_PROFILES)
PROFILES = ("control", "hist", "stop30", "split256", "hist2", "hist_live", "hist_level", "split_exfat", *SINGLE_FILE_PROFILES)
SPLIT_PROFILES = ("split256", "split_exfat")
NATIVE_LAYOUT = ("hist2", "hist_live", *LEVEL_PROFILES)
HISTOGRAMS = ("hist", *NATIVE_LAYOUT)
SPLIT = (0xE036FA98, "split_entry", "4159d4f844027f59")
SPLIT_FLAG = (0xE0614D64, "split_flag_entry", "1746884623d0022d")
SPLIT_PAGES = {
    0xe0614000: "ef28a9cc68cfa48a1a676c6d9c713201e183ab202e1bf1971d708cb829e2d230",
    0xe060e000: "db7cd1c54882839f1c3f2712780dc52d0e34770e751f792c0d01750d42b1272e",
    0xe060f000: "a88bf46eaacff81839a6ed2e2b825792569ea3a57e51dd49d860c55075bbe6bc",
    0xe03d4000: "49ed6d18c47f3c0317d0cd3c9da49622b16e09e3591e64cd1fb07e96c1dbe5a0",
    0xe03d5000: "dcd8f486b163ad17505acf62849fdddcbb8727466a889f592b2c513d2c834fa8",
    0xe0613000: "94d2f5f44cf9f16c2a8164043f2714805aa881cc0a462584016a19c31058741c",
}
STOP = (0xE0B0BD6C, "stop_entry", "38b964f4aaf9a042")
PEER = (0xE0100C54, "root_peer_shim", "67f0b8ffdaf2c7f8")
HIST = ((0xE077A298, "hist_gate_entry", "f5f7eafe012808d0"),
        (0xE07C6FBC, "rec_state_entry", "10b5044603460321"),
        (0xE07D2908, "hist_notify_entry", "1822314641f60c03"))
HIST2 = ((0xE0A6A374, "hist_layout_entry", "05f57cfe01280ad0"),
         (0xE05FF79C, "hist_counter_entry", "0cf190f50028d1d1"))
LEVEL = (0xE0A69EE8, "level_layout_entry", "06f5c2f801281bd0")
LEVEL_PAGES = {
    0xe016c000: "2bc964187ee4219b9865da20b8de5cae00359274e692acab28641feea4d8feea",
    0xe05fd000: "6d241c42dc19cb877fc94198f09aeecb2988e6325f8895d9b0243b7954467987",
    0xe0602000: "f53bdf7dd24c57c7ada6b5dcf3c2682c1edc9e163b9e0256bf53d80a83a01dad",
    0xe076d000: "e3358a3df88da576ed22ba61638ac85eb707a6447d3f7ddd0afd65253fcf94f1",
    0xe07b8000: "fd468233510fee4a3190d1e666802fda2d25027e97699d8e115d616863afb382",
    0xe07d0000: "125f7426d22bae2a6e35918738d8af321c26a9dea4c9b94374ebd42c98866dc9",
    0xe07e0000: "219e2ce4ec6afb964e7efd63c092281b913ba3bb8e2d2aefbd2c6c7831bd0d91",
    0xe0a00000: "6a4d997c9991a3ad0a8dbd1cb85e139a03c853bce720fe7ffdaf17111c6cc28e",
    0xe0ac1000: "176a2128f72004661497e8c49bac599182d7e46a60d8fb0042c8d1c39dc74ad6",
    0xe0ac2000: "4b7754628d79b046c032f297e4579e87e1a75397fc7063537419b1264fe2408d",
    0xe0c8a000: "3c3c65dee062d32c27e94e402154cd3747be0273245cb7ac03b87a6f0173c4ad",
}
LAYOUT_PAGES = {
    0xe0a69000: "cd6e701742f331add5565167317fab48c25877cea9db4a315e805e00fcc51dc0",
    0xe09f2000: "6b64d576401945c05caf1c4dd08090455f5e47304ddfc953cf23991d6a200a27",
    0xe076e000: "9ef7f9872cdffa9d8358382ad6a5da404ef1d3d0304d3e0c0705d01c3670392b",
    0xe0600000: "a39d5b6282961799165f37e71ad307be05ecda41998685aaf0a0779ab4516c62",
    0xe0779000: "8842e7e2ecf0fd19c367b42398362ab1367c078c42b30a8c1398524595071d75",
    0xe07c5000: "d8653f84a4ac862dfd659d07a031ef07f5c44a700045914c8a1052f49ec49ce0",
}
LIMIT = 0xE0770168
# The original unsigned comparison and branch follow this single MOVW.
PLAY35_LIMIT_INSTRUCTION = 0xE08E1BFC
PLAY35_PAGE = PLAY35_LIMIT_INSTRUCTION & ~4095
PLAY35_PAGE_SHA256 = "499f837aea50c7b03fc65ece2e6c3d2844e8465efb500ee6948cf980c2c8990d"
PLAY35_STOCK_WORD = 0x20BAF24D  # movw r0, #53946
PLAY35_LIMIT_WORD = 0x50DCF24F  # movw r0, #62940
PLAY60_LIMIT_WORD = 0x02A0F8DF  # ldr.w r0, [pc, #672], stock 107892-frame literal
PLAY25_DURATION = (0xE08E1BCC, "play25_duration_entry", "c0eb4013c3eb0023")
CAPACITY_FRACTIONAL = (0xE08E1BB8, "capacity_fractional_duration_entry", "1d281fd03b2829d0")
CF_FRACTIONAL = (0xE08E1BB4, "capacity_fractional_duration_entry", "172819d01d281fd0")
LONG90_INIT = (0xE06124C8, "long90_init_entry", "4046c2f559fd6d1c")
LONG90_SAMPLE = (0xE03D550C, "long90_sample_entry", "2de9fc4799460700")
SINGLE35_PAGES = {
    0xe0612000: "8a25ca72f8f1ab74c70db195a7f79a932f697d13971f25faf8ba17ec09f139a8",
    **SPLIT_PAGES,
}
HEADER8 = ((0xe0611e38, "uhd_header_request", "aff2a41308220e20"),
           (0xe03a4350, "uhd_header_fill", "8698b0f5800f03d2"),
           (0xe060f648, "uhd_header_write", "0890686ab0f5800f"))
HEADER8_PAGES = {
    0xe0611000: "a391c581ad34e6c855c7eb5d2b5d72ed31bacce72bb62ff4ef896fc2e4d7bf0d",
    0xe03a4000: "35341a1c5f99edd7620eeb8572116c13a3ff53bf7101cdc99791e33e9f4613d1",
    0xe060f000: SPLIT_PAGES[0xe060f000],
}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def require(ok, why):
    if not ok:
        raise ValueError(why)

def emit(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")

IMAGE_SHA256 = "c75c7d6147a6e4f271bd5d4ac79811f47ef3ab0336e6bb09c878451313acfca6"

def clean_checkout():
    """Verify the vendored build inputs, including in a GitHub ZIP download."""
    lock = json.loads((ROOT / "tools/upstream.json").read_bytes())
    require(lock["commit"] == PIN and len(lock["files"]) == 29, "Wrong r-mod version")
    tracked = {p.relative_to(UP).as_posix() for p in UP.rglob("*")
               if p.is_file() and "__pycache__" not in p.parts}
    require(tracked == set(lock["files"]), "Unexpected or missing r-mod files")
    for name, digest in lock["files"].items():
        path = UP / name
        require(path.resolve().is_relative_to(UP.resolve()) and sha(path.read_bytes()) == digest,
                "Unexpected r-mod dependency: " + name)

clean_checkout()
sys.path.insert(0, str(UP / "tools"))
from contracts import MANIFEST as FW, admit_rom_with_provenance, patch_startup, validate_layout
from image_format import finalize_image, inspect_image

def pinned():
    clean_checkout()
    for module in ("contracts","image_format"):
        require(Path(sys.modules[module].__file__).resolve() == (UP / "tools"/(module+".py")).resolve(),
                "Unexpected upstream module")

def admit(data):
    require(data[0x1008e8:0x1008ee] == b"2.2.1\0", "Expected the 2.2.1 main ROM")
    startup, _ = admit_rom_with_provenance(data)
    fw, groups = rom.load_reference()
    checks = rom.check_fingerprints(data, fw, groups)
    require(checks["all_listed_checks_match"] and sum(map(len,groups.values())) == 206,
            "The pinned 206-region target checks failed")
    pages = json.loads((SRC / "pages.json").read_text(encoding="utf-8"))
    require(len(pages)==39, "Incomplete video page manifest")
    for key, digest in pages.items():
        i = int(key,16) - rom.BASE
        require(0 <= i <= len(data)-4096 and not i % 4096 and sha(data[i:i+4096]) == digest,
                "Unexpected video code page " + key)
    return startup, sorted(int(k,16) for k in pages)

def plan(profile, data):
    require(profile in PROFILES, "Unknown profile")
    hooks = [PEER] + (list(HIST) if profile in HISTOGRAMS else [])
    if profile in NATIVE_LAYOUT:
        for va, fingerprint in LAYOUT_PAGES.items():
            require(sha(data[va-rom.BASE:va-rom.BASE+4096]) == fingerprint, "Unexpected layout page "+hex(va))
        hooks.extend(HIST2)
    if profile in LEVEL_PROFILES:
        for va, fingerprint in LEVEL_PAGES.items():
            require(sha(data[va-rom.BASE:va-rom.BASE+4096]) == fingerprint, "Unexpected level page "+hex(va))
        hooks.append(LEVEL)
    if profile in SPLIT_PROFILES or profile in SINGLE_FILE_PROFILES:
        hooks.append(SPLIT)
    if profile == "split_exfat":
        for va, fingerprint in SPLIT_PAGES.items():
            require(sha(data[va-rom.BASE:va-rom.BASE+4096]) == fingerprint, "Unexpected writer page "+hex(va))
        hooks.append(SPLIT_FLAG)
    if profile in SINGLE_FILE_PROFILES:
        for va, fingerprint in SINGLE35_PAGES.items():
            require(sha(data[va-rom.BASE:va-rom.BASE+4096]) == fingerprint,
                    "Unexpected single-file writer page "+hex(va))
    if profile in ("stop30", "hist2", *SINGLE_FILE_PROFILES):
        hooks.append(STOP)
    if profile in RATE_PROFILES:
        require(struct.unpack_from("<I", data, 0x8e1ea0)[0] == 107892, "Unexpected playback duration literal")
        hooks.append(PLAY25_DURATION)
    if profile in CAPACITY_PROFILES:
        hooks.append(CF_FRACTIONAL if profile == UHD_LONG else CAPACITY_FRACTIONAL)
    if profile in ("single90_display", *CAPACITY_PROFILES):
        hooks.extend((LONG90_INIT, LONG90_SAMPLE))
    if profile == UHD_LONG:
        for page, digest in HEADER8_PAGES.items():
            require(sha(data[page-rom.BASE:page-rom.BASE+4096]) == digest,
                    "Unexpected MP4 header page "+hex(page))
        hooks.extend(HEADER8)
    pages = {va & ~4095 for va, _, _ in hooks}
    if profile in PLAYBACK_PROFILES:
        offset = PLAY35_PAGE - rom.BASE
        require(sha(data[offset:offset+4096]) == PLAY35_PAGE_SHA256 and
                struct.unpack_from("<I", data, PLAY35_LIMIT_INSTRUCTION-rom.BASE)[0] == PLAY35_STOCK_WORD,
                "Unexpected 29.97p playback duration page")
        pages.add(PLAY35_PAGE)
    for va, name, expected in hooks:
        require(data[va-rom.BASE:va-rom.BASE+8].hex() == expected, "Unexpected instructions: "+name)
    if profile in ("stop30", "hist2", *SINGLE_FILE_PROFILES):
        require(struct.unpack_from("<I",data,LIMIT-rom.BASE)[0] == 1799000 and
                struct.unpack_from("<I",data,0x770568)[0] == 449000, "Duration words changed")
    return hooks, sorted(pages)

def checksum(data):
    value = 0
    for word, in struct.iter_unpack("<I",data):
        value = (((value << 31) & 0xffffffff) | (value >> 1)) ^ word
    return value

def prepare(out, data, startup, pages, hooks, witnesses):
    require(set(pages) <= set(witnesses), "Missing runtime witness")
    def ck(va):
        return hex(checksum(data[va-rom.BASE:va-rom.BASE+4096]))+"u"
    config = f"#define FEATURE_PAGE_COUNT {len(pages)}\n#define FEATURE_WITNESS_COUNT {len(witnesses)}\n"
    if PLAY35_PAGE in pages and CAPACITY_FRACTIONAL not in hooks and CF_FRACTIONAL not in hooks:
        config += (f"#define PLAY35_PAGE {PLAY35_PAGE:#x}u\n"
                   f"#define PLAY35_WORD_INDEX {(PLAY35_LIMIT_INSTRUCTION - PLAY35_PAGE) // 4}u\n"
                   f"#define PLAY35_STOCK_WORD {PLAY35_STOCK_WORD:#x}u\n"
                   f"#define PLAY35_LIMIT_WORD {(PLAY60_LIMIT_WORD if PLAY25_DURATION in hooks else PLAY35_LIMIT_WORD):#x}u\n")
    emit(out/"feature-config.h", config)
    lines = ["const struct multi_target feature_targets[FEATURE_PAGE_COUNT] = {"]
    for i, va in enumerate(pages):
        sym = "boot_shadow_page" if not i else f"other_pages[{i-1}]"
        lines.append(f"{{{va:#x}u,(uintptr_t){sym}}},")
    lines += ["};", "const struct feature_witness feature_witnesses[FEATURE_WITNESS_COUNT] = {"]
    lines += [f"{{{v:#x}u,{ck(v)}}}," for v in witnesses]
    lines += ["};", "static const uint32_t expected_pages[] = {"+",".join(map(ck,pages))+"};",
              "static const struct code_patch hooks[] = {"]
    for va, name, expected in hooks:
        octets = ",".join(map(str,bytes.fromhex(expected)))
        lines.append(f"{{{va:#x}u,(uintptr_t){name},8,{{{octets}}}}},")
    emit(out/"video_targets.h", "\n".join(lines+["};",""]))
    emit(out/"firmware.inc", "".join(f".equ FW_{k.upper()}, {v:#x}\n" for k,v in FW.items() if type(v) is int))
    (out/"startup.bin").write_bytes(startup)
    # The boot page is filled from live ROM by feature_prepare_pages.
    (out/"target-page.bin").write_bytes(bytes(4096))
    ld = (SRC/"handoff.ld").read_text(encoding="utf-8")
    for key in ("autoexec_base","resident_base","objects_start","private_stack_bytes"):
        ld = ld.replace("@"+("STACK_BYTES" if key=="private_stack_bytes" else key.upper())+"@",hex(FW[key]))
    emit(out/"video.ld", ld)

    # Only keep the pinned two-core handoff up to the return of Canon init.
    # No watcher, file access, crop, shutter or audio initialization is linked.
    h = (RES/"handoff.S").read_text(encoding="utf-8")
    stop = " ldr r12, =FW_CANON_INIT\n blx r12\n"
    require(h.count(stop)==1, "Handoff boundary")
    h = h.split(stop)[0]+stop+""" add sp,sp,#4
 pop {r4-r11,pc}
resident_fail:
 cpsid if
9: wfi
 b 9b
.ltorg
.balign 16
.global copied_startup
copied_startup:
.incbin "startup.bin"
.global copied_cstart
.set copied_cstart, copied_startup + FW_CSTART_OFFSET
"""
    emit(out/"video_boot.S", h)
    root = (XP/"root_native.c").read_text(encoding="utf-8").split("CODE void root_late_facts(")[0]
    require("CODE void root_peer_check(void)" in root, "Root peer boundary")
    root = root.replace('#include "observer.h"\n','').replace('#include "observer-source.h"\n','')
    emit(out/"video_root.c",root+"\n#endif\n")
    shim = (XP/"menu_hooks.S").read_text(encoding="utf-8").split(".global root_peer_shim\n")[1].split(".ltorg")[0]
    emit(out/"video_peer.S",'.syntax unified\n.cpu cortex-a9\n.thumb\n.section .resident_text,"ax",%progbits\n'
         '.thumb_func\n.global root_peer_shim\nroot_peer_shim:\n'+shim.split("root_peer_shim:\n")[1]+".ltorg\n")

def build(profile, path, out, llvm):
    require(profile == UHD_LONG, "Only the v1.0.0 profile is released")
    pinned()
    data = rom.read_dump(path)
    startup, witnesses = admit(data)
    hooks, pages = plan(profile, data)
    if profile in NATIVE_LAYOUT:
        witnesses = sorted(set(witnesses) | LAYOUT_PAGES.keys())
    if profile in LEVEL_PROFILES:
        witnesses = sorted(set(witnesses) | LEVEL_PAGES.keys())
    if profile == "split_exfat":
        witnesses = sorted(set(witnesses) | SPLIT_PAGES.keys())
    if profile in SINGLE_FILE_PROFILES:
        witnesses = sorted(set(witnesses) | SINGLE35_PAGES.keys())
    if profile in PLAYBACK_PROFILES:
        witnesses = sorted({*witnesses, PLAY35_PAGE})
    if profile == UHD_LONG:
        witnesses = sorted({*witnesses, *HEADER8_PAGES})
    out = out.resolve()
    require(not out.exists() and out.is_relative_to((ROOT/"build").resolve()),
            "Choose a new output directory under build/")
    out.mkdir(parents=True)
    prepare(out,data,startup,pages,hooks,witnesses)
    def run(name,*args):
        cmd = [str(llvm/name),*map(str,args)]
        result = subprocess.run(cmd, cwd=out, capture_output=True, text=True)
        with (out/"build.log").open("a",encoding="utf-8") as log:
            log.write(json.dumps(cmd)+"\n"+result.stderr)
        if result.returncode:
            raise RuntimeError(name+": "+result.stderr[:2500])
        return result.stdout
    version = run("clang","--version").splitlines()[0]
    require("clang version 22.1.3 " in version, "This build expects LLVM 22.1.3")
    inputs = [out/"video_root.c", SRC/"video_pages.c", SRC/"memcpy.S", RES/"boot_mmu.c",
              *(XP/(x+".c") for x in ("root_plan","root_profile","boot_policy","multi_plan","code_patch")),
              XP/"target_page.S",XP/"root_switch.S",out/"video_peer.S"]
    if profile in HISTOGRAMS:
        inputs += [SRC/"hist_gate.c",SRC/"hist_hooks.S",XP/"rec_state_hook.S"]
    if profile in NATIVE_LAYOUT:
        inputs += [SRC/"hist2_hooks.S"]
    if profile in LEVEL_PROFILES:
        inputs += [SRC/"level_gate.c", SRC/"level_hook.S"]
    if profile=="hist2":
        inputs += [SRC/"stop_hook.S"]
    if profile in SPLIT_PROFILES:
        inputs += [SRC/"split_probe.c",SRC/"split_hook.S"]
    if profile=="split_exfat":
        inputs += [SRC/"split_flag.S"]
    if profile=="stop30":
        inputs += [SRC/"stop_probe.c",SRC/"stop_hook.S"]
    single_sources = [ROOT/"src/r5_single_file.c", ROOT/"src/r5_single_file.h",
                      ROOT/"src/r5_recording.h"] if profile in SINGLE_FILE_PROFILES else []
    if profile in CAPACITY_PROFILES:
        inputs += [SRC/"capacity_record.c", SRC/"stop_hook.S", SRC/"split_hook.S"]
    elif profile in SINGLE_FILE_PROFILES:
        inputs += [SRC/"single35.c", single_sources[0], SRC/"stop_hook.S", SRC/"split_hook.S"]
    if profile in RATE_PROFILES:
        inputs.append(SRC/"play25_duration.S")
    if profile in ("single90_display", *CAPACITY_PROFILES):
        inputs += [SRC/"long90_layout.c", SRC/"long90_hooks.S"]
    if profile in UHD_PROFILES:
        if profile == UHD_PROFILE:
            require(plan(PAL_CAPACITY_PROFILE, data) == (hooks, pages), "UHD must reuse PAL sites")
        else:
            inputs.append(SRC/"uhd_header.S")
        modules = ("r5_uhd_trial", "r5_crm_trial")
        single_sources += [ROOT/"src"/(module+ext) for module in modules for ext in (".c", ".h")]
        inputs += [SRC/"uhd_record.c", SRC/"mp4_snapshot.c", SRC/"crx_snapshot.c",
                   *(src for src in single_sources if src.suffix == ".c")]
    def compile_one(src):
        flags = ["--target=arm-none-eabi","-mcpu=cortex-a9","-mfloat-abi=soft","-mno-unaligned-access",
                 "-ffreestanding","-fno-builtin","-Wall","-Wextra","-Werror","-I",out,"-I",RES,"-I",XP]
        if profile=="split_exfat" and src.name=="split_probe.c":
            flags += ["-DSPLIT_EXFAT=1"]
        if profile in DUAL_RATE_PROFILES and src.name == "single35.c":
            flags += ["-DR5_LONG_DUAL_RATE=1"]
        if profile in ("single65_display", "single90_display") and src.name in ("single35.c", "play25_duration.S"):
            flags += ["-DR5_LONG_65_MIN=1"]
        if profile in ("single90_display", *CAPACITY_PROFILES) and src.name in ("single35.c", "play25_duration.S", "hist_gate.c"):
            flags += ["-DR5_LONG_90_MIN=1"]
        if profile in CAPACITY_PROFILES and src.name in ("capacity_record.c", "play25_duration.S", "long90_layout.c", "hist_gate.c"):
            flags += ["-DR5_LONG_CAPACITY=1"]
        if profile in (WRITER_RATE_PROFILE, *PAL_PROFILES) and src.name in ("capacity_record.c", "long90_layout.c", "uhd_record.c"):
            flags += ["-DR5_WRITER_RATE=1"]
            if profile in PAL_PROFILES:
                flags += ["-DR5_PAL_CAPACITY=1"]
        if profile in UHD_PROFILES:
            flags += ["-DR5_UHD_35=1" if profile == UHD_PROFILE else "-DR5_UHD_LONG=1", "-I", ROOT/"src"]
            if src.name == "uhd_record.c":
                flags += ["-DR5_LONG_CAPACITY=1"]
        if profile in DIAGNOSTIC_PROFILES and src.name == "capacity_record.c":
            flags += ["-DR5_CAPACITY_DIAGNOSTIC=1"]
        if profile in WRITER_DIAGNOSTICS and src.name in ("capacity_record.c", "long90_layout.c"):
            flags += ["-DR5_WRITER_DIAGNOSTIC=1"]
        if profile == EARLY_WRITER_DIAGNOSTIC and src.name == "capacity_record.c":
            flags += ["-DR5_EARLY_WRITER_DIAGNOSTIC=1"]
        if profile in NATIVE_LAYOUT and src.name=="hist_gate.c":
            flags += ["-DHIST2=1"]
            if profile=="hist2":
                flags += ["-DHIST_DIAG=1"]
            if profile in LEVEL_PROFILES:
                flags += ["-DKEEP_LEVEL=1"]
        if src.suffix==".c":
            optimize = "-O2" if src.name in ("single35.c", "capacity_record.c") else "-Oz"
            if profile in UHD_PROFILES and (src in single_sources or src.stem in
                                           ("uhd_record", "mp4_snapshot", "crx_snapshot")):
                optimize = "-Os"
            flags += ["-std=c11",optimize,"-mthumb","-fno-unwind-tables","-fno-asynchronous-unwind-tables",
                      "-fno-stack-protector","-fstack-usage","-fno-common"]
        else:
            flags += ["-marm"]
        obj = src.stem+".o"
        run("clang",*flags,"-c",src,"-o",obj)
        return obj
    objects = [compile_one(s) for s in inputs]
    footer = compile_one(UP/"src/r5_221/footer.S")
    def link():
        boot = compile_one(out/"video_boot.S")
        run("ld.lld","--no-undefined","--fatal-warnings","-T","video.ld","-Map=video.map",
            "-o","video.elf",boot,*objects,footer)
        lines = run("llvm-nm","-n","video.elf").splitlines()
        return {n:int(a,16) for a,_,n in (line.split() for line in lines if len(line.split())==3)}
    symbols = link()
    layout = validate_layout(symbols)
    patched = patch_startup(startup,symbols["copied_startup"],symbols)
    (out/"startup.bin").write_bytes(patched)
    require(link()==symbols,"Unstable second link")
    require(not run("llvm-nm","-u","video.elf").strip() and
            "R_ARM_" not in run("llvm-readobj","--relocations","video.elf"),"Unresolved references")
    run("llvm-objcopy","-O","binary","video.elf","video.raw")
    raw = (out/"video.raw").read_bytes()
    require(len(raw)==symbols["_image_bytes"] and raw[:4].hex()=="00bf01e0" and raw[7]==0xea,"Entry layout")
    image = finalize_image(raw)
    require(len(image) == 48576 and sha(image) == IMAGE_SHA256, "Result differs from the v1.0.0 reference")
    offset = symbols["_resident_load_offset"] - symbols["_resident_start"]
    start = offset+symbols["copied_startup"]
    require(image[start:start+4096]==patched,"Wrong linked startup")
    for site in FW["patches"]:
        pos = site["offset"]
        target = rom.thumb_branch_target(patched,pos,base=symbols["copied_startup"],link=site["link"])
        require(target==symbols[site["symbol"]] & ~1,"Startup branch mismatch")
    require(symbols["_start"]==FW["autoexec_base"] and symbols["private_root"]%16384==0 and
            symbols["boot_shadow_page"]%4096==0 and symbols["children"]%1024==0, "Root alignment")
    for i,(va,name,expected) in enumerate(hooks):
        require(symbols["_resident_start"] <= symbols[name] < symbols["_resident_data_end"],"Hook range")
        pos = offset+symbols["hooks"]+i*28
        require(struct.unpack_from("<III",image,pos)==(va,symbols[name]|1,8)
                and image[pos+12:pos+20].hex()==expected,"Linked hook metadata")
    for i,page in enumerate(pages):
        phys = symbols["boot_shadow_page"] if not i else symbols["other_pages"]+(i-1)*4096
        require(struct.unpack_from("<II",image,offset+symbols["feature_targets"]+i*8)==(page,phys),
                "Linked page metadata")
    require(sha(rom.read_dump(path))==sha(data),"ROM changed during build")
    pinned()
    emit(out/"disassembly.txt",run("llvm-objdump","-d","video.elf"))
    emit(out/"symbols.json",json.dumps(symbols,indent=2))
    report = dict(profile=profile,hardware_tested=False,upstream=PIN,compiler=version,
                  rom_sha256=sha(data),image=inspect_image(image),reservation=layout,
                  hook_sites=[hex(a) for a,_,_ in hooks],shadow_pages=list(map(hex,pages)),
                  source_sha256={s.relative_to(ROOT).as_posix():sha(s.read_bytes()) for s in
                                 sorted([*SRC.glob("*.*"),Path(__file__).resolve(),ROOT/"tools/r5_rom.py",*single_sources])})
    if profile in PLAY35_PROFILES:
        report["playback_limit_2997p_frames"] = 62940
    if profile in DUAL_RATE_PROFILES:
        target_ms, playback_frames = {
            "single60_display": (3599000, 90000), "single65_display": (3900000, 97550),
            "single90_display": (5400000, 135050),
        }[profile]
        report.update(playback_limit_2500p_frames=playback_frames, playback_limit_2997p_frames=107892,
                      recording_target_ms={"25p": target_ms, "29.97p": 3539000})
    if profile in CAPACITY_PROFILES:
        report.update(recording_rates=["25p", "29.97p", "59.94p"],
                      recording_policy="stop at the first index or header reserve",
                      video_index_entries=216000, ctts_entries=216000, pcm_chunk_entries=28125,
                      playback_limit_frames={"25p": 216000, "29.97p": 216000, "59.94p": 216000})
    if profile == WRITER_RATE_PROFILE:
        report.update(recording_rate_source="paired native 59.94p movie descriptors, same-take primary sample grant and fresh writer progress; matching GUI for 25p and 29.97p")
    if profile in PAL_PROFILES:
        report.update(recording_rate_source="paired native 25p or 59.94p descriptors, same-take primary sample and fresh writer progress, matching GUI for 29.97p",
                      pal_header_policy=dict(fixed_metadata_bytes=262144, free_box_allowance_bytes=8,
                                             reserve_after_cluster_alignment_bytes=131072,
                                             growth_before_sample_alignment_bytes=64),
                      pal_compatibility_close=dict(elapsed_ms=7440000, pcm_samples_per_channel=357120000,
                                                   reason="normal close before the tested FFmpeg MOV reader's PCM sample ceiling"))
    if profile == UHD_PROFILE:
        report.update(uhd_trial=dict(modes=["3840x2160 AVC IPB", "7680x4320 HEVC IPB",
                                            "8192x4320 standard RAW"], fps=[30000, 1001],
                                     destination="single primary A, exFAT", cluster_bytes=524288,
                                     stock_tables=True, deadline_ms=2100000),
                      recording_policy="FHD index or header reserve. UHD and standard CRM use stock tables for 35 minutes.")
    if profile == UHD_LONG:
        # The earlier FHD policy still exists for small clusters. Keep its
        # limits out of the CFexpress summary, including the 25p 124-min cap.
        sd_keys = ("recording_rates", "recording_policy", "recording_rate_source",
                   "video_index_entries", "ctts_entries", "pcm_chunk_entries",
                   "pal_header_policy", "pal_compatibility_close")
        report["sd_fhd_fallback"] = {key: report.pop(key) for key in sd_keys}
        cf_rows, cf_pcm = 224000, 22875
        report.update(recording_rates=["23.98p", "24p", "25p", "29.97p", "50p", "59.94p"],
                      recording_policy="CFexpress single file: per-mode deadline or earlier normal close on resource or progress limits",
                      recording_rate_source="matched recorder and native writer clocks; see uhd_trial for supported modes",
                      video_index_entries=cf_rows, ctts_entries=cf_rows, pcm_chunk_entries=cf_pcm,
                      uhd_trial=dict(destination="single primary A, exFAT", cluster_bytes=524288,
                          mp4_workspace_per_bank=8 << 20, mp4_video_entries=cf_rows,
                          mp4_pcm_chunks=cf_pcm, mp4_ctts_rows=cf_rows,
                          mp4="IPB standard SDR 8-bit, stereo LPCM 48 kHz 16-bit",
                          deadline_ms={**{
                              f"{label} {rate}":3600000 if rate in ("50","59.94") else 7200000
                              for label in ("FHD AVC","4K UHD AVC","4K DCI AVC","8K UHD HEVC","8K DCI HEVC")
                              for rate in ("23.98","24","25","29.97","50","59.94")
                              if (rate!="24" or "DCI" in label)
                              and (not label.startswith("8K") or rate not in ("50","59.94"))},
                              "8K RAW 29.97":3600000, "8K RAW Light 29.97":3600000}),
                      playback_limit_frames={"23.98p":216000, "24p":216000, "25p":216000,
                                             "29.97p":cf_rows, "50p":216000, "59.94p":cf_rows})
        require(len(report["uhd_trial"]["deadline_ms"]) == 25, "Incomplete CFexpress mode list")
    if profile in DIAGNOSTIC_PROFILES:
        report.update(recording_policy="short test of ordinary movie timer and writer admission",
                      diagnostic_deadline_ms={"confirmed GUI take without matched writer": 35000,
                                              "GUI without confirmed take": 45000,
                                              "admitted recording": 40000})
    if profile == WRITER_DIAGNOSTIC:
        report.update(recording_policy="short test of the 59.94p writer and sample callbacks",
                      diagnostic_deadline_ms={
                          "25p and 29.97p": report["diagnostic_deadline_ms"],
                          "59.94p without confirmed take": 59000,
                          "59.94p confirmed": {
                              "snapshot_at": 35000, "base": 36000, "per_writer_stage": 3000, "per_sample_stage": 1000,
                              "writer_stages": ["unseen", "callback", "finite limit", "pending split",
                                                "writer identity", "format", "matched format"],
                              "sample_stages": ["unseen", "sample entry", "accepted 59.94p extended bank"]}})
    if profile == EARLY_WRITER_DIAGNOSTIC:
        report.update(recording_policy="early, short observation of the ordinary movie writer",
                      diagnostic_deadline_ms={
                          "without confirmed take": 31000,
                          "missed snapshot or diagnostic deadline": 32000,
                          "confirmed take": {
                              "snapshot_from": 5000, "snapshot_before": 6000, "deadline_grace_exclusive": 250,
                              "base": 6000, "per_writer_stage": 3000, "per_sample_stage": 1000,
                              "writer_stages": ["unseen", "callback", "finite limit", "pending split",
                                                "writer identity", "descriptor not 59.94p AVC/PCM",
                                                "59.94p descriptor with a different GUI rate",
                                                "59.94p descriptor and GUI agree"],
                              "sample_stages": ["unseen", "sample entry", "accepted 59.94p extended bank"]}})
    emit(out/"build.json",json.dumps(report,indent=2)+"\n")
    (out/"AUTOEXEC.BIN").write_bytes(image)
    return report

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("profile",choices=[UHD_LONG])
    ap.add_argument("--rom",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    ap.add_argument("--llvm",type=Path,required=True)
    a=ap.parse_args()
    result=build(a.profile,a.rom,a.output,a.llvm.resolve())
    print(a.profile,result["image"],result["reservation"])
