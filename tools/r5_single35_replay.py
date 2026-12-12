# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise linked single-file recording policies using synthetic Canon MP4 writer state."""
from struct import pack

from r5_build import require


def verify_single35(replay, *, display=False, target_ms=2100000, rate=2997, wide_observation=False):
    from unicorn import arm_const as arm

    cpu = replay.m
    ctx, writer, private = 0x70000, 0x80000, 0x90000
    param, info, samples = 0x91000, 0x92000, 0x93000
    gui, state, clock = 0x40000, 0x16dd4, 0xc021000c
    no_limit = 0xffffffff
    stock_ms = 1799000
    long_take = target_ms > 2100000
    expanded = target_ms == 5400000
    kind, numerator, denominator = {2997: (83, 30000, 1001), 2500: (86, 25, 1)}[rate]
    checkpoints = [stock_ms, 1860000]
    if long_take:
        # First whole millisecond at which each exact frame count is present.
        checkpoints.extend((n * denominator * 1000 + numerator - 1) // numerator
                           for n in (64000, 64001, 65535, 65536, 65537))
    over_hour = target_ms > 3600000
    if over_hour:
        checkpoints.extend((3599000, 3599999, 3600000, 3600001))
    if expanded:
        # 32-bit microsecond clock wrap inside the same active recording.
        checkpoints.extend((4294967, 4294968))
        checkpoints.extend((frame * denominator * 1000 + numerator - 1) // numerator
                           for frame in (107999, 108000, 108001, 131071, 131072, 131073))
        checkpoints.sort()
    checkpoints.extend((target_ms - 1000, target_ms - 1, target_ms, target_ms + 100))
    file_offsets = (0x2c, 0x30, 0x34, 0x14, 0x18, 0x1c, 0x20, 0x28, 0x10, 0x38, 0x3c)
    sample_offsets = (0x3c, 0x40, 0x44, 0x48, 0x4c, 0x50, 0x54, 0x5c, 0x60, 0x64, 0x68)

    def check(label):
        replay.passed.append((f"long take {rate}: " if long_take else "single35: ") + label)

    def report_writer(context=ctx, high=no_limit, low=no_limit):
        for reg, value in ((arm.UC_ARM_REG_R1, high), (arm.UC_ARM_REG_R2, low),
                           (arm.UC_ARM_REG_R3, 0x12340000)):
            cpu.reg_write(reg, value)
        require(replay.run(replay.s["split_requested"], context) == 0,
                "single-file recording requested a file split")

    def observe(ms, *, now=None, media_timebase=(numerator, denominator)):
        media_num, media_den = media_timebase
        frames = ms * media_num // (media_den * 1000)
        replay.set(info + 0x60, frames)
        replay.set(info + 0x58, ms * 48)
        blocks = (frames + 14) // 15
        replay.set(info + 0x44, blocks)
        replay.set(info + 0x48, blocks)
        replay.set(info + 0x5c, 1)
        replay.set(info + 0x64, frames)
        replay.set(info + 0x68, blocks)
        replay.set(info + 0x6c, (frames * 2 + 2) // 3 - 1)
        replay.set(info + 0x70, frames)
        replay.set(clock, ~(ms * 1000 if now is None else now))
        report_writer()

    def tick(ms, stop):
        try:
            replay.timing_event(ms, stop)
        except (RuntimeError, ValueError) as exc:
            raise ValueError(f"recording {rate} at {ms} ms, expected stop={stop}: {exc}") from exc

    # Other profiles share this replay class. Simulate a freshly initialized
    # instance before each sequence, then restore the private words we found.
    addresses = [replay.s[name] for name in
                 ("observation", "first_context", "conflicting_context", "extended_at")]
    previous = [replay.word(address) for address in addresses]
    converted, active = 0x94000, 0x94100
    cpu.mem_write(converted, bytes(32))
    cpu.reg_write(arm.UC_ARM_REG_R1, converted)
    with replay.returns({0xe07898a6: 0}):  # external bitrate lookup
        replay.run(0xe0b49634, kind)
    movie_params = bytes(cpu.mem_read(converted, 32))
    require(movie_params == pack("<8I", 0, 0, rate, 0, 0, 3, 1, 0),
            f"Canon kind {kind} did not produce the expected MovieParam")

    def start_early_check():
        replay.take()
        tick(1000, False)
        observe(20000)
        observe(29960)
        tick(30000, False)

    def reset(*, admit=True, gap_at=None):
        for address in addresses:
            replay.set(address, 0)
        for address, size in ((ctx, 0x2500), (writer, 0x30), (private, 0xc74),
                              (param, 0xa0), (info, 0xb8), (samples, 0x98)):
            cpu.mem_write(address, bytes(size))
        replay.set(0x171dc, gui)
        replay.set(gui+0x1f8, 0x14)
        replay.set(gui+0x90, 0)
        replay.set(gui+0xf9c, 0)
        replay.set(gui+0x1dfc, 0)
        cpu.mem_write(gui+0xf10, movie_params)
        replay.set(0x9050, 0)
        replay.set(state, 3)
        replay.set(ctx+0x24d0, writer)
        replay.set(writer, 1)
        replay.set(writer+0x20, private)
        replay.set(private+0x94, 1)
        replay.set(private+0x134, param, 0, info, 0, samples)
        replay.set(private+0x198, 0xa0000, 0xb0000)
        if long_take:
            replay.set(samples + 0x14, *([108000] * 10))
        cpu.mem_write(param, b"mp4 ")
        replay.set(param+0x18, 1920, 1080, numerator, denominator)
        cpu.mem_write(param+0x34, b"avc1")
        cpu.mem_write(param+0x3c, b"twos")
        replay.set(param+0x44, 48000)
        cpu.mem_write(param+0x48, pack("<HH", 16, 2))
        for i, (fo, so) in enumerate(zip(file_offsets, sample_offsets)):
            pointer = 0xc0000 + 0x100*i
            replay.set(info+fo, pointer)
            replay.set(samples+so, pointer)
        if expanded:
            from r5_single90_replay import initialize, check_bank
            requests = initialize(replay, gap_at=gap_at)
            for bank in range(2):
                check_bank(replay, requests, bank, gap_at is None)
            if admit:
                start_early_check()
            else:
                replay.take()
                tick(1000, False)

    try:
        reset()
        replay.run(0xe07d8644, active)
        require(bytes(cpu.mem_read(active, 32)) == movie_params, "unexpected current MovieParam bank")
        check(f"Canon kind {kind} converter and active-picture getter agree on FHD {rate} IPB")
        tick(stock_ms, True)
        check("absent writer observation takes Canon warning 7 at 29:59")
        if expanded:
            reset(admit=False, gap_at=20)
            for ms in (20000, 29960, 29999):
                observe(ms)
                tick(ms, False)
            tick(30000, True)
            observe(30500)
            tick(30500, True)
            check("target 25p with an intervening native allocation closes at 30 s and stays closed")
            reset(admit=False)
            observe(24000)
            tick(29999, False)
            tick(30000, True)
            check("stale target writer observation fails the 30 s check")
            reset(admit=False)
            observe(20000)
            report_writer(ctx + 0x3000)
            observe(29960)
            tick(30000, True)
            check("two writer contexts fail the 30 s check even after the first reports again")
            reset(admit=False)
            cpu.mem_write(param+0x3c, b"mp4a")
            observe(29960)
            tick(30000, False)
            observe(stock_ms)
            tick(stock_ms, True)
            check("a different 25p codec follows the native deadline")
            reset()
            replay.take(caller=0xe0b0c2b5)
            tick(1000, False)
            observe(29960)
            tick(30000, False)
            observe(stock_ms)
            tick(stock_ms, True)
            check("a new take cannot inherit a prior 30 s confirmation")
            reset()
            for field, cap in ((0x44, 108000), (0x48, 90300), (0x68, 108000)):
                observe(5399000)
                replay.set(info+field, cap-901)
                report_writer()
                require(replay.word(replay.s["observation"]) != 0, f"early cutoff for table {field:#x}")
                replay.set(info+field, cap-900)
                report_writer()
                require(replay.word(replay.s["observation"]) == 0, f"lost reserve on table {field:#x}")
            for frames, available in ((135899, True), (135900, False)):
                observe(frames * 40)
                require(bool(replay.word(replay.s["observation"])) == available, "video reserve cutoff")
            check("video, PCM chunk, timecode and sync tables keep their 900-entry closing reserves")
        reset()
        for ms in checkpoints:
            observe(ms)
            tick(ms, ms >= target_ms)
        check(f"one writer crosses 29:59 and 31:00 and takes the native stop at {target_ms} ms")
        if long_take:
            check("active timer continues across exact frame counts 64000/64001 and 65535/65536/65537")
            if over_hour:
                check("same take continues at 59:59, 59:59.999, 60:00 and 60:00.001")
                check(f"native stop remains clear at {target_ms - 1000} and {target_ms - 1} ms "
                      f"and is asserted at {target_ms} ms")
                if expanded:
                    check("one observed 25p take spans the microsecond wrap, 108,000 and 131,072 frames")
            reset()
            observe(stock_ms)
            tick(stock_ms, False)
            # Actual room in the stock CTTS array is 72,000 rows, including
            # 900 reserved rows. The descriptor records the last index.
            ms = 5399000 if expanded else (3601000 if over_hour else 3500000)
            observe(ms)
            ctts_limit = 96000 if expanded else 72000
            replay.set(info+0x6c, ctts_limit - 902)
            report_writer()
            tick(ms, False)
            replay.set(info+0x6c, ctts_limit - 901)
            report_writer()
            tick(ms, True)
            check(f"CTTS reserve: {ctts_limit-901} rows continue, {ctts_limit-900} rows request native closure")
            observe(ms+100)
            tick(ms+100, True)
            if expanded:
                start_early_check()
            else:
                tick(1000, False)
            observe(stock_ms)
            tick(stock_ms, False)
            check("a fresh sample cannot re-arm a take during closure; the next take can extend")
            for field in range(0x14, 0x3c, 4):
                reset()
                observe(stock_ms)
                replay.set(samples + field, 107999)
                report_writer()
                tick(stock_ms, True)
            check("changing any of the ten expected capacity fields denies extended recording")
            reset()
            observe(stock_ms)
            replay.set(gui+0xf18, 2997 if rate == 2500 else 2500)
            report_writer()
            tick(stock_ms, True)
            check("GUI rate and actual MP4 writer timebase must agree")
            reset()
            observe(stock_ms)
            tick(stock_ms, False)
            other_rate = 2997 if rate == 2500 else 2500
            other_num, other_den = (30000, 1001) if rate == 2500 else (25, 1)
            replay.set(gui+0xf18, other_rate)
            replay.set(param+0x20, other_num, other_den)
            # All newly published fields now describe a coherent, different
            # supported mode. The already-extended take must still close.
            observe(1860000, media_timebase=(other_num, other_den))
            tick(1860000, True)
            check("changing both the writer and the GUI to the other supported mode closes the take")
            if rate == 2500:
                reset()
                replay.set(param+0x20, 25000, 1000)
                observe(stock_ms)
                tick(stock_ms, False)
                check("equivalent integer 25 Hz writer timebase accepted")
            if over_hour:
                reset()
                observe(stock_ms)
                tick(stock_ms, False)
                observe(ms)
                replay.set(info+0x5c, 3194)
                report_writer()
                tick(ms, False)
                replay.set(info+0x5c, 3195)
                report_writer()
                tick(ms, True)
                check("after one hour, stock PCM mapping reserve closes at 3,195 rows; 3,194 continue")
                reset()
                observe(stock_ms)
                tick(stock_ms, False)
                observe(ms)
                tick(ms, False)
                # Age the same writer without crossing the 5.5-second media skew limit.
                replay.set(clock, ~((ms + 5100) * 1000))
                tick(ms + 5100, True)
                observe(ms + 5200)
                tick(ms + 5200, True)
                check("after one hour, stale observation closes the take even when the writer resumes")

        for label, address, bad in (
            ("AAC", param+0x3c, int.from_bytes(b"mp4a", "little")),
            ("HEVC", param+0x34, int.from_bytes(b"hvc1", "little")),
            ("scaled rate with wrong denominator", param+0x24, 1002),
            ("44100 Hz", param+0x44, 44100),
            ("mono sound", param+0x48, 0x10010),
            ("UHD", param+0x18, 3840),
            ("unsupported secondary parameter", param+0x9c, 1),
            ("additional index in file info", info+0x40, 1),
            ("additional audio index", info+0x4c, 1),
            ("second additional audio index", info+0x50, 1),
            ("third additional audio index", info+0x54, 1),
            ("missing video chunks", info+0x64, 0),
            ("inconsistent timecode chunks", info+0x44, 55000),
            ("inconsistent sync sample count", info+0x68, 55000),
            ("inconsistent dependency count", info+0x70, 55000),
            ("missing sample array", samples+0x40, 0),
            ("advanced table origin", info+0x38, 0xd0000),
            ("missing header buffer", private+0x19c, 0),
            ("different capture rate", gui+0xf18, 5994),
            ("other bank", private+0x154, 1),
            ("change of track or file", private+0x6c4, 1),
            ("two recording streams", gui+0x90, 2),
            ("FAT32", private+0x94, 0),
            ("PCM mapping reserve consumed", info+0x5c, 3200),
            ("PCM clock trails video", info+0x58, 1),
            ("frame clock trails GUI timer", info+0x60, 50000),
        ):
            reset()
            observe(stock_ms)
            replay.set(address, bad)
            report_writer()
            tick(stock_ms, True)
            check(label + " takes the native stop")

        reset()
        bucket_bits, cutoff = (19, 9) if wide_observation else ((17, 38) if long_take else (16, 76))
        observe(stock_ms, now=0xffffffff)
        replay.set(clock, ~0)
        tick(stock_ms, False)
        replay.set(clock, ~((cutoff - 2) << bucket_bits))
        tick(stock_ms + 100, False)
        replay.set(clock, ~((cutoff - 1) << bucket_bits))
        tick(stock_ms + 1000, True)
        check(f"a fresh clock wrap is accepted; cutoff at exactly {cutoff} ticks")
        reset()
        observe(stock_ms)
        tick(stock_ms, False)
        observe(1860000)
        report_writer(ctx + 0x3000)
        report_writer()
        tick(1860000, True)
        check("conflicting writer persists after the original writer reports again")
        if expanded:
            start_early_check()
        else:
            tick(1000, False)
        observe(stock_ms)
        tick(stock_ms, False)
        check("new recording resets the prior conflict and accepts a new observation")
        for ms in (1802000, 2101000):
            reset()
            observe(ms)
            tick(ms, True)
            require(replay.word(replay.s["extended_at"]) == 0, "late first event enabled a trial")
            check(f"first event at {ms} ms takes the native stop")
        reset()
        tick(stock_ms-1, False)
        tick(stock_ms+1000, True)
        replay.timing_event(stock_ms+3000, False, skip=15)
        check("before cutoff, missed cutoff without an observation, and stock skip mode")
        reset()
        replay.timing_event(449000, True, hfr=1)
        check("high frame rate retains its native 7:29 stop")

        if display:
            reset()
            # Advance the same observed writer and the native display session together.
            combined = [20000, 29960, 30000, *checkpoints] if expanded else checkpoints
            replay.level(True, observe_writer=observe, checkpoints=combined, stop_ms=target_ms)

    finally:
        for address, old in zip(addresses, previous):
            replay.set(address, old)
