"""Replay the bounded FHD/PCM writer at three regular movie rates using host RAM."""
# SPDX-License-Identifier: GPL-2.0-or-later
import json
import struct
from fractions import Fraction
from math import ceil

import r5_build as build
from r5_build import require
from r5_single90_replay import (FILES, FOREIGN_BYTES, PARAMS, PRIVATE, SAMPLES, WRITER,
                                append_video, check_bank, initialize, verify_video_append)
from r5_verify import CLOCK, EXIT, GUI, LR, PC, R, SP, STACK

FRAMES = 216000
CTTS = 216000
PCM = 28125
RESERVE = 900
HEADER_LIMIT = (4 << 20) - (128 << 10)
TABLE_BYTES = (8*FRAMES, 4*FRAMES, 432000, *(8*PCM for _ in range(4)), 345600,
               32768, 864000, 8*CTTS, FRAMES, 3800, 249600)
COUNTS = (FRAMES, FRAMES, 108000, PCM, 86400, 4095, 108000, CTTS, FRAMES, 108000)
RATES = {2500: (86, 25000, 1000), 2997: (83, 30000, 1001), 5994: (77, 60000, 1001)}
CTX = 0x70000
STOCK_MS = 1799000
PAL_CLOSE_MS = 7440000
PAL_CLOSE_PCM = 357120000


def layout(replay):
    for rate, gap, extended in ((2500, None, True), (2997, None, True), (5994, None, True),
                                (5000, None, False), (2500, 4, False), (5994, 20, False)):
        requests = initialize(replay, rate=rate, gap_at=gap, cluster_bytes=262144)
        require(all(replay.word(p+4) == 262144 for p in PARAMS), "native cluster size")
        for bank in (0, 1):
            grants = check_bank(replay, requests, bank, extended, TABLE_BYTES, COUNTS)
            if extended:
                # Keep CTTS sparse so the 4 MiB header can actually hold
                # the file. The dense CTTS limit is exercised by the header
                # boundary below, well before this frame count.
                verify_video_append(replay, PARAMS[bank], FILES[bank], SAMPLES[bank],
                                    grants, frame=FRAMES-1, last_run=16000)
                before = bytes(replay.m.mem_read(FILES[bank], 0xb8))
                require(append_video(replay, PARAMS[bank], FILES[bank], SAMPLES[bank], 60000) != 0
                        and bytes(replay.m.mem_read(FILES[bank], 0xb8)) == before,
                        "full video table admitted another sample")
        if gap is not None:
            location = requests[gap][0] - len(FOREIGN_BYTES)
            require(bytes(replay.m.mem_read(location, len(FOREIGN_BYTES))) == FOREIGN_BYTES,
                    "foreign allocation changed")
        replay.passed.append(f"capacity constructor: both physical banks, rate {rate}, "
                             f"external allocation {gap}, extended layout {extended}")
    for cluster in (0, 96000, 524288):
        requests = initialize(replay, cluster_bytes=cluster)
        for bank in (0, 1):
            check_bank(replay, requests, bank, False, TABLE_BYTES, COUNTS)
        replay.passed.append(f"unsupported {cluster}-byte header cluster keeps the stock layout")
    requests = initialize(replay, cluster_bytes=262144)
    info, samples = FILES[0], SAMPLES[0]
    replay.set(GUI+0xf18, 5000)
    replay.set(PARAMS[0]+0x20, 50000, 1000)
    require(append_video(replay, PARAMS[0], info, samples, 60000) == 0
            and replay.word(info+0x60) == 1, "ordinary first sample failed")
    check_bank(replay, requests, 0, False, TABLE_BYTES, COUNTS)
    check_bank(replay, requests, 1, True, TABLE_BYTES, COUNTS)
    replay.passed.append("fresh off-format bank uses its original tables before native first write")
    requests = initialize(replay, rate=2997, cluster_bytes=262144)
    require(append_video(replay, PARAMS[0], FILES[0], SAMPLES[0], 60000) == 0, "first native sample")
    replay.set(PARAMS[0]+0x20, 60000, 1001)
    before = bytes(replay.m.mem_read(FILES[0], 0xb8))
    require(append_video(replay, PARAMS[0], FILES[0], SAMPLES[0], 60000) != 0
            and bytes(replay.m.mem_read(FILES[0], 0xb8)) == before,
            "changed frame rate of a populated bank")
    check_bank(replay, requests, 0, True, TABLE_BYTES, COUNTS)
    replay.passed.append("active 29.97p file cannot be reinterpreted as a 59.94p bank")


def recording(replay, rate, profile):
    kind, numerator, denominator = RATES[rate]
    info = FILES[0]
    pal_profile = profile in build.PAL_PROFILES
    pal = pal_profile and rate == 2500
    writer_rate = pal or (rate == 5994 and (pal_profile or profile == build.WRITER_RATE_PROFILE))

    def check(label):
        replay.passed.append(f"capacity {rate}: {label}")

    def ms_for(frame):
        return (frame * denominator * 1000 + numerator - 1) // numerator

    def frame_at(ms):
        return ms * numerator // (denominator * 1000)

    def report(context=CTX, low=0xffffffff):
        for reg, value in ((1, 0xffffffff), (2, low), (3, 0x10000000)):
            replay.m.reg_write(R[reg], value)
        require(replay.run(replay.s["split_requested"], context) == 0, "unexpected file split request")

    def observe(ms, *, ctts=None, frame=None, sparse=False, context=CTX):
        n = frame_at(ms) if frame is None else frame
        replay.set(CLOCK, ~(ms * 1000))
        blocks = (n + 14) // 15
        # One unchanged composition offset per group is sufficient to drive
        # each index individually to its threshold in sparse test sequences.
        rows = (1 if sparse else (2*n + 2)//3) if ctts is None else ctts
        replay.set(info+0x44, blocks, blocks)
        replay.set(info+0x58, n * denominator * 48000 // numerator, 1,
                   n, n, blocks, rows - 1, n)
        if context is not None:
            report(context)

    def append(bank=0):
        before = replay.word(FILES[bank]+0x60)
        require(append_video(replay, PARAMS[bank], FILES[bank], SAMPLES[bank], 60000) == 0
                and replay.word(FILES[bank]+0x60) == before+1, "missing native video sample")

    def start(*, gap=None, gui_rate=None, sample=True, cluster=262144):
        requests = initialize(replay, rate=rate, gui_rate=gui_rate, gap_at=gap, cluster_bytes=cluster)
        replay.m.mem_write(CTX, bytes(0x2500))
        replay.set(CTX+0x24d0, WRITER)
        replay.take()
        replay.set(CLOCK, ~(1000 * 1000))
        replay.timing_event(1000, False)
        if writer_rate and sample:
            append()
        return requests

    def admit():
        start()
        observe(29980)
        replay.timing_event(30000, False)

    def tick(ms, stopped):
        try:
            replay.timing_event(ms, stopped)
        except (RuntimeError, ValueError) as exc:
            raise ValueError(f"{rate} at {ms} ms: expected stop={stopped}") from exc

    converted, active = 0x94000, 0x94100
    start()
    replay.m.reg_write(R[1], converted)
    with replay.returns({0xe07898a6: 0}):
        replay.run(0xe0b49634, kind)
    replay.run(0xe07d8644, active)
    params = struct.pack("<8I", 0, 0, rate, 0, 0, 3, 1, 0)
    require(bytes(replay.m.mem_read(converted, 32)) == bytes(replay.m.mem_read(active, 32)) == params,
            f"native converter or movie bank disagrees on {rate} FHD IPB")
    check("native MovieParam converter, active GUI bank and writer agree on regular FHD AVC/PCM")

    if profile == build.EARLY_WRITER_DIAGNOSTIC:
        start()
        replay.take(caller=0xe0b0c2b5)
        tick(30999, False)
        tick(31000, True)
        check("supported ordinary GUI without confirmed REC stops at 31 s")

        start()
        for options in ({"skip": 15}, {"hfr": 1}, {"container": 3}, {"state": 5}):
            replay.timing_event(31000, False, **options)
        replay.set(GUI+0xf18, 5000)
        tick(31000, False)
        check("nonordinary timer paths and unsupported 50p retain native behavior")

        start()
        observe(1000)
        replay.set(info+0x5c, 4095-RESERVE)
        report()
        tick(1100, True)
        check("physical index pressure stops before even the first diagnostic result")

        if rate == 5994:
            verify_writer_stages(replay, start, observe, report, tick, early=True)
        else:
            start()
            observe(4800)
            tick(5000, False)
            tick(20999, False)
            tick(21000, True)
            check("matching ordinary lower-rate descriptor gives W5/S0")

        start()
        replay.level(True, checkpoints=(1000, 5000, 5999, 6000), stop_ms=6000,
                     observe_writer=lambda ms: None)
        check("writerless short take retains live display and native orderly stop at 6 s")
        return

    start(gap=20)
    observe(29980)
    tick(30000, True)
    observe(30200)
    tick(30200, True)
    check("30-second check stops on an ungranted bank and stays closed")
    start()
    observe(10000)
    tick(10000, False)
    replay.set(info+0x5c, 4095-RESERVE)
    report()
    tick(10100, True)
    check("confirmed index pressure before 30 seconds reaches the normal stop early")
    start()
    observe(23000)
    tick(30000, True)
    check("stale early media cannot admit a take")
    if profile in build.DIAGNOSTIC_PROFILES:
        # These cuts only apply to a diagnostic image. The regular image
        # exercises the complete recording and capacity deadlines below.
        # The detailed trace is specific to the failing 59.94p setting.
        traced = profile == build.WRITER_DIAGNOSTIC and rate == 5994
        writerless_ms = 36000 if traced else 35000
        unconfirmed_ms = 59000 if traced else 45000
        mismatched_ms = 51000 if traced else 35000
        admitted_ms = 54000 if traced else 40000
        start()
        for ms in (30000, writerless_ms-1, writerless_ms, writerless_ms+100):
            tick(ms, ms >= writerless_ms)
        check(f"confirmed ordinary GUI without a writer stops at {writerless_ms} ms and stays closed")

        replay.take(caller=0xe0b0c2b5)
        observe(29980)
        for ms in (30000, 35000, 40000, unconfirmed_ms-1, unconfirmed_ms):
            tick(ms, ms == unconfirmed_ms)
        check(f"ordinary GUI without REC confirmation stops at {unconfirmed_ms} ms")

        start()
        replay.set(PARAMS[0]+0x3c, int.from_bytes(b"mp4a", "little"))
        for ms in (29980, 34999, mismatched_ms-1, mismatched_ms):
            observe(ms)
            tick(ms, ms == mismatched_ms)
        check(f"writer with unmatched audio stops at {mismatched_ms} ms")

        start()
        replay.set(GUI+0xf18, 5000)
        for ms in (30000, 35000, 40000, 45000, STOCK_MS):
            observe(ms)
            tick(ms, ms == STOCK_MS)
        check("untargeted 50p GUI retains the native timeout")

        start()
        for ms in (35000, 40000, 45000):
            for options in ({"skip": 15}, {"hfr": 1}, {"container": 3}, {"state": 5}):
                replay.timing_event(ms, False, **options)
        check("nonordinary native timer paths keep their own deadlines")

        start()
        observe(32501)
        tick(32501, True)
        check("first writer admission after the time window stops immediately")

        admit()
        observe(34000)
        replay.set(CTX+0x24d0, 0)
        report()
        tick(34000, True)
        check("an admitted writer lost before either diagnostic deadline stops early")

        start()
        observe(32500)
        tick(32500, False)
        for ms in (35000, admitted_ms-1, admitted_ms, admitted_ms+100):
            observe(ms)
            tick(ms, ms >= admitted_ms)
        check(f"writer admitted at the last eligible millisecond stops at {admitted_ms} ms")

        start()
        replay.level(True, observe_writer=observe, checkpoints=(29980, 30000, 35000, admitted_ms-1, admitted_ms),
                     stop_ms=admitted_ms)
        check(f"new take after a latched stop re-admits its writer and displays through {admitted_ms} ms")
        if traced:
            verify_writer_stages(replay, start, observe, report, tick)
        return
    start(sample=False)
    replay.set(PARAMS[0]+0x3c, int.from_bytes(b"mp4a", "little"))
    for ms in (29980, 30000, STOCK_MS):
        observe(ms)
        tick(ms, ms == STOCK_MS)
    check("AAC follows the native 29:59 deadline")
    admit()
    replay.take(caller=0xe0b0c2b5)
    for ms in (1000, 29980, 30000, STOCK_MS):
        observe(ms)
        tick(ms, ms == STOCK_MS)
    check("unconfirmed new take cannot inherit the early admission of the preceding take")
    # Park the old writer after reading its take tag. The GUI changes takes
    # on a separate stack; the next take has a different MVR context. An old
    # callback resuming first must not claim the new take's owner or publish
    # its timestamp. Use the real instructions on both sides of the switch.
    start()
    observe(29980, context=None)
    other_context = CTX+0x3000
    replay.set(other_context+0x24d0, WRITER)
    for reg, value in ((1, 0xffffffff), (2, 0xffffffff), (3, 0)):
        replay.m.reg_write(R[reg], value)
    parked = replay.s["capacity_gui_rate"]
    for reg, value in ((R[0], CTX), (STACK, SP), (LR, EXIT | 1)):
        replay.m.reg_write(reg, value)
    replay.m.ctl_flush_tb()
    replay.m.emu_start(replay.s["split_requested"] | 1, parked, count=1500000)
    require(replay.m.reg_read(PC) == parked, "previous writer did not reach the planned yield point")
    old_cpu = replay.m.context_save()
    old_stack = bytes(replay.m.mem_read(SP-8192, 8192))
    replay.take()
    replay.timing_event(1000, False)
    replay.m.mem_write(SP-8192, old_stack)
    replay.m.context_restore(old_cpu)
    replay.m.ctl_flush_tb()
    replay.m.emu_start(parked | 1, EXIT, count=1500000)
    require(replay.m.reg_read(PC) == EXIT and replay.m.reg_read(R[0]) == 0, "parked writer did not finish")
    if writer_rate:
        append()
    observe(29980, context=other_context)
    tick(30000, False)
    observe(STOCK_MS, context=other_context)
    tick(STOCK_MS, False)
    check("parked previous writer cannot capture ownership or publish into a fresh take")

    for label, address, bad in (("PCM chunk reserve", info+0x48, PCM-RESERVE),
                                ("PCM mapping reserve", info+0x5c, 4095-RESERVE),
                                ("lost header buffer", PRIVATE+0x198, 0),
                                ("changed stream", PRIVATE+0x6c4, 1),
                                ("wrong audio clock", info+0x58, 1),
                                ("stereo PCM became AAC", PARAMS[0]+0x3c, int.from_bytes(b"mp4a", "little")),
                                ("GUI changed rate", GUI+0xf18, 5000),
                                ("writer disappeared", CTX+0x24d0, 0)):
        admit()
        at = 1500000
        observe(at)
        tick(at, False)
        replay.set(address, bad)
        report()
        tick(at+100, True)
        check(f"{label} takes normal stop during recording before the stock timeout")
    admit()
    observe(80000)
    replay.set(CLOCK, ~(90000 * 1000))
    tick(90000, True)
    check("writer silence takes the native orderly stop before 29:59")
    admit()
    at = ms_for(PCM)
    observe(at)
    replay.set(info+0x48, PCM-RESERVE-1)
    report()
    tick(at, False)
    replay.set(info+0x48, PCM-RESERVE)
    report()
    tick(at, True)
    check("last admissible PCM chunk and exactly one chunk into the reserve")
    admit()
    observe(90000)
    replay.set(CTX+0x3000+0x24d0, WRITER)
    for reg, value in ((1, 0xffffffff), (2, 0xffffffff), (3, 0)):
        replay.m.reg_write(R[reg], value)
    require(replay.run(replay.s["split_requested"], CTX+0x3000) == 0, "writer conflict requested a split")
    report()
    tick(90100, True)
    check("second writer cannot reacquire a take after an ownership conflict")

    # Same exact frame and PCM counters, different wall time for each real
    # rate. Use ordinary B-frame density and real native timing comparisons.
    checkpoints = sorted({STOCK_MS, ms_for(107999), ms_for(108000), ms_for(131072),
                          ms_for(135000), ms_for(150000)})
    admit()
    for ms in checkpoints:
        observe(ms)
        tick(ms, False)
    check("native timer crosses the previous deadline and 108000/131072/135000/150000 frames")

    # Test the file header independently of index limits. Vary CTTS by one
    # row of eight bytes while all other fields, media timing and RAM remain fixed.
    n = 175000
    at = ms_for(n)
    blocks = (n+14)//15
    variable = 4*n + 8*(n + 2*blocks) + 4*blocks + n + 12
    if pal:
        # A V90 working header may consume fifteen whole 256 KiB clusters
        # before reaching the close reserve. Include the eight-byte box.
        rows = ((15 << 18) - (256 << 10) - 8 - variable)//8 + 1
    else:
        rows = (HEADER_LIMIT - (512 << 10) - variable + 7)//8
    require(0 < rows < n, "header threshold outside plausible CTTS data")
    observe(at, frame=n, ctts=rows-1)
    tick(at, False)
    observe(at, frame=n, ctts=rows)
    tick(at, True)
    check("final CTTS row reaches the 4 MiB header reserve and triggers normal stop")

    # A sparse header can reach the video-table reserve, except for PAL
    # where the playback compatibility deadline is earlier.
    start()
    last_frame = PAL_CLOSE_MS//40 if pal else FRAMES-RESERVE
    crossings = {29980, 30000, STOCK_MS, ms_for(131072), ms_for(135000),
                 ms_for(last_frame-1), ms_for(last_frame)}
    for ms in (3539000, 3599999, 3600000, 4294967, 4294968, 5400000):
        if ms < ms_for(last_frame):
            crossings.add(ms)
    stop_ms = ms_for(last_frame)
    def sparse_writer(ms):
        if writer_rate and ms == 29980:
            append()
        observe(ms, sparse=True)

    replay.level(True, observe_writer=sparse_writer,
                 checkpoints=sorted(crossings), stop_ms=stop_ms)
    check(f"native recording/display/stop at guarded frame {last_frame:,}, {stop_ms} ms")
    if writer_rate:
        if pal:
            verify_pal_capacity(replay, start, append, observe, report, tick)
        else:
            verify_physical_rate(replay, start, append, observe, report, tick, ms_for)
        verify_rate_refusals(replay, rate, pal_profile, start, append, observe, report, tick)


def _index_counts(rate):
    """Return anonymized table counts, not individual media samples."""
    path = build.ROOT / "tests" / "fixtures" / "fhd-index-counts.json"
    return json.loads(path.read_text(encoding="utf-8"))[rate]


def verify_physical_rate(replay, start, append, observe, report, tick, ms_for):
    # Project the actual previous 59.94p movie's finalized sample tables using
    # integer ceiling for each independent row count. The native timer must
    # stop on the first row crossing the header reserve, before the frame cap.
    tracks = _index_counts("5994")
    frames = tracks["vide"]["stsz"]
    bound = tracks["first_header_guard_frame"]
    require(tracks["rate"] == "60000/1001" and frames < bound < FRAMES-RESERVE,
            "measured header guard must precede the frame reserve")

    def measured(n):
        def scaled(count):
            return (n*count+frames-1)//frames
        at = ms_for(n)
        observe(at, frame=n, ctts=scaled(tracks["vide"]["ctts"]), context=None)
        replay.set(FILES[0]+0x44, scaled(tracks["tmcd"]["co64"]), scaled(tracks["soun"]["co64"]))
        replay.set(FILES[0]+0x5c, tracks["soun"]["stsc"])
        replay.set(FILES[0]+0x68, scaled(tracks["vide"]["stss"]))
        report()

    for gui_rate in (2500, 2997):
        requests = start(gui_rate=gui_rate, sample=False)
        for i in (0, 1):
            check_bank(replay, requests, i, True, TABLE_BYTES, COUNTS)
        require(replay.word(GUI+0xf18) == gui_rate and
                all((replay.word(p+0x20), replay.word(p+0x24)) == (60000, 1001) for p in PARAMS),
                "fixture did not independently construct both 60000/1001 native descriptors")
        append()
        # The previous short code and this policy share the native callback,
        # but only this policy should extend the confirmed take.
        tick(25000, False)
        observe(29980)
        tick(30000, False)
        replay.m.reg_write(R[1], 30000)
        require(replay.run(replay.s["probe_duration"], STOCK_MS) == ms_for(FRAMES-RESERVE),
                "timer did not adopt the physical 60000/1001 frame deadline")
        for n in (frames, bound-1, bound):
            measured(n)
            tick(ms_for(n), n == bound)
        tick(ms_for(bound)+100, True)
        replay.passed.append(f"native GUI {gui_rate}, true 60000/1001: granted first sample, "
                             f"30 s admission, 29:59 crossed, measured header closes at "
                             f"{bound} frames / {ms_for(bound)} ms")


def verify_pal_capacity(replay, start, append, observe, report, tick):
    tracks = _index_counts("2997")
    source_frames = tracks["vide"]["stsz"]
    source_rate = Fraction(tracks["rate"])
    require(source_rate == Fraction(30000, 1001), "unexpected FHD baseline rate")
    info = FILES[0]

    for gui, per_second, bound in ((2997, True, 184126), (5994, False, 186608)):
        requests = start(gui_rate=gui, sample=False)
        for i in (0, 1):
            check_bank(replay, requests, i, True, TABLE_BYTES, COUNTS)
        require(all(replay.word(p+0x20) == 25*replay.word(p+0x24) for p in PARAMS) and
                replay.word(GUI+0xf18) == gui, "inconsistent PAL writer/GUI fixture")
        append()
        observe(29960)
        tick(30000, False)
        replay.m.reg_write(R[1], 30000)
        require(replay.run(replay.s["probe_duration"], STOCK_MS) == PAL_CLOSE_MS,
                "PAL compatibility deadline must use the observed writer rate")
        first_stop = min(bound, PAL_CLOSE_MS//40)

        def measured(n):
            factor = Fraction(n, source_frames)
            ctts = ceil(tracks["vide"]["ctts"] * factor)
            chunk_factor = factor*source_rate/25 if per_second else factor
            pcm = ceil(tracks["soun"]["co64"] * chunk_factor)
            tc = ceil(tracks["tmcd"]["co64"] * chunk_factor)
            sync = ceil(tracks["vide"]["stss"] * chunk_factor)
            mapping = tracks["soun"]["stsc"]
            raw = (256 << 10) + 13*n + 8*(ctts+pcm+tc) + 4*sync + 12*mapping + 8
            aligned = ((raw + (1 << 18)-1) >> 18) << 18
            require((aligned > HEADER_LIMIT) == (n == bound), "unexpected PAL cutoff from real 29.97p tables")
            observe(40*n, frame=n, ctts=ctts, context=None)
            replay.set(info+0x44, tc, pcm)
            replay.set(info+0x5c, mapping)
            replay.set(info+0x68, sync)

        for n in (135000, 180000, 180001, first_stop-1, first_stop):
            measured(n)
            report()
            tick(40*n, n == first_stop)
        replay.passed.append(f"PAL writer, GUI {gui}: 90 min, 2 h and final adjacent frames; "
                             f"29.97p chunks per {'second' if per_second else 'frame'}, close at {first_stop}")
        if first_stop < bound:
            # Isolate the physical header using final table counts beyond the
            # compatibility deadline. Hold PCM below its soft stop; the early
            # report can be stale, but only reaching the header reserve may
            # latch a physical refusal here. Do not drive a synthetic GUI take
            # past its admitted playback deadline.
            start(gui_rate=gui)
            mask = (1 << 18)-1
            for n in (bound-1, bound):
                measured(n)
                replay.set(info+0x58, PAL_CLOSE_PCM-1)
                for reg, value in ((1, RESERVE), (2, 128 << 10), (3, 262144)):
                    replay.m.reg_write(R[reg], value)
                room = replay.run(replay.s["capacity_tables_room"], info)
                require(bool(room) == (n < bound), "unmasked PAL header threshold disagrees with source")
                report()
                state = replay.word(replay.s["observation"])
                require(((state & mask) == mask) == (n == bound),
                        "PAL writer did not latch exactly the physical header cutoff")
            replay.passed.append(f"independent PAL header budget and writer callback at {bound-1}/{bound} frames")

    # The PCM and GUI stop conditions are independently observable. Use an
    # otherwise healthy sparse file so neither test can hit a table reserve.
    for clock in ("PCM", "GUI", "late GUI"):
        start(gui_rate=2997)
        observe(29960)
        tick(30000, False)
        at = PAL_CLOSE_MS-40
        observe(at, sparse=True, context=None)
        replay.set(info+0x58, PAL_CLOSE_PCM-1)
        report()
        tick(at, False)
        if clock == "PCM":
            replay.set(info+0x58, PAL_CLOSE_PCM)
            report()
            tick(at, True)
        else:
            tick(PAL_CLOSE_MS-1, False)
            tick(PAL_CLOSE_MS+(40 if clock == "late GUI" else 0), True)
        # Permit the queued sample to drain even after the stop was latched.
        append()
        tick(PAL_CLOSE_MS+40, True)
        replay.passed.append(f"PAL {clock} deadline closes independently and permits a queued native sample")

    # Isolate the one-byte transition at each aligned budget by varying
    # CTTS rows (eight bytes) and dependency entries (one byte). All live
    # counters remain consistent with a single native file.
    n = 180000
    at = 40*n
    blocks = (n+14)//15
    base = 13*n + 20*blocks + 12
    for cluster in (512, 262144):
        for hard in (False, True):
            limit = (4 << 20) if hard else HEADER_LIMIT
            last = limit//cluster*cluster - (256 << 10) - 8 - (64 if hard else 0)
            for expected, variable in ((True, last), (False, last+1)):
                start(gui_rate=5994, cluster=cluster)
                observe(29960)
                tick(30000, False)
                rows = (variable - base + 7)//8
                deps = n - (base+8*rows-variable)
                require(0 < rows < n and 0 < deps <= n, "unrealistic PAL header boundary")
                observe(at, frame=n, ctts=rows, context=None)
                replay.set(info+0x70, deps)
                if hard:
                    status = append_video(replay, PARAMS[0], info, SAMPLES[0], 60000)
                    require((status == 0) == expected and replay.word(info+0x60) == n+int(expected),
                            "PAL physical sample did not honor the aligned finalization allowance")
                else:
                    report()
                    tick(at, not expected)
            replay.passed.append(f"PAL {cluster}-byte cluster: final allowed and first rejected byte "
                                 f"at {'native sample' if hard else 'orderly close'}")

    requests = start(gui_rate=5000, sample=False)
    replay.set(GUI+0xf18, 2997)
    replay.set(PARAMS[1]+4, 131072)
    replay.run(replay.s["long90_initialize"], PRIVATE)
    for i in (0, 1):
        check_bank(replay, requests, i, False, TABLE_BYTES, COUNTS)
    replay.passed.append("PAL writer cannot grant mixed cluster sizes at construction")

    requests = start(gui_rate=2500, sample=False)
    replay.set(GUI+0xf18, 5000)
    append()
    check_bank(replay, requests, 0, False, TABLE_BYTES, COUNTS)
    for ms in (30000, 31000, STOCK_MS):
        tick(ms, ms == STOCK_MS)
    replay.passed.append("PAL first sample after GUI switches to 50p reverts to stock and keeps 29:59")

    for both in (False, True):
        start(gui_rate=5994)
        observe(29960)
        tick(30000, False)
        replay.set(PARAMS[1]+4, 131072)
        if both:
            replay.set(PARAMS[0]+4, 131072)
        observe(40000)
        tick(40000, True)
        replay.passed.append(f"PAL admission lost when {'both descriptors change' if both else 'secondary changes'} cluster")

    # Even within one confirmed REC, reusing every object address with a
    # different clock must not convert an old sample into proof of the new rate.
    for before, after in ((5994, 2500), (2500, 5994)):
        start(gui_rate=2997, sample=False)
        initialize(replay, rate=before, gui_rate=2997, cluster_bytes=262144)
        append()
        initialize(replay, rate=after, gui_rate=2997, cluster_bytes=262144)
        _, numerator, denominator = RATES[after]
        n = 29960*numerator//(1000*denominator)
        observe(29960, frame=n, context=None)
        replay.set(info+0x58, n*denominator*48000//numerator)
        report()
        tick(30000, True)
        replay.passed.append(f"sample from {before} cannot qualify reused objects at {after} in the same REC")


def verify_rate_refusals(replay, rate, pal_profile, start, append, observe, report, tick):
    label_rate = "25p" if rate == 2500 else "59.94p"
    gui_rate = 2997 if rate == 2500 else 2500
    for label in ("no sample", "secondary sample only", "sample without writer",
                  "previous take sample", "late writer", "allocator gap", "mixed secondary format"):
        start(gui_rate=gui_rate, sample=False, gap=20 if label == "allocator gap" else None)
        if label == "secondary sample only":
            append(1)
        elif label != "no sample":
            append()
        if label == "previous take sample":
            replay.take()
        if label == "mixed secondary format":
            replay.set(PARAMS[1]+0x20, 30000, 1001)
        if label == "late writer":
            observe(32501)
            tick(32501, True)
        else:
            if label != "sample without writer":
                observe(29980)
            tick(29999, False)
            tick(30000, True)
        replay.passed.append(f"physical {label_rate}, GUI {gui_rate}: {label} cannot extend the take")

    # On a fresh, otherwise valid stock pair, one incompatible descriptor
    # at binding time must disqualify both banks.
    requests = start(gui_rate=5000, sample=False)
    replay.set(GUI+0xf18, 2997)
    replay.set(PARAMS[1]+0x20, 30000, 1001)
    replay.run(replay.s["long90_initialize"], PRIVATE)
    for i in (0, 1):
        check_bank(replay, requests, i, False, TABLE_BYTES, COUNTS)
    replay.passed.append(f"mixed {'25000/1000' if rate == 2500 else '60000/1001'}"
                         " and 30000/1001 descriptors cannot bind a fresh pair")

    for actual, gui_rate in ((2500, 2997), (2997, 2500), (5000, 2997), (5994, 5000)):
        requests = initialize(replay, rate=actual, gui_rate=gui_rate, cluster_bytes=262144)
        extended = pal_profile and actual == 2500
        for i in (0, 1):
            check_bank(replay, requests, i, extended, TABLE_BYTES, COUNTS)
        replay.passed.append(f"native rate {actual} and GUI {gui_rate} "
                             + ("bind both PAL banks" if extended else "retain stock banks"))

    # A failed room check in the right bank cannot supply positive proof.
    start(gui_rate=2997, sample=False)
    replay.set(FILES[0]+0x60, FRAMES)
    require(append_video(replay, PARAMS[0], FILES[0], SAMPLES[0], 60000) != 0,
            "native sample exceeded its backing")
    observe(29980)
    tick(30000, True)
    replay.passed.append("native sample refused before primary append cannot grant an extension")

    start(gui_rate=2997, sample=False)
    require(append_video(replay, PARAMS[0], FILES[1], SAMPLES[0], 60000) != 0 and
            all(replay.word(file+0x60) == 0 for file in FILES),
            "crossed file and sample bank updated a native file")
    observe(29980)
    tick(30000, True)
    replay.passed.append("crossed file/sample objects cannot supply primary bank evidence")

    start(gui_rate=2997, sample=False)
    old_take = replay.run(replay.s["capacity_sample_take"])
    replay.take()
    replay.m.reg_write(R[1], FILES[0])
    replay.m.reg_write(R[2], SAMPLES[0])
    replay.run(replay.s["capacity_note_5994_sample"], old_take)
    observe(29980)
    tick(30000, True)
    replay.passed.append("sample completion after a new take cannot authorize reused primary addresses")

    start(gui_rate=2500)
    observe(29980, context=None)
    # Both pairs have legal backing, but the observed sample was for FILES[0].
    # Promote the other complete pair, including its original pool-14 output.
    for a, b in ((0x134, 0x138), (0x13c, 0x140), (0x144, 0x148), (0x178, 0x188)):
        first, second = replay.word(PRIVATE+a), replay.word(PRIVATE+b)
        replay.set(PRIVATE+a, second)
        replay.set(PRIVATE+b, first)
    replay.m.mem_write(FILES[1]+0x44, bytes(replay.m.mem_read(FILES[0]+0x44, 0x30)))
    report()
    tick(30000, True)
    replay.passed.append("rebinding a different valid bank as primary requires its own sample")

    start(gui_rate=2500)
    observe(29980)
    tick(30000, False)
    replay.set(PARAMS[1]+0x24, 1001 if rate == 2500 else 1000)
    observe(40000)
    tick(40000, True)
    replay.passed.append("changing the paired descriptor during an admitted recording closes the file")


def verify_writer_stages(replay, start, observe, report, tick, *, early=False):
    def sample(stage, extended):
        # A physical refusal in the other bank still saw a sample. The active
        # writer's bank remains intact. Other S1 cases use a genuine stock bank.
        file = FILES[1]
        if stage == 1 and extended:
            replay.set(file+0x60, FRAMES)
            require(append_video(replay, PARAMS[1], file, SAMPLES[1], 60000) != 0,
                    "full bank accepted sample")
            replay.set(file+0x60, 0)
        elif stage:
            require(append_video(replay, PARAMS[1], file, SAMPLES[1], 60000) == 0
                    and replay.word(file+0x60) == 1, "missing native video append")

    def writer(stage):
        if stage == 1:
            report(context=0)
        elif stage == 2:
            report(low=0x10000000)
        elif stage == 3:
            replay.set(CTX+0x2394, 1)
            report()
        elif stage == 4:
            replay.set(CTX+0x24d0, 0)
            report()
        elif stage == 5:
            replay.set(PARAMS[0]+0x3c, int.from_bytes(b"mp4a", "little"))
            report()
        elif early and stage == 6:
            replay.set(GUI+0xf18, 2997)
            report()
        elif early and stage == 7:
            observe(4980)
        elif stage == 6:
            observe(29980)

    base, snapshot = (6, 5000) if early else (36, 35000)
    for w in reversed(range(8 if early else 7)):
        for s in reversed(range(3)):
            extended = s != 1 or w == (7 if early else 6)
            start(gap=None if extended else 20)
            sample(s, extended)
            writer(w)
            if not early:
                tick(30000, False)
            deadline = (base + 3*w + s) * 1000
            for ms in (snapshot-1, snapshot, deadline-1, deadline):
                if w == 6 and not early:
                    observe(ms)
                tick(ms, ms == deadline)
            if early and w == 6:
                # The diagnostic identified a p60 descriptor but the recording
                # admission must never publish it as p30.
                require(not (replay.word(replay.s["observation"]) & (3 << 18)),
                        "mismatched GUI/descriptor pair admitted a recording rate")
            replay.passed.append(f"59.94p writer stage {w}, sample stage {s}: closes at {deadline} ms")

    start()
    stale_take = replay.run(replay.s["capacity_trace_sample_enter"])
    require(stale_take != 0, "missing first take identity")
    replay.take()
    replay.run(replay.s["capacity_trace_sample_accepted"], stale_take)
    tick(snapshot, False)
    sample(2, True)
    writer(5)
    tick(base*1000-1, False)
    tick(base*1000, True)
    replay.passed.append("old sample completion and post-snapshot callbacks cannot alter the new take's code")

    start()
    sample(2, True)
    writer(5)
    writer(1)
    replay.run(replay.s["capacity_trace_sample_enter"])
    tick(snapshot, False)
    deadline = (base + 3*5 + 2)*1000
    tick(deadline-1, False)
    tick(deadline, True)
    replay.passed.append("less informative callbacks preserve both independent high-water marks")

    if early:
        verify_early_transitions(replay, start, sample, report, tick)
        return
    start()
    writer(6)
    tick(30000, False)
    observe(35000)
    tick(35000, False)
    replay.set(CTX+0x24d0, 0)
    report()
    tick(35100, True)
    replay.passed.append("lost admitted writer requests native close before the captured trace deadline")


def verify_early_transitions(replay, start, sample, report, tick):
    import unicorn as uc

    # Configure only the fixture's GUI. The native 59.94p constructor still
    # builds the capture descriptor from its separate input data.
    for gui_rate in (2500, 2997):
        def change_gui(cpu, address, size, unused):
            replay.set(GUI+0xf18, gui_rate)

        entry = replay.s["long90_initialize"]
        handle = replay.m.hook_add(uc.UC_HOOK_CODE, change_gui, begin=entry, end=entry)
        try:
            start()
        finally:
            replay.m.hook_del(handle)
        require(replay.word(GUI+0xf18) == gui_rate and replay.word(PARAMS[0]+0x20) == 60000
                and all(replay.word(p+0x14) == 108000 for p in SAMPLES),
                "mismatched constructor did not retain stock 59.94p banks")
        report()
        sample(1, False)
        tick(5000, False)
        tick(24999, False)
        tick(25000, True)
        replay.passed.append(f"GUI {gui_rate} during native 59.94p construction: W6/S1 at 25 s")

        start()
        sample(2, True)
        replay.set(GUI+0xf18, gui_rate)
        report()
        tick(5000, False)
        tick(25999, False)
        tick(26000, True)
        replay.passed.append(f"GUI switches to {gui_rate} after genuine 59.94p append: W6/S2 at 26 s")

    start()
    tick(5999, False)
    tick(6249, True)
    replay.passed.append("last eligible snapshot and last timely cut preserve the 6 s code")
    for first_tick in (6000, 8000):
        start()
        tick(first_tick, False)
        tick(31999, False)
        tick(32000, True)
        replay.passed.append(f"first eligible timer event at {first_tick} ms misses the snapshot: 32 s")

    for late_ms in (6250, 7000, 29000):
        start()
        tick(5000, False)
        tick(late_ms, False)
        tick(31999, False)
        tick(32000, True)
        replay.passed.append(f"late cut at {late_ms} ms avoids aliasing another stage code: 32 s")

    start()
    replay.take(caller=0xe0b0c2b5)
    tick(31250, False)
    tick(32000, True)
    start()
    tick(33300, True)
    replay.passed.append("missed unconfirmed cut uses 32 s; a first event past the sentinel closes immediately")


def verify_capacity(replay, profile):
    layout(replay)
    for rate in RATES:
        recording(replay, rate, profile)
