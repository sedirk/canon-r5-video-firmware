"""Verify the published EOS R5 2.2.1 build and replay it offline with Unicorn."""
# SPDX-License-Identifier: GPL-2.0-or-later
from __future__ import annotations
import argparse
from contextlib import contextmanager
import json
import struct
import sys
from tempfile import NamedTemporaryFile
from pathlib import Path

import r5_build as b
from r5_build import ROOT, require, sha

from r5_entry_emu import _load_unicorn, verify_entry

uc, arm = _load_unicorn()

# These values describe the tested output, never a specific owner's input ROM.
RELEASE_BYTES = 48576
RELEASE_SHA256 = "c75c7d6147a6e4f271bd5d4ac79811f47ef3ab0336e6bb09c878451313acfca6"
SYMBOLS_SHA256 = "21b8981161b9b346da990447d207cc2f720cfbf8d3a5e62911648c59c585a5e7"


BASE, SP, EXIT = 0xe0000000, 0x370000, 0x380000
STATE, WINDOW, CACHE_Y, CACHE_RGB = 0x16dd4, 0x2223c, 0x22928, 0x22938
CLOCK, GUI = 0xc021000c, 0x40000
PRESS, START, CONFIRM = 0xe0b0b883, 0xe0b0bf2b, 0xe0b0bd2d
R = [getattr(arm, "UC_ARM_REG_R"+str(i)) for i in range(13)]
LR, STACK, PC = arm.UC_ARM_REG_LR, arm.UC_ARM_REG_SP, arm.UC_ARM_REG_PC

def words(*values):
    return struct.pack("<"+"I"*len(values), *(v & 0xffffffff for v in values))

class Replay:
    def __init__(self, data, image, symbols):
        self.data, self.s, self.passed = data, symbols, []
        m = self.m = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        m.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        m.mem_map(0, 0x400000)
        m.mem_map(BASE, len(data))
        m.mem_write(BASE, data)
        m.mem_map(CLOCK & ~4095, 4096)
        start = symbols["_resident_start"]
        off = symbols["_resident_load_offset"]
        m.mem_write(start, image[off:off+symbols["_resident_data_end"]-start])
        self.set(0x171dc, GUI)
        self.set(GUI+0x1f8,0x14)
        self.set(GUI+0xf10,0,0,2997,0,0,3,1,0)

    def set(self, addr, *vs):
        self.m.mem_write(addr, words(*vs))

    def word(self, addr):
        return struct.unpack("<I", self.m.mem_read(addr, 4))[0]

    @contextmanager
    def returns(self, values):
        """Supply only external service results. Leave original ROM bytes in place."""
        calls = []
        def stub(m, addr, size, user):
            calls.append(addr)
            m.reg_write(R[0], values[addr])
            m.reg_write(PC, m.reg_read(LR))
        hooks = [self.m.hook_add(uc.UC_HOOK_CODE,stub,begin=a,end=a) for a in values]
        try:
            yield calls
        finally:
            for h in hooks:
                self.m.hook_del(h)

    def run(self, addr, arg=0, end=EXIT, lr=EXIT|1):
        m = self.m
        # A former run may have translated through the next stopping PC.
        # Re-translate with this run's endpoint and code hooks.
        m.ctl_flush_tb()
        for reg, val in ((LR, lr), (STACK, SP), (R[0], arg)):
            m.reg_write(reg, val)
        try:
            m.emu_start(addr | 1, end, count=1500000)
        except uc.UcError as e:
            raise RuntimeError(f"ARM error from {addr:#x} at {m.reg_read(PC):#x}") from e
        require(m.reg_read(PC) == end, f"unexpected PC {m.reg_read(PC):#x} from {addr:#x}, expected {end:#x}")
        require(m.reg_read(STACK) == SP-(8 if end==0xe07c6fc4 else 0), "stack imbalance")
        return m.reg_read(R[0])

    def prepare(self, profile):
        m, s, data = self.m, self.s, self.data
        inp, cpu, ram, stock = 0x11000, 0x12000, 0x13000, 0x300000
        root, children, shadow = s["private_root"], s["children"], s["boot_shadow_page"]
        desc = [0xe005d406+(i//16)*0x1000000 for i in range(64)]
        self.set(stock+4*0xe00, *desc)
        self.set(cpu, 0xd3, 0, 0x40c5187d, 0x45, 0xdffc4800, 0xdffc0000, 7, 0x55555555, 3, *desc[:48])
        self.set(inp, cpu, 0, stock, 0xe0100000, shadow, ram, root, children, s["shape"],
                 root, children, shadow, s["_resident_start"], s["_resident_data_end"], s["_bss_objects_end"])
        def prepare_as(expected):
            result = self.run(s["root_prepare"], inp)
            require(result == expected, f"root_prepare {result}, expected {expected}")
        prepare_as(1)
        self.set(inp+4, 0x410fc090)
        prepare_as(3)
        self.set(ram, 0x114406, 0x214406, 0x114406, 0x214406)
        # This page is deliberately outside the stock startup's checksum.
        va = 0xe077a2a0
        orig = self.word(va)
        self.set(va, orig^1)
        prepare_as(4)
        self.set(va, orig)
        prepare_as(6)
        self.passed.append("root_prepare rejects wrong CPU, RAM and ROM and accepts synthetic Canon descriptors")
        hooks, pages = b.plan(profile, data)
        if profile == "single35_play":
            original_hooks, original_pages = b.plan("single35", data)
            require(hooks == original_hooks and set(pages) == set(original_pages) | {0xe08e1000},
                    "unexpected change to the single35 hooks or playback page set")
        if profile == "single35_display" or profile in b.RATE_PROFILES:
            display_hooks, display_pages = b.plan("hist_level", data)
            movie_hooks, movie_pages = b.plan("single35_play", data)
            parent_hooks = set(display_hooks) | set(movie_hooks)
            if profile in b.RATE_PROFILES:
                parent_hooks.add((0xe08e1bcc, "play25_duration_entry", "c0eb4013c3eb0023"))
            if profile in b.CAPACITY_PROFILES:
                parent_hooks.add((0xe08e1bb4, "capacity_fractional_duration_entry", "172819d01d281fd0")
                                 if profile==b.UHD_LONG else
                                 (0xe08e1bb8, "capacity_fractional_duration_entry", "1d281fd03b2829d0"))
            expected_pages = set(display_pages) | set(movie_pages)
            if profile in ("single90_display", *b.CAPACITY_PROFILES):
                parent_hooks.add((0xe06124c8, "long90_init_entry", "4046c2f559fd6d1c"))
                parent_hooks.add((0xe03d550c, "long90_sample_entry", "2de9fc4799460700"))
                expected_pages.update((0xe0612000, 0xe03d5000))
            if profile == b.UHD_LONG:
                parent_hooks.update(((0xe0611e38, "uhd_header_request", "aff2a41308220e20"),
                                     (0xe03a4350, "uhd_header_fill", "8698b0f5800f03d2"),
                                     (0xe060f648, "uhd_header_write", "0890686ab0f5800f")))
                expected_pages.update((0xe0611000, 0xe03a4000, 0xe060f000))
            require(len(hooks) == len(set(hooks)) and parent_hooks == set(hooks)
                    and set(pages) == expected_pages,
                    "combined profile missing a parent hook or using an unexpected page")
            self.passed.append("combined recording, playback and display pages checked against both parents")
        mapping = {}
        for i, va in enumerate(pages):
            pa = shadow if not i else s["other_pages"]+(i-1)*4096
            mapping[va] = pa
            expect = bytearray(data[va-BASE:va-BASE+4096])
            for site, name, _ in hooks:
                if site & ~4095 == va:
                    struct.pack_into("<II", expect, site-va, 0xf000f8df, s[name]|1)
            if profile in b.PLAY35_PROFILES and va == 0xe08e1000:
                # Independently matched to the successful full-ROM movie-reader experiment.
                expect[0xbfc:0xc00] = bytes.fromhex("4ff2dc50")
                require(sha(expect) == "06dcd4a35ede4891e69e480e2266dcebe9bf6346504a8d1f4209140a79831ddf",
                        "unexpected 35-minute playback page")
            if profile in b.DUAL_RATE_PROFILES and va == 0xe08e1000:
                # The 25p arithmetic hook above returns to Canon's original
                # comparison. The 29.97p path uses the existing 107,892 literal.
                expect[0xbfc:0xc00] = bytes.fromhex("dff8a002")
            require(m.mem_read(pa,4096)==expect, f"unexpected shadow diff on {va:#x}")
        self.passed.append("all shadow pages match the expected bytes for this profile")
        if profile == "single35_display" or profile in b.RATE_PROFILES:
            require(len(set(mapping.values())) == len(pages) and
                    s["_resident_start"] <= shadow <= s["_resident_data_end"] - 4096 and
                    all(s["_bss_start"] <= p <= s["_bss_objects_end"] - 4096
                        for p in mapping.values() if p != shadow),
                    "combined page copies overlap or extend into the reserved stacks")
            self.passed.append("all combined page copies lie in distinct linked pages below the stacks")
        # Check the entire changed 16 MiB L1 span, including non-target L2 pages.
        for i in range(4096):
            p = self.word(root+4*i)
            if not 0xe00 <= i < 0xe10:
                require(p == self.word(stock+4*i), "unrelated L1 descriptor changed")
            elif not any(v>>20 == i for v in mapping):
                require(p == ((i<<20)|0x1d406), "unrelated section remapped")
            else:
                table = p & ~1023
                require(p & 1023 == 1 and children <= table < children+10*1024, "L2 owner")
                for j in range(256):
                    v = (i<<20)+(j<<12)
                    pd = self.word(table+4*j)
                    require(pd & ~4095 == mapping.get(v,v) and pd & 3 == 2, "unexpected L2 mapping")
        require(self.run(s["feature_pages_match"], 0)==1, "physical verification")
        require(self.run(s["feature_pages_match"], 1)==0, "unmapped virtual view accepted")
        for v, p in mapping.items():
            require(m.mem_read(v,4096) == data[v-BASE:v-BASE+4096], "source ROM modified")
            # Materialize the checked view. This does not switch TTBRs or emulate two cores.
            m.mem_write(v, bytes(m.mem_read(p,4096)))
        m.ctl_flush_tb()
        require(self.run(s["feature_pages_match"], 1)==1, "virtual verification")
        self.passed.append("private L1/L2 mappings, physical checksum and simulated virtual view")
        self.set(GUI+0xf9c, 0)
        require(self.run(0xe07700c6)==1799000, "normal duration")
        self.set(GUI+0xf9c, 1)
        require(self.run(0xe07700c6)==449000, "HFR duration")
        self.set(GUI+0xf9c, 0)
        self.passed.append("executed Canon normal and HFR duration getters")

    def peer(self):
        # Synthetic secondary result, no real control-register switch.
        s = self.s
        checksum = self.word(s["feature_reference_checksums"])
        self.set(s["reference_checksum"],checksum)
        self.set(s["decision"],1)
        self.set(s["cores"]+32,7,0,0xdffc0000,s["private_root"],7,checksum^1,1,0)
        self.run(s["root_peer_check"],0,s["hold"])
        require(self.word(s["peer_verified"])==0,"bad peer checksum accepted")
        self.passed.append("synthetic peer checksum mismatch reaches hold")
        self.set(s["cores"]+52,checksum)
        with self.returns({0xe0168bc8:11,0xe03dadea:22}) as calls:
            value = self.run(0xe0100c54,0,0xe0100c5c)
        require(self.word(s["peer_verified"])==1 and calls==[0xe0168bc8,0xe03dadea]
                and value==22 and self.m.reg_read(LR)==0xe0100c5d,"peer replay or continuation")
        self.passed.append("synthetic valid peer releases stock calls in order")

    def transition(self, state, caller):
        m = self.m
        m.reg_write(R[4], 0x55773311)
        self.run(0xe07c6fbc, state, 0xe07c6fc4, caller)
        require(self.word(SP-8)==0x55773311 and self.word(SP-4)==caller, "setter save")
        require([m.reg_read(R[i]) for i in (0,1,3,4)] == [state,3,state,state], "setter replay")
        self.set(STATE,state)  # remaining Canon setter is outside this replay

    def take(self, item=0x6d, caller=CONFIRM, press=PRESS, window=0x56000):
        self.transition(0, 0xe0b10901)
        self.set(WINDOW, window)
        self.set(CACHE_Y, int(item==0x6d))
        self.set(CACHE_RGB, int(item==0x6e))
        self.transition(1,press)
        self.transition(2,START)
        self.transition(3,caller)

    def notify(self, t, src=0x57000):
        m = self.m
        self.set(CLOCK, ~t)
        m.reg_write(R[6],src)
        self.run(0xe07d2908, GUI, 0xe07d2910)
        require([m.reg_read(R[i]) for i in (0,1,2,3,6)] == [GUI,src,24,0x180c,src], "property replay")
        if src:
            payload = words(t,2,3,4,5,6)
            m.mem_write(src,payload)
            self.run(0xe07d2910,GUI,0xe07d1936)
            require(m.mem_read(GUI+0x180c,24)==payload,"Canon descriptor copy")

    def gate(self, expected, label, item=0x6d, layout=1, mode=None):
        m = self.m
        self.set(GUI+0x520, item-0x6d if mode is None else mode)
        m.reg_write(R[4],layout)
        m.reg_write(R[5],item)
        start = 0xe077a290 if item==0x6d else 0xe077a2a6
        target = 0xe077a2a0 if expected else 0xe077a2b2
        other = 0xe077a2b2 if expected else 0xe077a2a0
        hook = m.hook_add(uc.UC_HOOK_CODE,lambda cpu,*_: cpu.emu_stop(),begin=other,end=other)
        try:
            self.run(start, item, target)
        except ValueError as exc:
            raise ValueError(label+": "+str(exc)) from exc
        finally:
            m.hook_del(hook)
        require(m.reg_read(R[4])==layout and m.reg_read(R[5])==item,"gate registers")
        self.passed.append(label)

    def histogram(self, enabled, native_layout=False):
        self.set(STATE,0)
        self.gate(True,"idle reaches image mute check")
        self.take()
        self.gate(False,"recording with no event")
        self.notify(10000)
        self.gate(False,"single event")
        self.notify(50000)
        self.gate(enabled,"Y after two notifications" if enabled else "stock REC hide")
        self.counter(enabled,0)
        if not enabled:
            return
        self.gate(False,"cannot switch to a different preselection",0x6e)
        self.gate(False,"INFO off",layout=0)
        self.gate(False,"Canon type mismatch",mode=1)
        for addr, value, label in [(0x21eb4,2 if native_layout else 1,"blocked transition"),(WINDOW,0x56004,"changed window"),
                                   (GUI+0xf9c,1,"HFR"),(GUI+0xf9c,2,"unknown mode"),
                                   (GUI+0x90,2,"RAW+MP4"),(GUI+0xf28,3,"CRM container"),
                                   (GUI+0xf28,5,"alternate RAW container"),(GUI+0xf14,10,"other size"),
                                   (GUI+0xf24,7,"other GOP"),(GUI+0xf18,0,"unknown frame rate"),
                                   (GUI+0xf2c,1,"IPB light"),
                                   (GUI+0x1f8,0,"other parameter bank"),(0x9050,1,"Anytime"),
                                   (GUI+0x1dfc,1,"timelapse")]:
            prior=self.word(addr)
            self.set(0x9114,1)
            self.set(addr,value)
            self.gate(False,label)
            self.set(addr,prior)
        self.set(CLOCK,~300001)
        self.gate(False,"stale notifications")
        self.notify(400000)
        self.gate(False,"first event after a gap")
        self.notify(420000)
        self.gate(True,"recover after second event")
        self.notify(450000,0)
        self.gate(False,"null source")
        self.take(0x6e)
        self.gate(False,"no carryover across takes",0x6e)
        self.notify(0xfffff000)
        self.notify(32000)
        self.gate(True,"RGB across timer wrap",0x6e)
        self.counter(True,1)
        self.transition(5,0xe0b0b5bf)
        self.gate(False,"stop restores stock hide",0x6e)
        for label,options in [("not selected",dict(item=0)),("invalid window",dict(window=1)),
                              ("streaming",dict(caller=0xe0b0c2b5)),("other press",dict(press=0xe0b0b731))]:
            self.take(**options)
            self.notify(10000)
            self.notify(30000)
            self.gate(False,label)

    def counter(self, enabled, rgb):
        # Execute the Canon notification handler, component dispatch table,
        # real type/recording/mute getters and stock update-counter increment.
        self.set(GUI+0x520,rgb)
        self.set(0x229f4,0)
        self.set(0x22a0c,1)
        for mute,layout in ((0,1),(1,1),(0,0)):
            self.set(0x173694,8 * layout)
            self.set(GUI+0x183c,mute)
            self.set(0x222a8,17)
            self.update_histogram()
            require(self.word(0x222a8)==17+int(enabled and not mute and layout),
                    f"Canon counter: RGB={rgb}, mute={mute}, layout={layout}")
            self.passed.append(f"Canon update counter: RGB={rgb}, mute={mute}, layout={layout}")
        self.set(GUI+0x183c,0)

    @contextmanager
    def display_services(self):
        with self.returns({0xe0778674:0,0xe0b0ebaa:0,0xe0b0e212:0,0xe092029e:0}):
            yield

    def update_histogram(self):
        with self.display_services():
            self.run(0xe05ff788,0,0xe05ff2c4)

    def layout_probe(self, native_layout):
        # Execute the actual movie eligibility writer and INFO mask consumers.
        # The build's RAM reservation must not overlap the synthetic INFO table.
        require(self.s["_resident_start"] > 0x173700, "INFO table overlap")
        for va,digest in b.LAYOUT_PAGES.items():
            require(sha(self.data[va-BASE:va-BASE+4096])==digest,"layout replay page mismatch")
        self.set(GUI+0xea0,2)
        self.set(GUI+0x128c,1,0)
        self.set(0x229f4,0)
        self.set(0x173694,8)
        def layout(expected):
            self.m.reg_write(R[4],0x229f4)
            self.run(0xe0a69ec6,0,0xe0a69ecc)
            require(self.word(0x22a0c)==expected and self.run(0xe0a6a018,8)==expected,
                    f"INFO mask in state {self.word(STATE)}, expected {expected}")
        for rgb in (0,1):
            self.transition(0,0xe0b10901)
            self.set(WINDOW,0x56000)
            self.set(CACHE_Y,1-rgb)
            self.set(CACHE_RGB,rgb)
            self.set(GUI+0x520,rgb)
            layout(1)
            self.set(0x222a8,17)
            self.run(0xe0b0b7c0,0,0xe0b0b7ca)
            require(self.word(0x21eb4)==1 and self.word(0x222a8)==0,"REC reset")
            self.transition(1,PRESS)
            layout(1)
            self.transition(2,START)
            layout(int(native_layout))
            self.transition(3,CONFIRM)
            layout(int(native_layout))
            self.run(0xe0600ea4,0,0xe0600ec6)
            require(self.word(0x21eb4)==1, "stock refresh cleared hold in REC")
            for t in (10000,50000):
                self.notify(t)
                self.update_histogram()
                require(self.word(0x222a8)==int(native_layout and t==50000),"native notification count")
            require(self.word(0x21eb4)==1,"global hold changed")
            # Run both real renderers through their count/eligibility conjunction.
            # Stop before consuming any synthetic channel address.
            for kind,start,stop,frame in ((0,0xe06299c0,0xe0629a00,96),(1,0xe06296e8,0xe062972c,112)):
                m = self.m
                for reg,val in ((R[0],0x56000),(R[1],1),(STACK,SP),(LR,EXIT|1)):
                    m.reg_write(reg,val)
                with self.display_services(), self.returns({0xe06282ee:0}):
                    m.ctl_flush_tb()
                    m.emu_start(start|1,stop,count=10000)
                require(m.reg_read(PC)==stop and m.reg_read(STACK)==SP-frame
                        and m.reg_read(R[4])==int(native_layout and kind==rgb),"renderer eligibility")
            self.passed.append(f"REC reset, real INFO recompute, property counter, Y/RGB render predicates, RGB={rgb}")
            self.set(0x173694,0)
            self.update_histogram()
            self.set(0x173694,8)
            self.set(GUI+0x183c,1)
            self.update_histogram()
            self.set(GUI+0x183c,0)
            self.set(CLOCK,~301000)
            self.update_histogram()
            require(self.word(0x222a8)==int(native_layout),"INFO off, mute or stale advanced counter")
            self.passed.append("INFO off, mute and stale blocked with hold=1")
            self.set(GUI+0x1b9c,1)
            layout(0)
            self.set(GUI+0x1b9c,0)
            self.set(GUI+0x128c,0)
            layout(0)
            self.set(GUI+0x128c,1)
            self.set(GUI+0xf9c,1)
            layout(0)
            self.set(GUI+0xf9c,0)
            self.transition(5,0xe0b0b5bf)
            layout(0)
            self.transition(0,0xe0b10901)
            self.run(0xe0600ea4,0,0xe0600ec6)
            require(not self.word(0x21eb4), "idle did not release hold")
            layout(1)
            self.passed.append("Canon preconditions, HFR, state 5 and idle recovery")
        self.take(item=0)
        layout(0)
        self.take(window=1)
        layout(0)
        self.passed.append("unselected and invalid windows remain unavailable")

    def live_histogram(self, profile):
        require(not set(self.s).intersection({
            "observation_ms", "deadline_ms", "failure_ms",
            "received", "paired", "at_gate", "at_counter", "substituted"}), "unexpected diagnostic timer")
        if profile not in b.SINGLE_FILE_PROFILES:
            hooks, pages = b.plan(profile, self.data)
            reference, _ = b.plan("hist2", self.data)
            extra = [b.LEVEL] if profile == "hist_level" else []
            require(hooks == [h for h in reference if h != b.STOP] + extra
                    and len(hooks)==6+len(extra) and b.STOP not in hooks and b.SPLIT not in hooks,
                    "live histogram hook set")
            require(not set(self.s).intersection({"probe_duration", "stop_entry", "split_entry", "split_requested"}),
                    "unexpected writer or timing symbols in display-only image")
            for site in (b.STOP[0],b.SPLIT[0],b.LIMIT):
                va = site & ~4095
                require(va not in pages and self.m.mem_read(va,4096)==self.data[va-BASE:va-BASE+4096],
                        "timing or writer page changed")
            self.passed.append("live display without STOP, no timing or writer symbols, stock ROM pages")
        self.set(0x21eb4,1)
        self.set(0x173694,8)
        # Independent snapshots around every diagnostic deadline, then manual
        # stop + re-arm. Use only real property callbacks to advance the count.
        deadline = 35000 if profile in b.DIAGNOSTIC_PROFILES else 1799000
        display_times = (6000,*range(12000,36001,2000),36100,40000,60000)
        if profile == b.EARLY_WRITER_DIAGNOSTIC:
            deadline, display_times = 6000, (2000, 4000)
        for item in (0x6d,0x6e):
            self.take(item=item)
            self.set(GUI+0x520,item-0x6d)
            self.m.reg_write(R[4],0x229f4)
            self.run(0xe0a69ec6,0,0xe0a69ecc)
            self.set(0x222a8,0)
            for n,ms in enumerate(display_times,1):
                if ms >= deadline:
                    break
                self.notify(ms*1000-40000)
                self.notify(ms*1000)
                self.update_histogram()
                self.timing_event(ms,False)
                require(self.word(0x222a8)==n and self.word(0x21eb4)==1,"live counter or hold")
            self.timing_event(deadline-1,False)
            self.timing_event(deadline,True)
            self.transition(5,0xe0b0b5bf)
            self.gate(False,"stop restores stock display predicate",item=item)
            self.transition(0,0xe0b10901)
            self.passed.append(f"item {item:#x}: histogram updates until the writerless take stops at {deadline} ms")
        self.set(0x21eb4,0)

    def level(self, enabled, observe_writer=None, checkpoints=(), stop_ms=0):
        """Exercise the native request, angle packing and rendering for both live builds."""
        m = self.m
        for va,digest in b.LEVEL_PAGES.items():
            require(sha(self.data[va-BASE:va-BASE+4096])==digest,"level replay page mismatch")
        require(self.data[0xb0bf22:0xb0bf24] == b"\x02\x20" and
                b.rom.thumb_bl_target(self.data, START-5-BASE)==0xe07c6fbc, "state 2 call site")
        self.transition(0,0xe0b10901)
        self.set(0x10684,0x70000)
        self.set(0x70018,1)
        self.set(0x16ad4,0x51000)
        self.set(0x22e28,0x54000)
        self.set(0x229f4,0)
        self.set(0x171d8,1)
        self.set(0x47bc,0x60000)  # synthetic LIS property handle
        self.set(0x22a20,0)  # initial GUI subscription state for this take
        self.set(0x47e8,0)   # matching LIS client count
        self.set(0x47dc,1)
        self.set(0x50000+0xd8,1)
        self.set(0x50000+0x78,720,480,0,0,720,480)
        self.set(GUI+0x520,0)
        self.set(WINDOW,0x56000)
        self.set(CACHE_Y,1)
        self.set(CACHE_RGB,0)
        requests, packets = [], []
        def service(cpu,addr,size,user):
            a,c,d,e = [cpu.reg_read(i) for i in R[:4]]
            if addr==0xe0726bcc:  # ARM veneer to a RAM integer division helper
                q,rem = divmod(a,c)
                cpu.reg_write(R[0],q)
                cpu.reg_write(R[1],rem)
            elif addr==0xe09b5036:  # supply the two physical sensor readings
                self.set(a,0)
                self.set(c,0)
                self.set(d,roll)
                self.set(e,pitch)
            else:
                require(d==6,"level property size")
                (requests if addr==0xe07f2098 else packets).append((a,bytes(cpu.mem_read(c,d))))
                cpu.reg_write(R[0],0)
            cpu.reg_write(PC,cpu.reg_read(LR))

        def layout(permit, selected=True, hist=True):
            mask = 16*selected + 8*hist
            self.set(0x173694,mask)
            self.m.reg_write(R[4],0x229f4)
            self.run(0xe0a69ec6,0,0xe0a69efc)
            wanted = int(permit and selected)
            require(self.word(0x22a10)==permit and self.run(0xe0a6a018,16)==wanted,
                    f"level permission in state {self.word(STATE)}, mask {mask}")
            was = self.word(0x22a20)
            self.m.reg_write(R[5],0x229f4)
            requests.clear()
            with self.returns({0xe080a2d4:0,0xe07f70bc:0}):
                self.run(0xe0a69f9a,0,0xe0a69fca)
                require(self.word(0x22a20)==wanted and len(requests)==int(was!=wanted),
                        "level request transition")
                if requests:
                    prop,payload = requests[0]
                    require(prop==0x80030039 and payload[0]==1-wanted,"level request polarity")
                    m.mem_write(0x58000,payload)
                    m.reg_write(R[1],0x58000)
                    self.run(0xe0c8aa8c,prop)
            require(self.word(0x47e8)==wanted and self.word(0x47dc)==1-wanted,
                    "LIS level request count or disable flag")

        def render(x,y,visible,refresh=True):
            nonlocal roll,pitch
            roll,pitch = x,y
            packets.clear()
            with self.returns({0xe080a2d4:0}):
                self.run(0xe0c8aada)
            if self.word(0x47e8):
                require(packets==[(0x60000,struct.pack(">BBHH",2,0,x*50,y*50))],"LIS angles")
                # Bridge just the event queue. Let the real GUI dispatch and
                # six-byte copy paths choose the destination and cache format.
                self.set(0x58000,0x80030039,0x58100,6)
                m.mem_write(0x58100,packets[0][1])
                self.run(0xe07d0630,0x58000)
                require(m.mem_read(GUI+0x1d24,6)==packets[0][1],"level property dispatch")
            else:
                require(not packets,"disabled LIS published angles")
            m.reg_write(R[1],0)
            with self.returns({0xe07c33d6:0,0xe07ca132:0,0xe07ca42c:0,0xe07c8328:0}) as calls:
                self.run(0xe06024ce,0x50000)
            require(self.word(0x22e3c)==visible and calls.count(0xe07c8328)==int(refresh),
                    "level visibility or redraw")
            if visible:
                require((self.word(0x22e34),self.word(0x22e38))==(x*50,y*50),"angle cache")
            return calls

        roll = pitch = 0
        handles = [m.hook_add(uc.UC_HOOK_CODE,service,begin=a,end=a) for a in
                   (0xe07f2098,0xe07f24c0,0xe09b5036,0xe0726bcc)]
        try:
            layout(1)
            render(0,0,True)
            self.transition(1,PRESS)
            layout(1)
            for state,caller in ((2,START),(3,CONFIRM)):
                self.transition(state,caller)
                layout(enabled)
                require(self.run(0xe0a6a018,8)==1,"lost histogram while enabling level")
            self.passed.append("level permission, INFO selection and LIS subscription through states 0/1/2/3")
            if enabled:
                require(0xe07ca42c in render(10,0,True),"roll update")
                require(0xe07ca132 in render(10,6,True),"pitch update")
                require(not render(10,6,True,False),"stationary level redrew")
                render(710,714,True)
                render(0,0,True)
                self.passed.append("Canon LIS angle packing, independent roll and pitch updates, stationary and return")
                self.notify(10000)
                self.notify(50000)
                self.set(0x222a8,0)
                self.update_histogram()
                require(self.word(0x222a8)==1,"combined histogram update")
                layout(1,False)
                render(10,6,False)
                layout(1)
                render(10,6,True)
                self.passed.append("histogram updates with level, INFO off unsubscribes, INFO on resumes")
                if observe_writer is not None:
                    require(checkpoints and 0 < stop_ms <= checkpoints[-1], "invalid combined take checkpoints")
                    for i, ms in enumerate(checkpoints, 1):
                        observe_writer(ms)
                        self.notify(ms * 1000 - 40000)
                        self.notify(ms * 1000)
                        before = self.word(0x222a8)
                        self.update_histogram()
                        require(self.word(0x222a8) == before + 1, f"lost live histogram at {ms} ms")
                        render(2*i, 2*i+2, True)
                        self.timing_event(ms, ms >= stop_ms)
                    self.passed.append("one take: native histogram and both level axes update through "
                                       f"the recording deadline at {stop_ms} ms")
                for addr,value,label in ((0x70018,2,"other output"),(0x8fb4,1,"Canon exclusion"),
                                         (0x22e28,0x54004,"replaced dialog"),(GUI+0xf9c,1,"HFR"),
                                         (GUI+0x90,2,"dual recording"),(GUI+0x1dfc,1,"timelapse"),
                                         (GUI+0xf14,10,"other size"),(GUI+0xf28,3,"CRM")):
                    prior = self.word(addr)
                    self.set(addr,value)
                    layout(0)
                    self.set(addr,prior)
                    layout(1)
                    self.passed.append("level stays disabled for "+label)
                self.set(0x70018,16)
                layout(1)
                self.set(0x70018,1)
                for addr,value in ((0x8f40,0xc049),(0x9158,1),(0x50078,0),(0x500d8,16)):
                    prior = self.word(addr)
                    self.set(addr,value)
                    render(10,6,False)
                    self.set(addr,prior)
                    render(10,6,True)
                self.passed.append("second display type and native dialog, screen and visible-area exclusions")
            else:
                render(10,6,False)
                self.passed.append("hist_live control drops LIS subscription and hides native level in REC")
            self.transition(5,0xe0b0b5bf)
            layout(0)
            self.transition(0,0xe0b10901)
            layout(1)
            render(0,0,True)
            self.passed.append("level stop and return to idle")
            if enabled:
                self.take(item=0)
                layout(1,hist=False)
                render(8,4,True)
                require(not self.run(0xe0a6a018,8),"level forced histogram")
                self.passed.append("level-only page works without a histogram")
                for name,addr,value in (("hidden",0x22e3c,0),("unsubscribed",0x22a20,0),
                                        ("null",0x22e28,0),("odd",0x22e28,1)):
                    prior = self.word(addr)
                    self.set(addr,value)
                    self.take()
                    self.set(addr,prior)
                    layout(0)
                    self.transition(0,0xe0b10901)
                    layout(1)
                    self.passed.append("no level arming when "+name+" at REC press")
                for phase,other in ((1,0xe0b0b735),(2,0xe0b0c5fb),(3,0xe0b0c2b5)):
                    for state,caller in enumerate((PRESS,START,CONFIRM),1):
                        self.transition(state,other if phase==state else caller)
                    layout(0)
                    self.transition(0,0xe0b10901)
                    layout(1)
                    self.passed.append(f"level rejects alternate state {phase} caller")
        finally:
            for h in handles:
                m.hook_del(h)
        self.transition(0,0xe0b10901)

    def diagnostic_times(self):
        for target in range(12000,36001,2000):
            self.take(item=0 if target==14000 else 0x6d,
                      caller=0xe0b0c2b5 if target==12000 else CONFIRM,
                      window=1 if target==16000 else 0x56000)
            self.set(0x21eb4,int(target!=34000))
            self.set(0x22a0c,int(target!=20000))
            self.set(0x222a8,0)
            self.set(GUI+0x520,0)
            if target>=22000:
                self.notify(10000)
            if target>=24000:
                self.notify(50000)
            if target>=26000:
                if target==26000:
                    self.set(CLOCK,~400000)
                self.gate(target!=26000,"diagnostic display decision")
            if target>=30000:
                self.update_histogram()
                require(self.word(0x222a8)==1,"diagnostic counter")
                if target==30000:
                    self.set(0x222a8,0)
                if target==32000:
                    self.set(CACHE_Y,0)
            for ms in (5999,6100,target-1,target+100):
                self.timing_event(ms,ms>=target)
                if ms==5999:
                    require(self.word(self.s["deadline_ms"])==0,"premature deadline")
                if ms==6100:
                    require(self.word(self.s["deadline_ms"])==target,f"diagnostic target {target}")
                    self.set(CACHE_Y,0)
                    self.set(0x222a8,0)
            self.timing_event(target+100,False,skip=15)
            self.timing_event(target+100,False,hfr=1)
            self.timing_event(target+100,False,container=3)
            self.timing_event(target+100,False,state=5)
            self.passed.append(f"diagnostic deadline {target} with fallback and exclusions")
        self.transition(0,0xe0b10901)
        self.set(0x21eb4,0)

    def timing_event(self, ms, expect, *, hfr=0, state=3, skip=0, container=1):
        m = self.m
        self.set(STATE,state)
        self.set(GUI+0xf9c,hfr)
        self.set(GUI+0xf28,container)
        self.set(0x2342c,skip)
        self.set(0x22a60,0)
        m.reg_write(R[4],ms)
        target,other = (0xe0b0bd8a,0xe0b0bd7e) if expect else (0xe0b0bd7e,0xe0b0bd8a)
        hook=m.hook_add(uc.UC_HOOK_CODE,lambda cpu,*_:cpu.emu_stop(),begin=other,end=other)
        try:
            with self.returns({0xe080a2d4:0}):
                self.run(0xe0b0bd68,0,target)
        finally:
            m.hook_del(hook)
        require(self.word(0x22a60)==(7 if expect else 0) and m.reg_read(R[4])==ms,
                "duration warning or elapsed counter")

    def duration(self, enabled):
        def case(ms, expect, *, hfr=0, state=3, skip=0, container=1):
            self.timing_event(ms,expect,hfr=hfr,state=state,skip=skip,container=container)
            self.passed.append(f"duration {ms}, HFR={hfr}, state={state}, skip={skip}, container={container}")
        case(29999,False)
        case(30000,enabled)
        case(30100,enabled)
        case(30000,False,skip=15)
        case(30000,False,state=5)
        case(30000,False,container=3)
        case(30000,False,hfr=1)
        case(449000,True,hfr=1)
        case(1799000,True,container=3)
        case(1799000,True)

    def playback_limits(self, limit_2997, limit_25=45000, limit_5994=107892, all_rates=False):
        """Exercise Canon's complete movie-info check on the prepared image."""
        info, player = 0xb0000, 0xb1000
        self.m.mem_write(info, bytes(0x200))
        self.m.mem_write(player, bytes(0x1000))
        self.set(0xa030, player)
        self.set(info, 1920, 1080)
        self.m.mem_write(info + 0x14, b"avc1")
        self.m.mem_write(info + 0x1c, struct.pack("<IHH", 48000, 16, 2))
        log = 0xe080a2d4
        with self.returns({log: 0}) as calls:
            for rate, limit in ((23, 216000 if all_rates else 43156), (24, 216000 if all_rates else 43200),
                                (25, limit_25), (29, limit_2997), (50, 216000 if all_rates else 90000),
                                (59, limit_5994)):
                self.set(info + 0x168, rate)
                for frames in (limit - 1, limit, limit + 1):
                    self.set(info + 0x10, frames)
                    calls.clear()
                    result = self.run(0xe08e1fae, info)
                    require(result == int(frames > limit) and bool(calls) == (frames > limit),
                            f"movie-info rate {rate}, {frames} frames, result {result}")
                self.passed.append(f"movie-info rate {rate}: maximum {limit} frames and adjacent counts")
            if limit_5994 > 107892:
                for rate in ((23,24,25,29,50,59) if all_rates else (25,29,59)):
                    self.set(info + 0x168, rate)
                    self.set(info + 0x10, 0xffffffff)
                    require(self.run(0xe08e1fae, info) == 1,
                            f"unrepresentable {rate} fps movie duration accepted")
                self.set(info + 0x168, 59)
                self.set(info + 0x10, limit_5994)
                self.set(info + 0x1c, 44100)
                require(self.run(0xe08e1fae, info) == 1, "unsupported audio at 59.94p")
                self.set(info + 0x1c, 48000)
                for value in (1, 1000, 216000):
                    self.m.reg_write(R[1], value)
                    require(self.run(0xe08e1b9a, 60) == 3, "unexpected integer 60 fps playback")
                self.passed.append("all extended rates keep unsigned duration bounds, 59.94p keeps "
                                   "the native audio check and integer 60 fps stays unsupported")
            if limit_25 > 90000:
                self.set(info + 0x168, 25)
                for frames in (89975, 90000, 90001, 97500):
                    self.set(info + 0x10, frames)
                    calls.clear()
                    require(self.run(0xe08e1fae, info) == 0 and not calls,
                            f"25p movie-info rejected {frames} frames before the new limit")
                self.passed.append("25p playback accepts 59:59, 60:00, one frame later and the 65:00 target")
            if limit_25 == 135050:
                for frames in (107999, 108000, 108001, 131071, 131072, 135000):
                    self.set(info + 0x10, frames)
                    calls.clear()
                    require(self.run(0xe08e1fae, info) == 0 and not calls,
                            f"25p movie-info rejected {frames} frames within the 90-minute limit")
                self.passed.append("25p playback crosses 108,000 and 131,072 frames and accepts 90:00")
            self.set(info + 0x168, 29)
            self.set(info + 0x10, limit_2997)
            self.set(info + 0x1c, 44100)
            calls.clear()
            require(self.run(0xe08e1fae, info) == 1 and calls,
                    "movie-info accepted unsupported audio at the playback limit")
            self.passed.append("movie-info retains the 48 kHz audio check at the 29.97p frame limit")
            if limit_25 != 45000:
                # These integer rates reach the shared duration calculation directly,
                # though this FHD descriptor does not pass their upstream format check.
                for rate, limit in ((20, 36000), (30, 54000)):
                    for frames in (limit, limit + 1):
                        self.m.reg_write(R[1], frames)
                        require(self.run(0xe08e1b9a, rate) == (0 if frames == limit else 3),
                                f"unexpected frame-count decision at {rate} fps, {frames} frames")
                self.m.reg_write(R[1], 1000)
                require(self.run(0xe08e1b9a, 21) == 3, "unsupported playback rate accepted")
                self.passed.append("20 and 30 fps retain stock limits; unknown frame rate rejected")
                self.set(info + 0x168, 25)
                self.set(info + 0x10, limit_25)
                require(self.run(0xe08e1fae, info) == 1, "unsupported 25p audio accepted")
                self.passed.append("movie-info retains the 48 kHz audio check at the 25p frame limit")

    def filebreak(self, profile):
        enabled = profile in b.SPLIT_PROFILES
        exfat = profile=="split_exfat"
        m = self.m
        ctx, writer, priv, limit = 0x70000, 0x80000, 0x90000, 1<<28
        self.set(writer+0x20,priv)
        self.set(priv+0x94,1)
        self.set(STATE,3)
        def case(label, expected=False, *, used=limit+1, high=0xffffffff, low=0xffffffff,
                 mode=0, tag=0, kind=1, reserve=0x1000000, ptr=writer):
            self.set(ctx+0x2208,used,used>>32)
            self.set(ctx+0x2238,low,high)
            self.set(ctx+0x2244,reserve)
            self.set(ctx+0x2374,mode)
            self.set(ctx+0x2394,tag)
            self.set(ctx+0x24d0,ptr)
            self.set(writer,kind)
            stock = m.mem_read(ctx,0x2500)
            for i,val in ((4,ctx+0x2000),(5,ctx),(6,0),(8,1)):
                m.reg_write(R[i],val)
            target,other = (0xe036face,0xe036fb7c) if expected else (0xe036fb7c,0xe036face)
            hook=m.hook_add(uc.UC_HOOK_CODE,lambda cpu,*_:cpu.emu_stop(),begin=other,end=other)
            try:
                self.run(0xe036fa8c,0,target)
            except ValueError as exc:
                raise ValueError(label+": "+str(exc)) from exc
            finally:
                m.hook_del(hook)
            require(m.mem_read(ctx,0x2500)==stock and self.word(writer)==kind, "writer or context changed")
            require(m.reg_read(R[7])==used & 0xffffffff and m.reg_read(R[10])==reserve, "split replay")
            self.passed.append("FileBreak: "+label)
        case("original FAT32 boundary",True,used=0xffffffff-0x1000000+1,high=0)
        case("stock 32-bit threshold",high=0)
        case("unknown ceiling",low=0xfffffffe)
        case("at 256 MiB",used=limit)
        case("below 256 MiB",used=limit-1)
        case("no unsolicited continuation",tag=1)
        case("timelapse scene",mode=2)
        case("CRM scene",mode=12)
        case("existing ClipBreak",tag=2)
        case("existing type 3",tag=3)
        case("CRX writer",kind=2)
        case("missing writer",ptr=0)
        case("late first call",used=0x14000000)
        case("nonzero upper bytes",used=(1<<32)+limit+1)
        case("unexpected reserve",reserve=limit)
        self.set(GUI+0x90,2)
        case("dual recording")
        self.set(GUI+0x90,0)
        self.set(STATE,5)
        case("stopping")
        self.set(STATE,3)
        if exfat:
            for address,value,label in (
                (GUI+0xf18,5994,"unqualified frame rate"),
                (writer+0x20,0,"no MP4 object"), (writer+0x20,priv+1,"unaligned MP4 object"),
                (priv+0x94,0,"FAT32 with unexpected ceiling"), (priv+0x94,2,"unknown volume"),
                (priv+0x6c0,1,"FileBreak already armed"), (priv+0x6c4,1,"other break pending"),
                (priv+0x6c8,1,"type 3 pending")):
                old = self.word(address)
                self.set(address,value)
                case(label)
                self.set(address,old)
        case("256 MiB plus 1 byte",enabled)
        if enabled:
            # Logging, next eligible position and parity mode are synthetic.
            # Execute the original FB Point calculation, then stop before I/O.
            self.set(ctx+0x224c,10)
            self.set(ctx+0x2278,3)
            self.set(ctx+0x2340,0xfffffff0,1)
            with self.returns({0xe080a2d4:0,0xe0388f9e:20,0xe038c8e0:0}):
                self.run(0xe036face,0,0xe036faec)
            require(self.word(ctx+0x2394)&255==1 and self.word(ctx+0x2210)==20
                    and self.word(ctx+0x2348)==7 and self.word(ctx+0x234c)==2,
                    "Canon FB Point computation")
            require(self.word(ctx+0x2238)==self.word(ctx+0x223c)==0xffffffff,"changed real limit")
            self.passed.append("Canon FileBreak type 1 and 64-bit FB Point calculation with stubbed position")
        case("active request continues",enabled,used=limit+4096,tag=1,reserve=0x234567)
        if enabled:
            self.dispatch_break(ctx,writer,priv,exfat)
            if exfat:
                case("consumed token cannot extend a later type 1",tag=1)
        case("reset in next file",used=0)
        case("no second request")

    def dispatch_break(self, ctx, writer, priv, exfat):
        m = self.m
        handle, first, done = 0x12345678, 0xe036f187, 0xe036f029
        self.set(ctx+0x270,0,handle)
        self.set(ctx+0x1218,self.word(ctx+0x2208),0)
        self.set(ctx+0x224c,20)
        def flags():
            return tuple(self.word(priv+i) for i in (0x6c0,0x6c4,0x6c8))
        def check_setter(label, tag=1, *, volume=1, token=ctx, cb1=first, cb2=done,
                         pos=20, caller=0xe038882b):
            # Isolate the native setter from asynchronous completion.
            snapshot = bytes(m.mem_read(priv,0xc30))
            self.set(priv+0x94,volume)
            self.set(SP,cb1,cb2,token)
            for reg,val in ((1,handle),(2,pos),(3,tag)):
                m.reg_write(R[reg],val)
            require(self.run(0xe0614d50,writer,caller & ~1,caller)==0, label)
            require(flags()==(int(tag==1),int(tag!=1),int(tag==3)) and
                    self.word(priv+0x74c)==tag and self.word(priv+0x6ec)==pos and
                    self.word(priv+0x744)==handle and self.word(priv+0xbc4)==token and
                    self.word(priv+0xbbc)==cb1 and self.word(priv+0xbc0)==cb2, label)
            m.mem_write(priv,snapshot)
            self.passed.append("Stock MP4 setter retained: "+label)
        if exfat:
            check_setter("different MVR",token=ctx+4)
            check_setter("different caller",caller=EXIT|1)
            check_setter("different notification",cb1=done)
            check_setter("different completion",cb2=first)
            check_setter("different cut",pos=19)
            check_setter("FAT32",volume=0)
            check_setter("ClipBreak",2)
            check_setter("type 3",3)
        log, dcf, space, stop = 0xe080a2d4,0xe09715c4,0xe036f1e2,0xe036dde4
        for dcf_full,card_full in ((1,0),(0,1),(0,0)):
            with self.returns({log:0,dcf:dcf_full,space:card_full,stop:0}) as calls:
                self.run(0xe036f614,ctx)
            require(dcf in calls and (space in calls)==(not dcf_full),"native media checks")
            if dcf_full or card_full:
                require(calls.count(stop)==1 and flags()==(0,0,0) and not self.word(priv+0xbc4),
                        "full medium did not abort before MP4 dispatch")
                self.passed.append("Canon rejects before dispatch: "+("DCF full" if dcf_full else "card full"))
            else:
                require(stop not in calls and flags()==(int(not exfat),int(exfat),0),
                        "unexpected MP4 writer flags: "+str(flags()))
        require(self.word(priv+0x6ec)==20 and self.word(priv+0x744)==handle and
                self.word(priv+0x74c)==1 and self.word(priv+0xbbc)==first and
                self.word(priv+0xbc0)==done and self.word(priv+0xbc4)==ctx and
                self.word(ctx+0x2208)==self.word(ctx+0x220c)==0 and self.word(ctx+0x2394)==1,
                "native FileBreak handoff")
        self.passed.append("Native MVR to MP4: type 1, cut, handle, callbacks and byte reset")
        if exfat:
            armed = bytes(m.mem_read(priv,0xc30))
            self.set(priv+0x6c0,0,0,0)
            check_setter("token already consumed")
            m.mem_write(priv,armed)
        from r5_writer_replay import verify_writer
        verify_writer(self,writer,priv,exfat)

def release_sources():
    """Compute the build input set ourselves instead of trusting manifest paths."""
    names = (
        "r5_single_file.c", "r5_single_file.h", "r5_recording.h",
        "r5_uhd_trial.c", "r5_uhd_trial.h", "r5_crm_trial.c", "r5_crm_trial.h",
    )
    files = [*b.SRC.glob("*.*"), ROOT/"tools/r5_build.py", ROOT/"tools/r5_rom.py"]
    files.extend(ROOT / "src" / name for name in names)
    return {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in files}


def check_release(report, symbols, image, rom_digest):
    """Reject unrelated, diagnostic, stale or self-consistent but different builds."""
    require(report.get("profile") == b.UHD_LONG, "expected the combined v1 profile")
    require(len(image) == RELEASE_BYTES and sha(image) == RELEASE_SHA256,
            "image differs from the tested v1 binary")
    require(report.get("upstream") == b.PIN and report.get("rom_sha256") == rom_digest,
            "wrong build source")
    require(b.inspect_image(image) == report.get("image"), "image hash/format")
    canonical = json.dumps(symbols, sort_keys=True, separators=(",", ":")).encode("utf-8")
    require(sha(canonical) == SYMBOLS_SHA256, "symbol map differs from v1")
    require(report.get("source_sha256") == release_sources(), "missing or stale build inputs")


def verify(out, path):
    b.pinned()
    data = b.rom.read_dump(path)
    b.admit(data)
    report = json.loads((out/"build.json").read_text(encoding="utf-8"))
    symbols = json.loads((out/"symbols.json").read_text(encoding="utf-8"))
    binary = out / "AUTOEXEC.BIN"
    require(binary.is_file() and binary.stat().st_size == RELEASE_BYTES, "unexpected image size")
    image = binary.read_bytes()
    check_release(report, symbols, image, sha(data))
    profile = report["profile"]
    replay = Replay(data, image, symbols)
    replay.passed.extend(verify_entry(image, symbols, data))
    replay.prepare(profile)
    replay.peer()
    replay.duration(False)
    replay.histogram(True, True)
    replay.layout_probe(True)
    replay.live_histogram(profile)
    from r5_capacity_replay import verify_capacity
    from r5_single90_replay import writer_arena
    with writer_arena(replay):
        verify_capacity(replay, profile)
    replay.filebreak(profile)
    replay.playback_limits(224000, limit_25=216000, limit_5994=224000, all_rates=True)
    require(len(replay.passed) == 299, "incomplete v1 replay")
    require(binary.read_bytes() == image, "image changed during replay")
    results = dict(profile=profile, image_sha256=sha(image), hardware_tested=False,
                   emulator="Unicorn "+uc.__version__, passed=replay.passed)
    # Never follow an existing report symlink or truncate a previous report on failure.
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=out, delete=False) as f:
        temp = Path(f.name)
        json.dump(results, f, indent=2)
        f.write("\n")
    try:
        temp.replace(out / "verification.json")
    finally:
        temp.unlink(missing_ok=True)
    print(profile, len(replay.passed), "ARM checks passed", sha(image))
    return results


if __name__ == "__main__":
    # Shared replay helpers import these same register definitions.
    sys.modules["r5_verify"] = sys.modules[__name__]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="output directory from r5_build.py")
    parser.add_argument("--rom", type=Path, required=True, help="your original R5 2.2.1 main ROM")
    args = parser.parse_args()
    try:
        verify(args.directory, args.rom)
    except (ValueError, OSError, RuntimeError, KeyError) as error:
        parser.exit(1, f"Verification failed: {error}\n")
