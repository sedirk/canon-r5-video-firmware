"""Replay the native MP4 cut and sample-table reset without file I/O."""
# SPDX-License-Identifier: GPL-2.0-or-later
from r5_build import require


def verify_writer(replay, writer, priv, exfat_enabled):
    """Use the type 1 request already installed by the linked split replay."""
    import unicorn as uc
    from unicorn import arm_const as arm

    cpu = replay.m
    cut = replay.word(priv + 0x6ec)
    flags = (0, 1, 0) if exfat_enabled else (1, 0, 0)
    flag_addrs = [priv + offset for offset in (0x6c0, 0x6c4, 0x6c8)]

    def read_flags():
        return tuple(replay.word(addr) for addr in flag_addrs)

    require(replay.word(writer) == 1 and replay.word(writer + 0x20) == priv,
            "MP4 cut fixture must use the dispatched writer")
    require(replay.word(priv + 0x94) == 1 and replay.word(priv + 0x154) == 0
            and replay.word(priv + 0x6f4) == 0 and cut == 20
            and replay.word(priv + 0x74c) == 1 and read_flags() == flags,
            "MP4 cut fixture must retain the real exFAT type 1 request")

    # Seed the two banks independently. The new bank holds nonzero counters
    # to show that Canon resets them and restores the table bases.
    old_file, new_file, old_sample, new_sample, tables = (
        priv + offset for offset in (0x1000, 0x1200, 0x1400, 0x1600, 0x1800)
    )
    sizes, mapping, offsets = tables, tables + 0x100, tables + 0x200
    replay.set(priv + 8, 0x111, 0x222)
    replay.set(priv + 0x98, 6)  # Enter the native cut check with no queued chunks.
    replay.set(priv + 0x13c, old_file, new_file, old_sample, new_sample)
    replay.set(old_file + 0x60, 111)
    replay.set(old_sample + 0x74, 222)
    replay.set(new_file + 0x60, 333)
    replay.set(new_sample + 8, 444, 555)
    replay.set(new_sample + 0x70, *range(1, 11))
    replay.set(new_sample + 0x40, sizes)
    replay.set(new_sample + 0x5c, mapping)
    replay.set(new_sample + 0x64, offsets)
    replay.set(mapping, 0xabcdef01)
    replay.set(offsets, 0xabcdef02)

    def index_state(file_info, sample_info):
        return bytes(cpu.mem_read(file_info, 0xb8) + cpu.mem_read(sample_info, 0x98))

    old_index = index_state(old_file, old_sample)
    new_index = index_state(new_file, new_sample)
    handoffs = []

    def padding(m, addr, size, user):
        require(m.reg_read(arm.UC_ARM_REG_R0) == writer, "wrong writer preparing padding")
        m.reg_write(arm.UC_ARM_REG_R0, 4)
        m.reg_write(arm.UC_ARM_REG_R1, 0)
        m.reg_write(arm.UC_ARM_REG_PC, m.reg_read(arm.UC_ARM_REG_LR))

    def before_open(m, addr, size, user):
        # The following block would hand off the new file. Leave the native
        # epilogue to unwind and return so the replay also checks stack balance.
        handoffs.append(addr)
        m.reg_write(arm.UC_ARM_REG_PC, 0xe060f06b)

    def mux_frame(frame, expected):
        replay.set(priv + 0x68, frame, 0)
        cpu.reg_write(arm.UC_ARM_REG_R1, 0)
        cpu.reg_write(arm.UC_ARM_REG_R2, 0)
        handoffs.clear()
        require(replay.run(0xe060eb4c, writer) == 1, "MP4 cut replay return")
        require(handoffs == ([0xe060ee86] if expected else []),
                "MP4 cut reached the new file handoff at the wrong frame")
        require(replay.word(priv + 0x154) == int(expected) and
                read_flags() == ((0, 0, 0) if expected else flags),
                "MP4 cut changed the wrong slot or flag")
        require(replay.word(priv + 0x94) == 1 and replay.word(priv + 0x6ec) == cut
                and replay.word(priv + 0x74c) == 1,
                "MP4 cut changed filesystem, pending point or break type")
        require(index_state(old_file, old_sample) == old_index, "old MP4 index changed")
        if not expected:
            require(index_state(new_file, new_sample) == new_index,
                    "MP4 index changed before a cut")

    hooks = [
        cpu.hook_add(uc.UC_HOOK_CODE, padding, begin=0xe060e7b0, end=0xe060e7b0),
        cpu.hook_add(uc.UC_HOOK_CODE, before_open, begin=0xe060ee86, end=0xe060ee86),
    ]
    try:
        # Execute all of the mux decision, slot switch, SampleInfo and
        # FileInfo initialization. Logging and old-file write are simulated.
        with replay.returns({0xe080a2d4: 0, 0xe03a09ee: 0, 0xe07cd03e: 0}):
            mux_frame(cut - 1, False)
            mux_frame(cut, exfat_enabled)
    finally:
        for hook in hooks:
            cpu.hook_del(hook)

    replay.passed.append("MP4 mux retains the request and both index banks before the cut")
    if exfat_enabled:
        require(replay.word(new_sample + 8) == replay.word(new_sample + 12) == 0 and
                all(replay.word(new_sample + offset) == 0 for offset in range(0x70, 0x98, 4)),
                "Canon SampleInfo counters were not reset")
        require(replay.word(new_file + 0x60) == 0 and replay.word(new_file + 0x30) == sizes
                and replay.word(new_file + 0x28) == mapping and replay.word(new_file + 0x38) == offsets
                and replay.word(mapping) == replay.word(offsets) == 0,
                "Canon FileInfo reset did not restore fresh size, chunk mapping and offset tables")
        replay.passed.append("exFAT accepts type 1 at the cut, clears the flags and selects the next slot")
        replay.passed.append("native SampleInfo and FileInfo reset before new file handoff")
        # Completion is a separate, synthetic event. Exercise the real slot
        # bookkeeping and callback prefix, without claiming a real open/write.
        ctx = replay.word(priv + 0xbc4)
        old_handle, event = 0x11112222, priv + 0x2400
        next_handle = replay.word(priv + 0x744)
        replay.set(priv + 0x740, old_handle)
        replay.set(priv + 0x134, old_file)
        replay.set(old_file + 0x80, 0x1234)
        replay.set(event, 0)
        replay.set(ctx + 0x2298, 1)
        replay.set(ctx + 0x235c, 1)
        callbacks = []

        def completion(m, addr, size, user):
            callbacks.append(tuple(m.reg_read(reg) for reg in
                                   (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2)))

        def after_cleanup(m, addr, size, user):
            # Skip the storage notification and size queries after MVR reset.
            m.reg_write(arm.UC_ARM_REG_PC, 0xe036f0ed)

        start = cpu.hook_add(uc.UC_HOOK_CODE, completion, begin=0xe036f028, end=0xe036f028)
        end = cpu.hook_add(uc.UC_HOOK_CODE, after_cleanup, begin=0xe036f080, end=0xe036f080)
        try:
            cpu.reg_write(arm.UC_ARM_REG_R1, event)
            with replay.returns({0xe080a2d4: 0, 0xe080966c: 0}) as calls:
                replay.run(0xe0613848, writer)
        finally:
            cpu.hook_del(start)
            cpu.hook_del(end)
        require(callbacks == [(ctx, 0, old_handle)] and calls.count(0xe080966c) == 1 and
                replay.word(priv + 0x6f0) == replay.word(priv + 0x6f4) == 1 and
                replay.word(priv + 0x754) == old_handle and replay.word(priv + 0x758) == 0x1234 and
                replay.word(priv + 0x740) == 0 and replay.word(priv + 0x744) == next_handle and
                replay.word(priv + 0x74c) == 1, "type 1 file completion bookkeeping")
        require(all(replay.word(ctx + offset) == 0 for offset in
                    (0x2210, 0x2298, 0x2348, 0x234c, 0x235c, 0x2394)),
                "pending MVR request survived completion")
        replay.passed.append("synthetic completion advances both counts and clears the MVR request")
    else:
        replay.passed.append("original type 1 flag reaches no cut on exFAT")
