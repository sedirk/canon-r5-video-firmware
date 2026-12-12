# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify the EOS R5 2.2.1 entry and copy with Unicorn 2.1.4.

Execution stops on arrival at the primary resident entry. This checks the
linked image's machine code on one emulated core. It leaves the real MMU,
secondary wake, firmware startup and camera behavior to separate validation.
"""

from importlib import import_module
from struct import unpack


PAGE_SIZE = 4096
ROM_SIZE = 64 * 1024 * 1024
ROM_CHECK_ADDRESS = 0xE0100000
ROM_CHECK_OFFSET = 0x100000
ROM_CHECK_SIZE = 0x40000
SECONDARY_MAILBOX = 0xDFFC4FA0
BOOT_SNAPSHOT_BYTES = 228
AUTOEXEC_BASE = 0x00800000


def _load_unicorn():
    try:
        engine = import_module("unicorn")
        arm = import_module("unicorn.arm_const")
    except (ImportError, OSError) as exc:
        raise RuntimeError("Install unicorn==2.1.4 in the active Python environment") from exc
    _check(engine.__version__ == "2.1.4", "Expected unicorn==2.1.4")
    return engine, arm


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _round_up(address):
    return (address + PAGE_SIZE - 1) & ~(PAGE_SIZE - 1)


def verify_entry(image: bytes, symbols: dict, data: bytes) -> list[str]:
    """Execute both loader entry modes and check resident bytes, BSS and mailbox."""
    _check(len(data) == ROM_SIZE, "Entry emulation requires a 64 MiB main ROM")
    base = symbols["_start"]
    start = symbols["_resident_start"]
    initialized_end = symbols["_resident_data_end"]
    bss = symbols["_bss_start"]
    reserved_end = symbols["_reserved_end"]
    entry = symbols["resident_entry"]
    secondary = symbols["secondary_trace_entry"]
    image_offset = symbols["_resident_load_offset"]
    snapshot = symbols["boot_mmu_early"]
    _check(base == AUTOEXEC_BASE and len(image) == symbols["_image_bytes"]
           and len(image) >= 32 and len(image) % 4 == 0, "Invalid staged image layout")
    _check(0x00100000 <= start < initialized_end <= bss < reserved_end <= 0x00300000,
           "Resident and BSS ranges are outside the expected RAM pool")
    _check(start <= entry < initialized_end and start <= secondary < initialized_end,
           "Primary or secondary entry is outside the resident image")
    _check(bss <= snapshot <= reserved_end - BOOT_SNAPSHOT_BYTES,
           "Early MMU snapshot is outside BSS")
    resident_bytes = initialized_end - start
    _check(0 < image_offset <= len(image) - resident_bytes,
           "Resident image is outside the staged file")

    uc, arm = _load_unicorn()
    expected_resident = image[image_offset:image_offset + resident_bytes]
    expected_rom_range = data[ROM_CHECK_OFFSET:ROM_CHECK_OFFSET + ROM_CHECK_SIZE]
    seed = bytes([0xA5]) * (reserved_end - start)
    scratch_start = start & ~(PAGE_SIZE - 1)
    scratch_size = _round_up(reserved_end) - scratch_start
    mailbox_page = SECONDARY_MAILBOX & ~(PAGE_SIZE - 1)
    snapshot_offset = snapshot - bss
    instruction_limit = 300_000 + 2 * (len(image) + len(seed))
    results = []

    for mode, address in (("ARM", base + 4), ("Thumb", base | 1)):
        cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        cpu.reg_write(arm.UC_ARM_REG_CPSR, 0x13)  # SVC
        cpu.mem_map(base, _round_up(len(image)))
        cpu.mem_write(base, image)
        cpu.mem_protect(base, _round_up(len(image)), uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        cpu.mem_map(scratch_start, scratch_size)
        cpu.mem_write(start, seed)
        cpu.mem_map(ROM_CHECK_ADDRESS, ROM_CHECK_SIZE)
        cpu.mem_write(ROM_CHECK_ADDRESS, expected_rom_range)
        cpu.mem_protect(ROM_CHECK_ADDRESS, ROM_CHECK_SIZE, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        cpu.mem_map(mailbox_page, PAGE_SIZE)
        try:
            cpu.emu_start(address, entry, count=instruction_limit)
        except uc.UcError as exc:
            raise RuntimeError(f"{mode} loader entry failed in Unicorn: {exc}") from exc
        _check(cpu.reg_read(arm.UC_ARM_REG_PC) == entry and cpu.reg_read(arm.UC_ARM_REG_CPSR) & 0x20,
               f"{mode} loader entry did not reach the primary Thumb resident entry")
        _check(bytes(cpu.mem_read(start, resident_bytes)) == expected_resident,
               f"{mode} loader entry did not copy all initialized resident bytes")
        bss_data = cpu.mem_read(bss, reserved_end - bss)
        _check(not any(bss_data[:snapshot_offset])
               and not any(bss_data[snapshot_offset + BOOT_SNAPSHOT_BYTES:]),
               f"{mode} loader entry did not clear BSS")
        target, = unpack("<I", cpu.mem_read(SECONDARY_MAILBOX, 4))
        _check(target == secondary, f"{mode} loader entry did not publish the secondary entry")
        results.append(f"{mode} entry copied resident bytes, cleared BSS and published the secondary mailbox")
    return results
