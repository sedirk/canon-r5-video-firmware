"""Bounded writer checks for the 25p ninety-minute candidate, using host memory."""
# SPDX-License-Identifier: GPL-3.0-or-later
import struct
from contextlib import contextmanager

from r5_build import require


# Observed on both stock 2.2.1 inputs. The two pool IDs share one bump arena.
STOCK_BYTES = (864000, 432000, 432000, 864000, 864000, 864000, 864000, 345600,
               32768, 864000, 576000, 108000, 3800, 249600)
FILE_POINTERS = (0x2c, 0x30, 0x34, 0x14, 0x18, 0x1c, 0x20, 0x24, 0x28, 0x10, 0x38, 0x3c, 0xc)
ARENA = 0x1000000
ARENA_BYTES = 2 * sum(STOCK_BYTES)
FOREIGN_BYTES = b"external"
LONG_BYTES = (136800*8, 136800*4, 108000*4, *(90300*8 for _ in range(4)), 345600,
              32768, 108000*8, 96000*8, 136800, 3800, 249600)
LONG_CAPS = (136800, 136800, 108000, 90300, 86400, 4095, 108000, 96000, 136800, 108000)
WRITER, PRIVATE = 0x80000, 0x90000
PARAMS, FILES, SAMPLES = (0x91000, 0x91200), (0x92000, 0x92200), (0x93000, 0x93200)


@contextmanager
def writer_arena(replay):
    mapped = (ARENA_BYTES + 2 * 4096 - 1) & ~4095
    replay.m.mem_map(ARENA, mapped)
    try:
        yield
    finally:
        replay.m.mem_unmap(ARENA, mapped)


def initialize(replay, *, rate=2500, gui_rate=None, gap_at=None, cluster_bytes=0):
    """Run Canon's parameter constructor, allocator and both index initializers.

    Supply the arena, OS lock, division service and debug logging. gap_at
    models one small external allocation between two genuine requests.
    """
    import unicorn as uc
    from r5_verify import GUI, LR, PC, R

    for address, length in ((PRIVATE, 0xc80), *((p, 0x100) for p in (*PARAMS, *SAMPLES, *FILES))):
        replay.m.mem_write(address, bytes(length))
    replay.set(0x171dc, GUI)
    replay.set(GUI+0x1f8, 0x14)
    replay.set(GUI+0xf10, 0, 0, rate if gui_rate is None else gui_rate, 0, 0, 3, 1, 0)
    replay.set(GUI+0x90, 0)
    replay.set(GUI+0xf9c, 0)
    replay.set(GUI+0x1dfc, 0)
    replay.set(0x9050, 0)
    replay.set(WRITER, 1)
    replay.set(WRITER+0x20, PRIVATE)
    replay.set(PRIVATE+0x8c, cluster_bytes)
    replay.set(PRIVATE+0x94, 1)
    replay.set(PRIVATE+0x134, *PARAMS, *FILES, *SAMPLES)
    replay.set(PRIVATE+0x198, 0xb0000, 0xb1000)
    replay.set(PRIVATE+0x1b8, 262144, 1)
    replay.set(PRIVATE+0x418, 3, 1)
    replay.set(PRIVATE+0x67c, 1)
    replay.set(PRIVATE+0xc50, 1)
    replay.set(PRIVATE+0x720, 1920, 1080)
    numerator, denominator = {2500: (25000, 1000), 2997: (30000, 1001),
                              5000: (50000, 1000), 5994: (60000, 1001)}[rate]
    replay.set(PRIVATE+0x738, numerator, int.from_bytes(b"avc1", "little"))
    replay.set(PRIVATE+0x354, denominator)
    registry, arena, semaphore = 0x95000, 0x95200, 0x95300
    initial_used = 13
    capacity = 16 + ARENA_BYTES + (len(FOREIGN_BYTES) if gap_at is not None else 0)
    replay.set(0x17b30, registry)
    replay.set(registry+0x124, arena)
    replay.set(registry+0x30, semaphore)
    replay.set(arena, 0x77724350, initial_used, capacity, ARENA)
    replay.m.mem_write(ARENA, b"\x5a" * capacity)
    requests, lengths = [], []
    held = False
    lock_calls = []

    def allocator_event(cpu, address, size, unused):
        nonlocal held
        a, b, c = (cpu.reg_read(reg) for reg in R[:3])
        if address == 0xe03a2a92:
            index = len(lengths) % 14
            require(not held and a == (13 if index < 13 else 14) and b == STOCK_BYTES[index]
                    and c == 8, "unexpected native allocation request")
            if len(lengths) == gap_at:
                consumed = replay.word(arena+4)
                replay.m.mem_write(ARENA+consumed, FOREIGN_BYTES)
                replay.set(arena+4, consumed+len(FOREIGN_BYTES))
            lengths.append(b)
            return
        if address == 0xe03a15dc:
            require(held and len(requests)+1 == len(lengths), "native allocation outside its lock")
            requests.append((cpu.reg_read(R[6]), lengths[-1]))
            return
        if address == 0xe0726bcc:
            quotient, remainder = divmod(a, b)
            cpu.reg_write(R[0], quotient)
            cpu.reg_write(R[1], remainder)
        else:
            require(a == semaphore and held == (address == 0xe0809fae), "invalid native arena lock")
            held = not held
            lock_calls.append(address)
            cpu.reg_write(R[0], 0)
        cpu.reg_write(PC, cpu.reg_read(LR))

    endpoints = (0xe03a2a92, 0xe03a15dc, 0xe0726bcc, 0xe0809f34, 0xe0809fae)
    handles = [replay.m.hook_add(uc.UC_HOOK_CODE, allocator_event, begin=a, end=a) for a in endpoints]
    try:
        with replay.returns({0xe080a2d4: 0, 0xe07cd03e: 0}):
            replay.run(0xe0612326, WRITER)
    finally:
        for handle in handles:
            replay.m.hook_del(handle)
    require(lock_calls == [0xe0809f34, 0xe0809fae]*28 and len(requests) == 28 and
            replay.word(arena+4) == capacity and requests[-1][0]+requests[-1][1] == ARENA+capacity,
            "unexpected allocation count or aggregate size")
    require(all((replay.word(sample+8),replay.word(sample+12)) == (262144, 1) for sample in SAMPLES),
            "native initialization changed the 64-bit media origin")
    for param in PARAMS:
        require(replay.m.mem_read(param, 4) == b"mp4 " and replay.m.mem_read(param+0x34, 4) == b"avc1"
                and replay.m.mem_read(param+0x3c, 4) == b"twos"
                and replay.word(param+0x20) == numerator and replay.word(param+0x24) == denominator
                and replay.word(param+0x44) == 48000, "incorrect native writer format")
    return requests


def check_bank(replay, requests, bank, enlarged, table_bytes=LONG_BYTES, counts=LONG_CAPS):
    """An independent allocation ledger, including both untouched pool-14 outputs."""
    original = requests[14*bank:14*bank+14]
    if enlarged:
        require(sum(STOCK_BYTES) == sum(table_bytes), "profile changes arena demand")
        base = original[0][0]
        expected = []
        for length in table_bytes:
            expected.append((base, length))
            base += length
        require(expected[-1] == original[-1], "changed final per-bank allocation")
    else:
        expected = original
    sample = SAMPLES[bank]
    caps = tuple(replay.word(sample + k) for k in range(0x14, 0x3c, 4))
    require(caps == (counts if enlarged else (108000,) * 10),
            f"incorrect bank {bank} published bounds: {caps}")
    file = FILES[bank]
    for i, field in enumerate(FILE_POINTERS):
        pointer = replay.word(sample + 0x3c + 4*i)
        require(pointer == replay.word(file + field) == expected[i][0],
                f"bank {bank} array {i} does not start at its granted address")
    require(replay.word(PRIVATE+0x178+16*bank) == expected[-1][0], "pool-14 buffer changed")
    return dict(expected[:-1])


def append_video(replay, param, info, samples, nbytes):
    from r5_verify import R, SP

    replay.set(SP, nbytes, 2, 3)  # non-sync sample, composition offset 3 * time delta
    for reg, value in ((1, info), (2, samples), (3, 1)):
        replay.m.reg_write(R[reg], value)
    return replay.run(0xe03d550c, param)


def verify_video_append(replay, param, info, samples, grants, frame=134999, last_run=89998):
    """Run the native writer at the final frame using previously verified grants.

    grants maps each array base to its granted byte length. All expected writes
    must lie inside the allocation before running the native writer.
    """
    offsets = replay.word(info + 0x2c)
    sizes = replay.word(info + 0x30)
    timing = replay.word(info + 0x38)
    dependencies = replay.word(info + 0x3c)
    for base, minimum in ((offsets, 8 * (frame + 1)), (sizes, 4 * (frame + 1)),
                          (timing, 8 * (last_run + 2)), (dependencies, frame + 1)):
        require(grants.get(base, 0) >= minimum, "native 90-minute append lacks actual backing")
    require(replay.word(samples + 0x14) > frame and replay.word(samples + 0x18) > frame
            and replay.word(samples + 0x30) > last_run + 1 and replay.word(samples + 0x34) > frame,
            "native 90-minute append lacks a published slot")

    nbytes, file_offset = 120243, 0x400005678
    replay.set(param + 0x0c, 3)  # regular reordered video with sample dependencies
    time_delta = replay.word(param + 0x24)
    replay.set(param + 0x9c, 0)
    replay.set(samples, 0)
    replay.set(samples + 8, file_offset, file_offset >> 32)
    replay.set(info + 0x60, frame, frame, 9000, last_run, frame)
    replay.m.mem_write(timing, struct.pack(">II", 1, 3 * time_delta))
    replay.m.mem_write(timing + 8 * last_run, struct.pack(">II", 2, 0))
    require(append_video(replay, param, info, samples, nbytes) == 0,
            "native writer rejected the last tested frame")
    require(replay.word(info + 0x60) == replay.word(info + 0x64) == replay.word(info + 0x70) == frame + 1
            and replay.word(info + 0x6c) == last_run + 1, "incorrect final native sample counts")
    require(bytes(replay.m.mem_read(offsets + 8 * frame, 8)) == struct.pack("<Q", file_offset)
            and bytes(replay.m.mem_read(sizes + 4 * frame, 4)) == struct.pack(">I", nbytes)
            and bytes(replay.m.mem_read(timing + 8 * (last_run + 1), 8)) == struct.pack(">II", 1, 3 * time_delta)
            and bytes(replay.m.mem_read(dependencies + frame, 1)) == bytes([8]),
            "incorrect native offset, size, CTTS or dependency entry")
    replay.passed.append(f"native writer stores frame {frame+1:,} and CTTS row {last_run+2:,} "
                         "inside the granted arrays")


def verify_layout(replay):
    # The production initializer runs unmodified allocation requests in both
    # banks. Exercise it repeatedly to exclude state surviving a re-initialization.
    for rate, gap_at, enlarge in ((2997, None, False), (2500, None, True),
                                  (2500, 4, False), (2500, 20, False), (2500, None, True)):
        requests = initialize(replay, rate=rate, gap_at=gap_at)
        for bank in range(2):
            grants = check_bank(replay, requests, bank, enlarge)
            if enlarge:
                require(replay.word(replay.word(FILES[bank]+0x38)) == 0
                        and replay.word(replay.word(FILES[bank]+0x28)) == 0,
                        "new CTTS and PCM tables were not initialized")
                verify_video_append(replay, PARAMS[bank], FILES[bank], SAMPLES[bank], grants)
        if gap_at is not None:
            require(bytes(replay.m.mem_read(requests[gap_at][0] - 8, 8)) == FOREIGN_BYTES,
                    "separate intervening allocation changed")
        replay.passed.append(f"28 stock requests, both index banks checked: rate={rate}, "
                             f"intervening allocation={gap_at}, 90-minute layout={enlarge}")

    requests = initialize(replay)
    # A new non-25p file on a reused bank gets its original bounds before
    # storing the first sample. An active 25p file must never be reinterpreted.
    for param, file, sample in zip(PARAMS, FILES, SAMPLES):
        require(replay.word(file+0x60) == 0, "not a fresh file")
    replay.set(PARAMS[0]+0x20, 30000, 1001)
    require(append_video(replay, PARAMS[0], FILES[0], SAMPLES[0], 65536) == 0
            and replay.word(FILES[0]+0x60) == 1, "fresh bank could not start an ordinary 29.97p file")
    check_bank(replay, requests, 0, False)
    check_bank(replay, requests, 1, True)
    require(append_video(replay, PARAMS[1], FILES[1], SAMPLES[1], 65536) == 0, "25p sample append")
    replay.set(PARAMS[1]+0x20, 30000, 1001)
    before = bytes(replay.m.mem_read(FILES[1], 0xb8) + replay.m.mem_read(SAMPLES[1], 0x98))
    require(append_video(replay, PARAMS[1], FILES[1], SAMPLES[1], 65536) == 1
            and before == bytes(replay.m.mem_read(FILES[1], 0xb8) + replay.m.mem_read(SAMPLES[1], 0x98)),
            "off-format sample altered an active extended bank")
    replay.passed.append("actual reused bank restores stock layout on first off-format sample; "
                         "active file rejects a mid-take change without touching its index")

    from r5_verify import GUI
    requests = initialize(replay)
    require(append_video(replay, PARAMS[0], FILES[0], SAMPLES[0], 65536) == 0,
            "could not begin 25p in the ordinary recording mode")
    replay.set(GUI+0x90, 2)
    for bank, enlarged in ((0, True), (1, False)):
        require(append_video(replay, PARAMS[bank], FILES[bank], SAMPLES[bank], 65536) == 0,
                "GUI changed while finishing the previous file or starting a fresh file")
        check_bank(replay, requests, bank, enlarged)
    replay.passed.append("existing 25p recording can finish after a GUI mode change; "
                         "the first sample of a different recording mode uses the original layout")
