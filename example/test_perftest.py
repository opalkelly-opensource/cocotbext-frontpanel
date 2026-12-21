# Copyright (c) 2026 Opal Kelly Incorporated
#
# Usage:
#   pytest -s                                 # run all modes (1-7)
#   python3 test_perftest.py <bandwidth_mode> # run a single mode (1-7)
#
# Equivalent Makefile usage:
#   make                                      # run all modes (1-7)
#   make <n>                                  # run mode n only
#
# Two unrelated things are called "mode" here, so this file keeps them apart:
# SIM_BWMODE 1-7 (bandwidth_mode) selects the okHost datapath configuration: the
# AXI and AXI-Stream bus widths (the SIM_BWMODE tables in perftest/perftest_top.v)
# and the clock frequency (the CLK_FREQUENCY_MHZ table in okHost.v, which the BFM reads).
# The data pattern each test sweeps internally is the pattern_mode, 0b000-0b111,
# and is unrelated to it.

import array
import enum
import os
from importlib.resources import files
from pathlib import Path

import cocotb
import pytest
from cocotb.handle import Force, Release
from cocotb.triggers import ReadWrite, RisingEdge
from cocotb.utils import get_sim_time
from cocotb_tools.runner import get_runner

from cocotbext.frontpanel import (
    AXIOperationError,
    AXITransferError,
    ErrorCode,
    FPGADataportAXI,
    FrontPanelError,
)

# =========================================================================
# AXI constants (shared across tests)
# =========================================================================
# AXI4-Lite registers are 32-bit by specification. Defined here rather than
# imported: the FrontPanel host API does not provide it, so a test written for
# hardware defines it too.
AXIL_REGISTER_BYTES = 4


# The AMBA AXI response encodings, carried on BRESP/RRESP. Defined here for the
# same reason: the FrontPanel host API does not provide it either.
class AXIxRESP(enum.IntEnum):
    Okay   = 0b00
    Exokay = 0b01
    Slverr = 0b10
    Decerr = 0b11


# =========================================================================
# AXI-Lite Register Map (shared across tests)
# =========================================================================
class AXIRegisters:
    CTRL           = 0x00000000
    THROTTLE_VALUE = 0x00000004
    FIXED_PATTERN  = 0x00000008
    ERR_STREAM     = 0x00000020
    ERR_FULL       = 0x00000024
    ERR_LITE       = 0x00000028
    PATTERN_SPACE  = 0x10000000


# =========================================================================
# AXI Transaction Calculation Helper
# =========================================================================
AXI_4K_BOUNDARY = 4096  # 4KB boundary constant

def calculate_expected_transaction_count(address: int, operation_length: int, burst_length: int, burst_size: int) -> int:
    full_burst_byte_count = burst_length * burst_size

    if operation_length <= 0 or full_burst_byte_count <= 0:
        return 0

    start_offset = address % AXI_4K_BOUNDARY
    frame_count = ((start_offset + operation_length) + (AXI_4K_BOUNDARY - 1)) // AXI_4K_BOUNDARY

    if frame_count == 1:
        retval = (operation_length + (full_burst_byte_count - 1)) // full_burst_byte_count
    else:
        initial_frame_bytes = AXI_4K_BOUNDARY - start_offset
        retval = (initial_frame_bytes + (full_burst_byte_count - 1)) // full_burst_byte_count
        retval += (frame_count - 2) * ((AXI_4K_BOUNDARY + (full_burst_byte_count - 1)) // full_burst_byte_count)
        final_frame_bytes = (start_offset + operation_length) % AXI_4K_BOUNDARY or AXI_4K_BOUNDARY
        retval += (final_frame_bytes + (full_burst_byte_count - 1)) // full_burst_byte_count

    return retval


# =========================================================================
# Pattern generation helpers (Python mirrors of pattern_gen.v)
# =========================================================================

def gen_counter_data(total_bytes, width_bytes):
    """Counter pattern: increments every 'width_bytes'."""
    data, count = bytearray(), 0
    while len(data) < total_bytes:
        data.extend(count.to_bytes(width_bytes, "little"))
        count = (count + 1) & ((1 << (width_bytes * 8)) - 1)
    return bytes(data[:total_bytes])


def gen_lfsr_data(total_bytes, width_bytes):
    """LFSR pattern using custom implementation."""
    width_bits = width_bytes * 8
    LFSR_POLYS = {
        8: [8, 6, 5, 4],
        32: [32, 22, 2, 1],
        64: [64, 63, 61, 60],
        128: [128, 126, 101, 99],
    }
    if width_bits not in LFSR_POLYS:
        raise ValueError(f"Unsupported LFSR width: {width_bits} bits")

    fpoly = LFSR_POLYS[width_bits]

    # Seed from incrementing bytes [1, 2, ..., width_bytes]
    state = int.from_bytes(bytes(range(1, width_bytes + 1)), "little")

    # Build list of tap bit positions: LSB (0) plus (n-t) for each t in fpoly[1:]
    tap_positions = [0]  # LSB (output bit)
    for t in fpoly[1:]:
        tap_positions.append(width_bits - t)

    data = bytearray()
    num_words = (total_bytes + width_bytes - 1) // width_bytes

    for _ in range(num_words):
        data.extend(state.to_bytes(width_bytes, "little"))
        # Compute feedback: XOR of all tapped bits
        feedback = 0
        for pos in tap_positions:
            feedback ^= (state >> pos) & 1
        # Shift right, insert feedback at MSB
        state = (state >> 1) | (feedback << (width_bits - 1))

    return bytes(data[:total_bytes])


def gen_walking_ones_data(total_bytes, width_bytes):
    """Walking 1's: rotates a single bit of '1' across each word."""
    data, word = bytearray(), 1
    for _ in range(total_bytes // width_bytes + 1):
        data.extend(word.to_bytes(width_bytes, "little"))
        word = ((word << 1) | (word >> (width_bytes * 8 - 1))) & ((1 << (width_bytes * 8)) - 1)
    return bytes(data[:total_bytes])


def gen_walking_zeros_data(total_bytes, width_bytes):
    """Walking 0's: rotates a single bit of '0' across each word."""
    data = bytearray()
    word = ((1 << (width_bytes * 8)) - 2)
    for _ in range(total_bytes // width_bytes + 1):
        data.extend(word.to_bytes(width_bytes, "little"))
        word = ((word << 1) | (word >> (width_bytes * 8 - 1))) & ((1 << (width_bytes * 8)) - 1)
    return bytes(data[:total_bytes])


def gen_hammer_data(total_bytes, width_bytes):
    """Hammer: alternates all 0's and all 1's per word."""
    data, toggle = bytearray(), False
    while len(data) < total_bytes:
        data.extend(bytes([0xFF if toggle else 0x00]) * width_bytes)
        toggle = not toggle
    return bytes(data[:total_bytes])


def gen_neighbor_data(total_bytes, width_bytes):
    """Neighbor pattern: shifting 0 through 1's, with interleaved zero words."""
    data = bytearray()
    width_bits = width_bytes * 8
    neighbor = ((1 << width_bits) - 2)
    while len(data) < total_bytes:
        data.extend(bytes([0x00]) * width_bytes)
        data.extend(neighbor.to_bytes(width_bytes, "little"))
        neighbor = ((neighbor << 1) | (neighbor >> (width_bits - 1))) & ((1 << width_bits) - 1)
    return bytes(data[:total_bytes])


def gen_half_a5_data(total_bytes, width_bytes):
    """Half 0x5 and half 0xA pattern per word."""
    if width_bytes == 1:
        word = bytes([0xA5])
    else:
        half = width_bytes // 2
        word = bytes([0x55] * half + [0xAA] * half)
    repeats = (total_bytes + width_bytes - 1) // width_bytes
    return (word * repeats)[:total_bytes]


def gen_fixed_pattern_data(total_bytes, width_bytes, pattern_word=0xDEADBEEF):
    """Fixed pattern repeated to fill total_bytes."""
    pattern_bytes = pattern_word.to_bytes(4, byteorder="little")
    word = (pattern_bytes * ((width_bytes + 3) // 4))[:width_bytes]
    repeats = (total_bytes + width_bytes - 1) // width_bytes
    return (word * repeats)[:total_bytes]


# =========================================================================
# Pattern mode configuration
# =========================================================================
PATTERN_MODES = {
    0b000: ("Counter",   gen_counter_data),
    0b001: ("LFSR",      gen_lfsr_data),
    0b010: ("Walking1s", gen_walking_ones_data),
    0b011: ("Walking0s", gen_walking_zeros_data),
    0b100: ("Hammer",    gen_hammer_data),
    0b101: ("Neighbor",  gen_neighbor_data),
    0b110: ("HalfA5",    gen_half_a5_data),
    0b111: ("Fixed",     gen_fixed_pattern_data),
}


# =========================================================================
# AXI-Lite register helpers
# =========================================================================
def bytes_to_registers(data):
    """Split a byte buffer into 32-bit little-endian AXI-Lite register values."""
    return [
        int.from_bytes(data[i : i + AXIL_REGISTER_BYTES], "little")
        for i in range(0, len(data), AXIL_REGISTER_BYTES)
    ]


def registers_to_bytes(registers):
    """Join 32-bit AXI-Lite register values into a little-endian byte buffer."""
    return b"".join(value.to_bytes(AXIL_REGISTER_BYTES, "little") for value in registers)


# =========================================================================
# Shared setup helpers
# =========================================================================
async def setup_axi_and_reset(dut):
    axi = FPGADataportAXI(dut.okHost_i)
    axifull  = axi.axi_full
    axilite  = axi.axi_lite
    axistream = axi.axi_stream
    await axifull.reset()
    await axilite.reset()
    await axistream.reset()
    return axi, axifull, axilite, axistream


async def configure_pattern(axilite, pattern_mode: int):
    if pattern_mode == 0b111:
        fixed_value = 0xDEADBEEF
        await axilite.write(AXIRegisters.FIXED_PATTERN, fixed_value)
        cocotb.log.info(f"Configured FIXED_PATTERN = 0x{fixed_value:08X}")

    ctrl_val = (pattern_mode << 2) | 0x1  # Set Reset bit
    await axilite.write(AXIRegisters.CTRL, ctrl_val)
    ctrl_val = (pattern_mode << 2) | 0x0  # Release Reset bit
    await axilite.write(AXIRegisters.CTRL, ctrl_val)

# =========================================================================
# AXI-Full Write Test
# =========================================================================
@cocotb.test()
async def test_axifull_write(dut):
    axi, axifull, axilite, _ = await setup_axi_and_reset(dut)
    operation_length = 512
    burst_length = 16
    timeout_milliseconds = 5.0

    for pattern_mode, (name, gen_pattern) in PATTERN_MODES.items():
        cocotb.log.info(f"\n=== AXI-Full Write: {name} ===")
        await configure_pattern(axilite, pattern_mode)

        word_width = axifull.datapath_width_byte_count
        data = gen_pattern(operation_length, width_bytes=word_width)
        address = 0x0000_0000

        stats = await axifull.write(address, data, burst_length, timeout_milliseconds)

        expected_transactions = calculate_expected_transaction_count(address, operation_length, burst_length, word_width)
        assert stats.transfer_byte_count == operation_length, f"{name} Byte count mismatch"
        assert stats.transaction_count == expected_transactions, f"{name} Transaction count mismatch (expected {expected_transactions}, got {stats.transaction_count})"

        err_val = await axilite.read(AXIRegisters.ERR_FULL)
        assert err_val == 0, f"{name} AXI-Full checker error ({err_val})"

        cocotb.log.info(f"--- Completed {name} AXI-Full Write successfully ---")


# =========================================================================
# AXI-Full Read Test
# =========================================================================
@cocotb.test()
async def test_axifull_read(dut):
    axi, axifull, axilite, _ = await setup_axi_and_reset(dut)
    operation_length = 512
    burst_length = 16
    timeout_milliseconds = 5.0

    for pattern_mode, (name, gen_pattern) in PATTERN_MODES.items():
        cocotb.log.info(f"\n=== AXI-Full Read: {name} ===")
        await configure_pattern(axilite, pattern_mode)

        word_width = axifull.datapath_width_byte_count
        expected = gen_pattern(operation_length, width_bytes=word_width)
        address = 0x0000_0000

        data = await axifull.read(address, operation_length, burst_length, timeout_milliseconds)
        assert data == expected, f"{name} AXI-Full data mismatch"
        assert len(data) == operation_length, f"{name} Byte count mismatch"

        cocotb.log.info(f"--- Completed {name} AXI-Full Read successfully ---")


# =========================================================================
# AXI-Lite Write Test
# =========================================================================
@cocotb.test()
async def test_axilite_write(dut):
    axi, _, axilite, _ = await setup_axi_and_reset(dut)
    register_count = 128
    timeout_milliseconds = 5.0

    for pattern_mode, (name, gen_pattern) in PATTERN_MODES.items():
        cocotb.log.info(f"\n=== AXI-Lite Write: {name} ===")
        await configure_pattern(axilite, pattern_mode)

        # AXI-Lite moves 32-bit registers. The pattern generator produces a
        # byte stream that is a whole number of 32-bit words; write_bulk accepts
        # it directly (a byte buffer whose length is a multiple of 4).
        pattern_bytes = gen_pattern(register_count * AXIL_REGISTER_BYTES, width_bytes=AXIL_REGISTER_BYTES)

        stats = await axilite.write_bulk(AXIRegisters.PATTERN_SPACE, pattern_bytes, timeout_milliseconds)
        assert stats.transfer_byte_count == register_count * AXIL_REGISTER_BYTES, f"{name} Byte count mismatch"
        assert stats.transaction_count == register_count, f"{name} Transaction count mismatch (expected {register_count}, got {stats.transaction_count})"

        err_val = await axilite.read(AXIRegisters.ERR_LITE)
        assert err_val == 0, f"{name} AXI-Lite checker error ({err_val})"

        cocotb.log.info(f"--- Completed {name} AXI-Lite Write successfully ---")


# =========================================================================
# AXI-Lite Read Test
# =========================================================================
@cocotb.test()
async def test_axilite_read(dut):
    axi, _, axilite, _ = await setup_axi_and_reset(dut)
    register_count = 128
    timeout_milliseconds = 5.0

    for pattern_mode, (name, gen_pattern) in PATTERN_MODES.items():
        cocotb.log.info(f"\n=== AXI-Lite Read: {name} ===")
        await configure_pattern(axilite, pattern_mode)

        # AXI-Lite moves 32-bit registers. The pattern generator produces a
        # byte stream, so build register_count registers' worth and group it.
        pattern_bytes = gen_pattern(register_count * AXIL_REGISTER_BYTES, width_bytes=AXIL_REGISTER_BYTES)
        expected = bytes_to_registers(pattern_bytes)

        registers = await axilite.read_bulk(AXIRegisters.PATTERN_SPACE, register_count, timeout_milliseconds)
        assert list(registers) == expected, f"{name} AXI-Lite data mismatch"

        cocotb.log.info(f"--- Completed {name} AXI-Lite Read successfully ---")


# =========================================================================
# AXI-Stream Write Test
# =========================================================================
@cocotb.test()
async def test_axistream_write(dut):
    axi, _, axilite, axistream = await setup_axi_and_reset(dut)
    operation_length = 512
    timeout_milliseconds = 5.0

    for pattern_mode, (name, gen_pattern) in PATTERN_MODES.items():
        cocotb.log.info(f"\n=== AXI-Stream Write: {name} ===")
        await configure_pattern(axilite, pattern_mode)

        word_width = axistream.write_datapath_width_byte_count
        data = gen_pattern(operation_length, width_bytes=word_width)

        transferred = await axistream.write(data, timeout_milliseconds)
        assert transferred == operation_length, f"{name} Byte count mismatch"

        err_val = await axilite.read(AXIRegisters.ERR_STREAM)
        assert err_val == 0, f"{name} AXI-Stream checker error ({err_val})"

        cocotb.log.info(f"--- Completed {name} AXI-Stream Write successfully ---")


# =========================================================================
# AXI-Stream Read Test
# =========================================================================
@cocotb.test()
async def test_axistream_read(dut):
    axi, _, axilite, axistream = await setup_axi_and_reset(dut)
    operation_length = 512
    timeout_milliseconds = 5.0

    for pattern_mode, (name, gen_pattern) in PATTERN_MODES.items():
        cocotb.log.info(f"\n=== AXI-Stream Read: {name} ===")
        await configure_pattern(axilite, pattern_mode)

        word_width = axistream.read_datapath_width_byte_count
        expected = gen_pattern(operation_length, width_bytes=word_width)

        data = await axistream.read(operation_length, timeout_milliseconds)
        assert data == expected, f"{name} AXI-Stream data mismatch"
        assert len(data) == operation_length, f"{name} Byte count mismatch"

        cocotb.log.info(f"--- Completed {name} AXI-Stream Read successfully ---")


# =========================================================================
# AXI-Full Burst Splitting Test
# =========================================================================
@cocotb.test()
async def test_axifull_burst_splitting(dut):
    """Verify AXI-Full burst-splitting behavior across 4KB boundary using LFSR pattern."""
    axi, axifull, axilite, _ = await setup_axi_and_reset(dut)

    # Only use LFSR mode for this test
    pattern_mode = 0b001
    name, gen_pattern = PATTERN_MODES[pattern_mode]

    operation_length = AXI_4K_BOUNDARY * 2
    burst_length = 16
    timeout_milliseconds = 5.0

    word_width = axifull.datapath_width_byte_count
    data = gen_pattern(operation_length, width_bytes=word_width)
    test_addresses = [
        AXI_4K_BOUNDARY - word_width,
        AXI_4K_BOUNDARY,
        AXI_4K_BOUNDARY + word_width,
    ]

    for address in test_addresses:
        cocotb.log.info(f"\n=== AXI-Full Burst Splitting: {name} at 0x{address:016X} ===")

        await configure_pattern(axilite, pattern_mode)

        stats = await axifull.write(address, data, burst_length, timeout_milliseconds)

        expected_transactions = calculate_expected_transaction_count(address, operation_length, burst_length, word_width)
        assert stats.transfer_byte_count == operation_length, f"{name} Byte count mismatch at 0x{address:016X}"
        assert stats.transaction_count == expected_transactions, (
            f"{name} Transaction count mismatch at 0x{address:016X} "
            f"(expected {expected_transactions}, got {stats.transaction_count})"
        )

        err_val = await axilite.read(AXIRegisters.ERR_FULL)
        assert err_val == 0, f"{name} AXI-Full checker error at 0x{address:016X} ({err_val})"

        cocotb.log.info(f"--- Completed {name} AXI-Full Burst Splitting at 0x{address:016X} successfully ---")


# =========================================================================
# AXI Gateware Timeout TransferByteCount Verification Test
# =========================================================================
@cocotb.test()
async def test_axi_gateware_timeout_transferbytecount(dut):
    """Induce gateware timeouts by halting Ready/Valid handshakes and verify TransferByteCount accuracy."""
    timeout_milliseconds = 0.005
    operation_length = 256
    burst_length = 16
    pattern_mode = 0b001  # LFSR mode
    name, gen_pattern = PATTERN_MODES[pattern_mode]

    axi, axifull, axilite, axistream = await setup_axi_and_reset(dut)

    # ------------------------------------------------------------
    # Coroutine to monitor and force a halt on Ready/Valid
    # ------------------------------------------------------------
    async def monitor_and_force(ready_sig, valid_sig, force_sig, handshake_limit):
        handshake_count = 0
        while True:
            await RisingEdge(dut.aclk)
            if ready_sig.value and valid_sig.value:
                handshake_count += 1
                if handshake_count >= handshake_limit:
                    await ReadWrite()
                    force_sig.value = Force(0)
                    cocotb.log.info(f"Forcing {force_sig._name} low after {handshake_count} handshakes")
                    break

    # ------------------------------------------------------------
    # Test Case Configuration Table
    # ------------------------------------------------------------
    # On a gateware timeout each operation raises: reads raise AXITransferError,
    # writes raise AXIOperationError (a subclass). Both carry transfer_byte_count.
    test_cases = [
        {
            "name": "AXI-Full Write",
            "ready": dut.perftest_core_i.perftest_logic_i.axi_full_checker_i.s_axi_wready,
            "valid": dut.perftest_core_i.perftest_logic_i.axi_full_checker_i.s_axi_wvalid,
            "force": dut.perftest_core_i.perftest_logic_i.axi_full_checker_i.s_axi_wready,
            "operation": lambda data: axifull.write(0x0, data, burst_length, timeout_milliseconds),
            "get_width": axifull.datapath_width_byte_count,
            "is_read": False,
        },
        {
            "name": "AXI-Full Read",
            "ready": dut.perftest_core_i.perftest_logic_i.axi_full_generator_i.s_axi_rready,
            "valid": dut.perftest_core_i.perftest_logic_i.axi_full_generator_i.s_axi_rvalid,
            "force": dut.perftest_core_i.perftest_logic_i.axi_full_generator_i.s_axi_rvalid,
            "operation": lambda length: axifull.read(0x0, length, burst_length, timeout_milliseconds),
            "get_width": axifull.datapath_width_byte_count,
            "is_read": True,
        },
        {
            "name": "AXI-Lite Write",
            "ready": dut.perftest_core_i.perftest_csr_i.s_axil_wready,
            "valid": dut.perftest_core_i.perftest_csr_i.s_axil_wvalid,
            "force": dut.perftest_core_i.perftest_csr_i.s_axil_wready,
            "operation": lambda data: axilite.write_bulk(AXIRegisters.PATTERN_SPACE, data, timeout_milliseconds),
            "get_width": AXIL_REGISTER_BYTES,
            "is_read": False,
        },
        {
            "name": "AXI-Lite Read",
            "ready": dut.perftest_core_i.perftest_csr_i.s_axil_rready,
            "valid": dut.perftest_core_i.perftest_csr_i.s_axil_rvalid,
            "force": dut.perftest_core_i.perftest_csr_i.s_axil_rvalid,
            "operation": lambda length: axilite.read_bulk(AXIRegisters.PATTERN_SPACE, length // AXIL_REGISTER_BYTES, timeout_milliseconds),
            "get_width": AXIL_REGISTER_BYTES,
            "is_read": True,
        },
        {
            "name": "AXI-Stream Write",
            "ready": dut.perftest_core_i.perftest_logic_i.axi_stream_checker_i.s_axis_tready,
            "valid": dut.perftest_core_i.perftest_logic_i.axi_stream_checker_i.s_axis_tvalid,
            "force": dut.perftest_core_i.perftest_logic_i.axi_stream_checker_i.s_axis_tready,
            "operation": lambda data: axistream.write(data, timeout_milliseconds),
            "get_width": axistream.write_datapath_width_byte_count,
            "is_read": False,
        },
        {
            "name": "AXI-Stream Read",
            "ready": dut.perftest_core_i.perftest_logic_i.axi_stream_generator_i.m_axis_tready,
            "valid": dut.perftest_core_i.perftest_logic_i.axi_stream_generator_i.m_axis_tvalid,
            "force": dut.perftest_core_i.perftest_logic_i.axi_stream_generator_i.m_axis_tvalid,
            "operation": lambda length: axistream.read(length, timeout_milliseconds),
            "get_width": axistream.read_datapath_width_byte_count,
            "is_read": True,
        },
    ]

    # ------------------------------------------------------------
    # Execute Tests
    # ------------------------------------------------------------
    for case in test_cases:
        cocotb.log.info(f"\n=== {case['name']} Gateware Timeout TransferByteCount Test ===")
        word_width = case["get_width"]

        for frac, label in zip([1/4, 2/4, 3/4], ["1/4", "1/2", "3/4"]):
            # Reset pattern for each test
            await configure_pattern(axilite, pattern_mode)

            handshake_limit = int((operation_length * frac) // word_width)
            transfer_expected = handshake_limit * word_width

            # Start monitor coroutine
            monitor_task = cocotb.start_soon(
                monitor_and_force(case["ready"], case["valid"], case["force"], handshake_limit)
            )

            raised = None
            try:
                if case["is_read"]:
                    await case["operation"](operation_length)
                else:
                    pattern = gen_pattern(operation_length, width_bytes=word_width)
                    await case["operation"](pattern)
            except AXITransferError as exc:  # AXIOperationError (writes) is a subclass
                raised = exc

            monitor_task.cancel()
            await monitor_task.complete
            case["force"].value = Release()

            # Verify timeout raised and carries the partial transfer count. The
            # host API discards partial read data on error, so no data is returned.
            assert raised is not None, f"{case['name']} ({label}) did not raise on timeout"
            assert raised.code == ErrorCode.GatewareTimeout, f"{case['name']} ({label}) wrong code ({raised.code})"
            assert raised.transfer_byte_count == transfer_expected, (
                f"{case['name']} ({label}) transfer_byte_count mismatch: "
                f"expected {transfer_expected}, got {raised.transfer_byte_count}"
            )

            cocotb.log.info(
                f"{case['name']} ({label} length) timed out after {handshake_limit} handshakes "
                f"({raised.transfer_byte_count} bytes recorded in transfer_byte_count)"
            )

        cocotb.log.info(f"--- Completed {case['name']} Timeout TransferByteCount Tests ---")


# =========================================================================
# AXI Gateware Timeout TransactionCount Verification Test
# =========================================================================
@cocotb.test()
async def test_axi_gateware_timeout_transactioncount(dut):
    """Induce gateware timeouts by halting BRESP handshakes and verify TransactionCount accuracy."""
    MAX_OUTSTANDING_TRANSACTIONS = 32
    timeout_milliseconds = 0.005
    burst_length = 16
    pattern_mode = 0b001  # LFSR mode
    name, gen_pattern = PATTERN_MODES[pattern_mode]

    axi, axifull, axilite, _ = await setup_axi_and_reset(dut)

    # ------------------------------------------------------------
    # Coroutine to monitor and force a halt on Ready/Valid
    # ------------------------------------------------------------
    async def monitor_and_force(ready_sig, valid_sig, force_sig, handshake_limit):
        handshake_count = 0
        while True:
            await RisingEdge(dut.aclk)
            if ready_sig.value and valid_sig.value:
                handshake_count += 1
                if handshake_count >= handshake_limit:
                    await ReadWrite()
                    force_sig.value = Force(0)
                    cocotb.log.info(f"Forcing {force_sig._name} low after {handshake_count} BRESP handshakes")
                    break

    # ------------------------------------------------------------
    # Test Case Configuration Table
    # ------------------------------------------------------------
    test_cases = [
        {
            "name": "AXI-Full Write",
            "ready": dut.perftest_core_i.perftest_logic_i.axi_full_checker_i.s_axi_bready,
            "valid": dut.perftest_core_i.perftest_logic_i.axi_full_checker_i.s_axi_bvalid,
            "force": dut.perftest_core_i.perftest_logic_i.axi_full_checker_i.s_axi_bvalid,
            "get_width": axifull.datapath_width_byte_count,
            "operation": lambda data: axifull.write(0x0, data, burst_length, timeout_milliseconds),
        },
        {
            "name": "AXI-Lite Write",
            "ready": dut.perftest_core_i.perftest_csr_i.s_axil_bready,
            "valid": dut.perftest_core_i.perftest_csr_i.s_axil_bvalid,
            "force": dut.perftest_core_i.perftest_csr_i.s_axil_bvalid,
            "get_width": AXIL_REGISTER_BYTES,
            "operation": lambda data: axilite.write_bulk(AXIRegisters.PATTERN_SPACE, data, timeout_milliseconds),
        },
    ]

    # ------------------------------------------------------------
    # Execute Tests
    # ------------------------------------------------------------
    for case in test_cases:
        cocotb.log.info(f"\n=== {case['name']} Gateware Timeout TransactionCount Test ===")
        word_width = case["get_width"]
        operation_length = MAX_OUTSTANDING_TRANSACTIONS * word_width * burst_length

        for frac, label in zip([1/4, 2/4, 3/4], ["1/4", "1/2", "3/4"]):
            await configure_pattern(axilite, pattern_mode)

            handshake_limit = int(MAX_OUTSTANDING_TRANSACTIONS * frac)
            transaction_expected = handshake_limit

            monitor_task = cocotb.start_soon(
                monitor_and_force(case["ready"], case["valid"], case["force"], handshake_limit)
            )

            pattern = gen_pattern(operation_length, width_bytes=word_width)
            raised = None
            try:
                await case["operation"](pattern)
            except AXIOperationError as exc:
                raised = exc

            monitor_task.cancel()
            await monitor_task.complete
            case["force"].value = Release()

            # Verify timeout raised and carries the partial transaction count.
            assert raised is not None, f"{case['name']} ({label}) did not raise on timeout"
            assert raised.code == ErrorCode.GatewareTimeout, f"{case['name']} ({label}) wrong code ({raised.code})"
            assert raised.statistics.transaction_count == transaction_expected, (
                f"{case['name']} ({label}) transaction_count mismatch: "
                f"expected {transaction_expected}, got {raised.statistics.transaction_count}"
            )

            cocotb.log.info(
                f"{case['name']} ({label} outstanding) timed out after {handshake_limit} BRESP handshakes "
                f"({transaction_expected} transactions recorded in TransactionCount)"
            )

        cocotb.log.info(f"--- Completed {case['name']} Timeout TransactionCount Tests ---")


# =========================================================================
# AXI Stall Injection and Backpressure Tests
# =========================================================================
# A sweep applies an increasingly aggressive stall source and asserts the
# transfer time grows strictly. The stall comes from the BFM (a per-channel
# bitmap that gates the BFM-driven valid/ready) or from the DUT throttle
# register, or from both at once.
NO_THROTTLE = 0b11111111111111111111111111111111
THROTTLE_PATTERNS = [
    ("ALL_ONES",       0b11111111111111111111111111111111),
    ("THREE_QUARTER",  0b11101110111011101110111011101110),
    ("HALF_STRIPE",    0b10101010101010101010101010101010),
    ("QUARTER_STRIPE", 0b10001000100010001000100010001000),
    ("EIGHTH_STRIPE",  0b10000000100000001000000010000000),
]
STALL_PERCENTS = [0, 25, 50, 75, 95]
STALL_PATTERN_BITS = 32  # bit length of the THROTTLE_PATTERNS stall patterns


async def apply_dut_throttle(axilite, pattern_mode, value):
    """Load the DUT throttle register and pulse the throttle-set control bit."""
    await axilite.write(AXIRegisters.THROTTLE_VALUE, value)
    await axilite.write(AXIRegisters.CTRL, (pattern_mode << 2) | 0x2)
    await axilite.write(AXIRegisters.CTRL, (pattern_mode << 2) | 0x0)


@cocotb.test()
async def test_axifull_stall(dut):
    """Verify BFM stall injection and DUT throttle backpressure for AXI-Full.

    Four sub-scenarios each sweep one stall source from none to heaviest and
    assert the transfer time grows strictly: BFM stall percent, BFM stall
    pattern, DUT throttle, then both at once."""
    axi, axifull, axilite, _ = await setup_axi_and_reset(dut)
    pattern_mode = 0b001  # LFSR mode
    name, gen_pattern = PATTERN_MODES[pattern_mode]
    operation_length = 512
    burst_length = 16
    timeout_milliseconds = 5.0
    address = 0x0000_0000
    word_width = axifull.datapath_width_byte_count
    data = gen_pattern(operation_length, width_bytes=word_width)
    expected_transactions = calculate_expected_transaction_count(
        address, operation_length, burst_length, word_width
    )
    times = [0.0] * 5

    # Reset the pattern, set the DUT throttle, run one swept AXI-Full write,
    # record its elapsed time, and verify the data. The caller sets the BFM
    # stall source before calling.
    async def step_write(step, throttle):
        await configure_pattern(axilite, pattern_mode)
        await apply_dut_throttle(axilite, pattern_mode, throttle)
        start = get_sim_time(unit="ns")
        stats = await axifull.write(address, data, burst_length, timeout_milliseconds)
        times[step] = get_sim_time(unit="ns") - start
        assert stats.transfer_byte_count == operation_length
        assert stats.transaction_count == expected_transactions
        err = await axilite.read(AXIRegisters.ERR_FULL)
        assert err == 0, "AXI-Full checker error"

    async def step_read(step, throttle):
        await configure_pattern(axilite, pattern_mode)
        await apply_dut_throttle(axilite, pattern_mode, throttle)
        start = get_sim_time(unit="ns")
        rdata = await axifull.read(address, operation_length, burst_length, timeout_milliseconds)
        times[step] = get_sim_time(unit="ns") - start
        assert rdata == data, "AXI-Full data mismatch"
        assert len(rdata) == operation_length
        err = await axilite.read(AXIRegisters.ERR_FULL)
        assert err == 0, "AXI-Full checker error"

    def verify_increasing(label):
        assert all(times[i] < times[i + 1] for i in range(4)), \
            f"{label}: transfer time not strictly increasing: {times}"

    # set_write_stall_percent / set_read_stall_percent: a stall density (0..100)
    # drives the gaps on the valid/ready the BFM sources.
    async def stall_percent():
        cocotb.log.info("\n--- AXI-Full WRITE stall: BFM percent | DUT throttle off ---")
        for i, percent in enumerate(STALL_PERCENTS):
            axifull.set_write_stall_percent(percent)
            await step_write(i, NO_THROTTLE)
            cocotb.log.info(f"  step {i}: BFM {percent}% -> {times[i]:.1f} ns")
        verify_increasing("AXI-Full Write BFM percent")
        axifull.set_write_stall_percent(0)

        cocotb.log.info("\n--- AXI-Full READ stall: BFM percent | DUT throttle off ---")
        for i, percent in enumerate(STALL_PERCENTS):
            axifull.set_read_stall_percent(percent)
            await step_read(i, NO_THROTTLE)
            cocotb.log.info(f"  step {i}: BFM {percent}% -> {times[i]:.1f} ns")
        verify_increasing("AXI-Full Read BFM percent")
        axifull.set_read_stall_percent(0)

    # set_write_stall_pattern / set_read_stall_pattern: an explicit bitmap places
    # each gap on the valid/ready the BFM sources.
    async def stall_pattern():
        cocotb.log.info("\n--- AXI-Full WRITE stall: BFM pattern | DUT throttle off ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            axifull.set_write_stall_pattern(pattern, STALL_PATTERN_BITS)
            await step_write(i, NO_THROTTLE)
            cocotb.log.info(f"  step {i}: {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Full Write BFM pattern")
        axifull.set_write_stall_percent(0)

        cocotb.log.info("\n--- AXI-Full READ stall: BFM pattern | DUT throttle off ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            axifull.set_read_stall_pattern(pattern, STALL_PATTERN_BITS)
            await step_read(i, NO_THROTTLE)
            cocotb.log.info(f"  step {i}: {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Full Read BFM pattern")
        axifull.set_read_stall_percent(0)

    # BFM stall stays off; the DUT throttle register drives the gaps on the
    # valid/ready the gateware sources. The two stall sources are independent.
    async def stall_dut_throttle():
        axifull.set_write_stall_percent(0)
        axifull.set_read_stall_percent(0)

        cocotb.log.info("\n--- AXI-Full WRITE stall: BFM off | DUT throttle ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            await step_write(i, pattern)
            cocotb.log.info(f"  step {i}: {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Full Write DUT throttle")

        cocotb.log.info("\n--- AXI-Full READ stall: BFM off | DUT throttle ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            await step_read(i, pattern)
            cocotb.log.info(f"  step {i}: {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Full Read DUT throttle")

    # Both ends sparse at once: BFM stall percent and DUT throttle together.
    async def stall_combined():
        cocotb.log.info("\n--- AXI-Full WRITE stall: BFM percent | DUT throttle ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            axifull.set_write_stall_percent(STALL_PERCENTS[i])
            await step_write(i, pattern)
            cocotb.log.info(f"  step {i}: BFM {STALL_PERCENTS[i]}% + DUT {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Full Write combined")
        axifull.set_write_stall_percent(0)

        cocotb.log.info("\n--- AXI-Full READ stall: BFM percent | DUT throttle ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            axifull.set_read_stall_percent(STALL_PERCENTS[i])
            await step_read(i, pattern)
            cocotb.log.info(f"  step {i}: BFM {STALL_PERCENTS[i]}% + DUT {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Full Read combined")
        axifull.set_read_stall_percent(0)

    cocotb.log.info("\n=== Test: AXI-Full Stall Injection ===")
    await stall_percent()
    await stall_pattern()
    await stall_dut_throttle()
    await stall_combined()
    axifull.set_write_stall_percent(0)
    axifull.set_read_stall_percent(0)
    cocotb.log.info("--- Completed AXI-Full Stall Test ---")


@cocotb.test()
async def test_axistream_stall(dut):
    """Verify BFM stall injection and DUT throttle backpressure for AXI-Stream.

    Four sub-scenarios each sweep one stall source from none to heaviest and
    assert the transfer time grows strictly: BFM stall percent, BFM stall
    pattern, DUT throttle, then both at once."""
    axi, _, axilite, axistream = await setup_axi_and_reset(dut)
    pattern_mode = 0b001  # LFSR mode
    name, gen_pattern = PATTERN_MODES[pattern_mode]
    operation_length = 512
    timeout_milliseconds = 5.0
    master_width = axistream.write_datapath_width_byte_count
    slave_width = axistream.read_datapath_width_byte_count
    write_data = gen_pattern(operation_length, width_bytes=master_width)
    read_expected = gen_pattern(operation_length, width_bytes=slave_width)
    times = [0.0] * 5

    # Reset the pattern, set the DUT throttle, run one swept AXI-Stream write,
    # record its elapsed time, and verify the data. The caller sets the BFM
    # stall source before calling.
    async def step_write(step, throttle):
        await configure_pattern(axilite, pattern_mode)
        await apply_dut_throttle(axilite, pattern_mode, throttle)
        start = get_sim_time(unit="ns")
        transferred = await axistream.write(write_data, timeout_milliseconds)
        times[step] = get_sim_time(unit="ns") - start
        assert transferred == operation_length
        err = await axilite.read(AXIRegisters.ERR_STREAM)
        assert err == 0, "AXI-Stream checker error"

    async def step_read(step, throttle):
        await configure_pattern(axilite, pattern_mode)
        await apply_dut_throttle(axilite, pattern_mode, throttle)
        start = get_sim_time(unit="ns")
        rdata = await axistream.read(operation_length, timeout_milliseconds)
        times[step] = get_sim_time(unit="ns") - start
        assert rdata == read_expected, "AXI-Stream data mismatch"
        assert len(rdata) == operation_length
        err = await axilite.read(AXIRegisters.ERR_STREAM)
        assert err == 0, "AXI-Stream checker error"

    def verify_increasing(label):
        assert all(times[i] < times[i + 1] for i in range(4)), \
            f"{label}: transfer time not strictly increasing: {times}"

    # set_write_stall_percent / set_read_stall_percent: a stall density (0..100)
    # drives the gaps on the valid/ready the BFM sources.
    async def stall_percent():
        cocotb.log.info("\n--- AXI-Stream WRITE stall: BFM percent | DUT throttle off ---")
        for i, percent in enumerate(STALL_PERCENTS):
            axistream.set_write_stall_percent(percent)
            await step_write(i, NO_THROTTLE)
            cocotb.log.info(f"  step {i}: BFM {percent}% -> {times[i]:.1f} ns")
        verify_increasing("AXI-Stream Write BFM percent")
        axistream.set_write_stall_percent(0)

        cocotb.log.info("\n--- AXI-Stream READ stall: BFM percent | DUT throttle off ---")
        for i, percent in enumerate(STALL_PERCENTS):
            axistream.set_read_stall_percent(percent)
            await step_read(i, NO_THROTTLE)
            cocotb.log.info(f"  step {i}: BFM {percent}% -> {times[i]:.1f} ns")
        verify_increasing("AXI-Stream Read BFM percent")
        axistream.set_read_stall_percent(0)

    # set_write_stall_pattern / set_read_stall_pattern: an explicit bitmap places
    # each gap on the valid/ready the BFM sources.
    async def stall_pattern():
        cocotb.log.info("\n--- AXI-Stream WRITE stall: BFM pattern | DUT throttle off ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            axistream.set_write_stall_pattern(pattern, STALL_PATTERN_BITS)
            await step_write(i, NO_THROTTLE)
            cocotb.log.info(f"  step {i}: {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Stream Write BFM pattern")
        axistream.set_write_stall_percent(0)

        cocotb.log.info("\n--- AXI-Stream READ stall: BFM pattern | DUT throttle off ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            axistream.set_read_stall_pattern(pattern, STALL_PATTERN_BITS)
            await step_read(i, NO_THROTTLE)
            cocotb.log.info(f"  step {i}: {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Stream Read BFM pattern")
        axistream.set_read_stall_percent(0)

    # BFM stall stays off; the DUT throttle register drives the gaps on the
    # valid/ready the gateware sources. The two stall sources are independent.
    async def stall_dut_throttle():
        axistream.set_write_stall_percent(0)
        axistream.set_read_stall_percent(0)

        cocotb.log.info("\n--- AXI-Stream WRITE stall: BFM off | DUT throttle ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            await step_write(i, pattern)
            cocotb.log.info(f"  step {i}: {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Stream Write DUT throttle")

        cocotb.log.info("\n--- AXI-Stream READ stall: BFM off | DUT throttle ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            await step_read(i, pattern)
            cocotb.log.info(f"  step {i}: {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Stream Read DUT throttle")

    # Both ends sparse at once: BFM stall percent and DUT throttle together.
    async def stall_combined():
        cocotb.log.info("\n--- AXI-Stream WRITE stall: BFM percent | DUT throttle ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            axistream.set_write_stall_percent(STALL_PERCENTS[i])
            await step_write(i, pattern)
            cocotb.log.info(f"  step {i}: BFM {STALL_PERCENTS[i]}% + DUT {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Stream Write combined")
        axistream.set_write_stall_percent(0)

        cocotb.log.info("\n--- AXI-Stream READ stall: BFM percent | DUT throttle ---")
        for i, (pattern_name, pattern) in enumerate(THROTTLE_PATTERNS):
            axistream.set_read_stall_percent(STALL_PERCENTS[i])
            await step_read(i, pattern)
            cocotb.log.info(f"  step {i}: BFM {STALL_PERCENTS[i]}% + DUT {pattern_name} -> {times[i]:.1f} ns")
        verify_increasing("AXI-Stream Read combined")
        axistream.set_read_stall_percent(0)

    cocotb.log.info("\n=== Test: AXI-Stream Stall Injection ===")
    await stall_percent()
    await stall_pattern()
    await stall_dut_throttle()
    await stall_combined()
    axistream.set_write_stall_percent(0)
    axistream.set_read_stall_percent(0)
    cocotb.log.info("--- Completed AXI-Stream Stall Test ---")


# =========================================================================
# AXI Unaligned Transfer Rejection Test
# =========================================================================
@cocotb.test()
async def test_axi_unaligned_transfer_rejection(dut):
    """Verify that unaligned address or length results in UnsupportedFeature for AXI-Full, AXI-Lite, and AXI-Stream."""
    axi, axifull, axilite, axistream = await setup_axi_and_reset(dut)
    timeout_milliseconds = 5.0
    operation_length = 512

    async def assert_rejects(coro_factory, msg):
        """An unaligned transfer raises FrontPanelError(UnsupportedFeature)."""
        try:
            await coro_factory()
            raised = None
        except FrontPanelError as exc:
            raised = exc
        assert raised is not None and raised.code == ErrorCode.UnsupportedFeature, msg

    # ---------------------------
    # AXI-Full: address and length alignment
    # ---------------------------
    full_word_width = axifull.datapath_width_byte_count
    if full_word_width == 1:
        cocotb.log.info("Skipping AXI-Full unaligned transfer check: width is 1 (always aligned).")
    else:
        cocotb.log.info("\n=== AXI-Full Unaligned Transfer Check ===")
        aligned_addr = 0x0000_0000
        misaligned_addr = aligned_addr + full_word_width // 2
        aligned_len = operation_length - (operation_length % full_word_width)
        misaligned_len = aligned_len + full_word_width // 2

        # Address misaligned
        data = bytes(aligned_len)
        await assert_rejects(
            lambda: axifull.write(misaligned_addr, data, 16, timeout_milliseconds),
            "AXI-Full did not reject misaligned address",
        )
        cocotb.log.info("AXI-Full misaligned address correctly rejected.")

        # Length misaligned
        data = bytes(misaligned_len)
        await assert_rejects(
            lambda: axifull.write(aligned_addr, data, 16, timeout_milliseconds),
            "AXI-Full did not reject misaligned length",
        )
        cocotb.log.info("AXI-Full misaligned length correctly rejected.")

    # ---------------------------
    # AXI-Lite: a register address must land on a 32-bit register boundary
    # ---------------------------
    cocotb.log.info("\n=== AXI-Lite Unaligned Transfer Check ===")
    register_count = 128
    misaligned_addr = AXIRegisters.PATTERN_SPACE + 2   # 2 bytes in, not a register boundary

    await assert_rejects(
        lambda: axilite.write_bulk(misaligned_addr, array.array("I", [0xDEADBEEF] * register_count), timeout_milliseconds),
        "AXI-Lite did not reject misaligned address",
    )
    cocotb.log.info("AXI-Lite misaligned address correctly rejected.")

    # ---------------------------
    # AXI-Stream: master and slave alignment
    # ---------------------------
    stream_master_width = axistream.write_datapath_width_byte_count
    stream_slave_width = axistream.read_datapath_width_byte_count

    cocotb.log.info("\n=== AXI-Stream Unaligned Transfer Check ===")

    # Stream Master (Write)
    if stream_master_width == 1:
        cocotb.log.info("Skipping AXI-Stream master unaligned transfer check: width is 1 (always aligned).")
    else:
        aligned_len = operation_length - (operation_length % stream_master_width)
        misaligned_len = aligned_len + stream_master_width // 2
        data = bytes(misaligned_len)
        await assert_rejects(
            lambda: axistream.write(data, timeout_milliseconds),
            "AXI-Stream master did not reject misaligned length",
        )
        cocotb.log.info("AXI-Stream master misaligned length correctly rejected.")

    # Stream Slave (Read)
    if stream_slave_width == 1:
        cocotb.log.info("Skipping AXI-Stream slave unaligned transfer check: width is 1 (always aligned).")
    else:
        aligned_len = operation_length - (operation_length % stream_slave_width)
        misaligned_len = aligned_len + stream_slave_width // 2
        await assert_rejects(
            lambda: axistream.read(misaligned_len, timeout_milliseconds),
            "AXI-Stream slave did not reject misaligned length",
        )
        cocotb.log.info("AXI-Stream slave misaligned length correctly rejected.")

    cocotb.log.info("--- Completed AXI Unaligned Transfer Rejection Test ---")

# =========================================================================
# AXI Response Error Injection Test
# =========================================================================
@cocotb.test()
async def test_axi_response_error_injection(dut):
    """Inject AXI BRESP/RRESP errors and verify API returns correct error codes for AXI-Full and AXI-Lite."""
    axi, axifull, axilite, _ = await setup_axi_and_reset(dut)
    timeout_milliseconds = 5.0
    operation_length = 512
    register_count = 128
    burst_length = 16

    test_cases = [
        {
            "name": "AXI-Full Write",
            "resp_signal": dut.perftest_core_i.perftest_logic_i.axi_full_checker_i.s_axi_bresp,
            "operation": lambda: axifull.write(0x0000_0000, bytes(operation_length), burst_length, timeout_milliseconds),
        },
        {
            "name": "AXI-Full Read",
            "resp_signal": dut.perftest_core_i.perftest_logic_i.axi_full_generator_i.s_axi_rresp,
            "operation": lambda: axifull.read(0x0000_0000, operation_length, burst_length, timeout_milliseconds),
        },
        {
            "name": "AXI-Lite Write",
            "resp_signal": dut.perftest_core_i.perftest_csr_i.s_axil_bresp,
            "operation": lambda: axilite.write_bulk(AXIRegisters.PATTERN_SPACE, array.array("I", [0xDEADBEEF] * register_count), timeout_milliseconds),
        },
        {
            "name": "AXI-Lite Read",
            "resp_signal": dut.perftest_core_i.perftest_csr_i.s_axil_rresp,
            "operation": lambda: axilite.read_bulk(AXIRegisters.PATTERN_SPACE, register_count, timeout_milliseconds),
        },
    ]

    error_mappings = [
        ("SLVERR", AXIxRESP.Slverr, ErrorCode.AXISlaveError),
        ("DECERR", AXIxRESP.Decerr, ErrorCode.AXIDecodeError),
    ]

    for case in test_cases:
        for err_name, resp_code, expected_error in error_mappings:
            cocotb.log.info(f"\n=== Injecting {err_name} into {case['name']} ===")

            case["resp_signal"].value = Force(resp_code)

            # The operation raises on the injected AXI slave/decode error.
            try:
                await case["operation"]()
                raised = None
            except FrontPanelError as exc:
                raised = exc

            assert raised is not None and raised.code == expected_error, (
                f"{case['name']} with {err_name} did not raise expected {expected_error} "
                f"(got {raised.code if raised else 'no exception'})"
            )
            cocotb.log.info(f"{case['name']} correctly raised {expected_error.name} for injected {err_name}.")

            case["resp_signal"].value = Release()

    cocotb.log.info("--- Completed AXI Response Error Injection Test ---")


# =========================================================================
# read_into / read_bulk_into: partial data retained in the caller's buffer
# =========================================================================
@cocotb.test()
async def test_axi_read_into_partial_data_on_timeout(dut):
    """On a gateware timeout, read_into / read_bulk_into leave the received bytes
    in the caller's buffer, valid up to AXITransferError.transfer_byte_count. The
    tail past the count is the caller's own pre-fill (zeros), not a sentinel."""
    timeout_milliseconds = 0.005
    operation_length = 256
    burst_length = 16
    pattern_mode = 0b001  # LFSR
    name, gen_pattern = PATTERN_MODES[pattern_mode]

    axi, axifull, axilite, axistream = await setup_axi_and_reset(dut)

    async def monitor_and_force(ready_sig, valid_sig, force_sig, handshake_limit):
        handshake_count = 0
        while True:
            await RisingEdge(dut.aclk)
            if ready_sig.value and valid_sig.value:
                handshake_count += 1
                if handshake_count >= handshake_limit:
                    await ReadWrite()
                    force_sig.value = Force(0)
                    break

    cases = [
        {
            "name": "AXI-Full read_into",
            "ready": dut.perftest_core_i.perftest_logic_i.axi_full_generator_i.s_axi_rready,
            "valid": dut.perftest_core_i.perftest_logic_i.axi_full_generator_i.s_axi_rvalid,
            "width": axifull.datapath_width_byte_count,
            "kind": "full",
        },
        {
            "name": "AXI-Lite read_bulk_into",
            "ready": dut.perftest_core_i.perftest_csr_i.s_axil_rready,
            "valid": dut.perftest_core_i.perftest_csr_i.s_axil_rvalid,
            "width": AXIL_REGISTER_BYTES,
            "kind": "lite",
        },
        {
            "name": "AXI-Stream read_into",
            "ready": dut.perftest_core_i.perftest_logic_i.axi_stream_generator_i.m_axis_tready,
            "valid": dut.perftest_core_i.perftest_logic_i.axi_stream_generator_i.m_axis_tvalid,
            "width": axistream.read_datapath_width_byte_count,
            "kind": "stream",
        },
    ]

    for case in cases:
        cocotb.log.info(f"\n=== {case['name']}: partial data on timeout ===")
        await configure_pattern(axilite, pattern_mode)
        word_width = case["width"]
        handshake_limit = (operation_length // 2) // word_width
        transfer_expected = handshake_limit * word_width
        expected_valid = gen_pattern(transfer_expected, width_bytes=word_width)

        monitor_task = cocotb.start_soon(
            monitor_and_force(case["ready"], case["valid"], case["valid"], handshake_limit)
        )

        # AXI-Lite bulk fills an array('I'); Full/Stream fill a bytearray. Both are
        # caller-allocated and zero-filled, so the tail past the count stays zero.
        if case["kind"] == "lite":
            buffer = array.array("I", [0] * (operation_length // AXIL_REGISTER_BYTES))
        else:
            buffer = bytearray(operation_length)

        raised = None
        try:
            if case["kind"] == "full":
                await axifull.read_into(0x0, buffer, burst_length, timeout_milliseconds)
            elif case["kind"] == "lite":
                await axilite.read_bulk_into(AXIRegisters.PATTERN_SPACE, buffer, timeout_milliseconds)
            else:
                await axistream.read_into(buffer, timeout_milliseconds)
        except AXITransferError as exc:
            raised = exc

        monitor_task.cancel()
        await monitor_task.complete
        case["valid"].value = Release()

        assert raised is not None, f"{case['name']} did not raise on timeout"
        assert raised.code == ErrorCode.GatewareTimeout, f"{case['name']} wrong code ({raised.code})"
        assert raised.transfer_byte_count == transfer_expected, (
            f"{case['name']} count mismatch: expected {transfer_expected}, got {raised.transfer_byte_count}"
        )

        if case["kind"] == "lite":
            # The word buffer holds the valid registers up to the count; rejoin as
            # bytes to compare against the byte-oriented expected pattern.
            valid_words = list(buffer[: transfer_expected // AXIL_REGISTER_BYTES])
            assert registers_to_bytes(valid_words) == expected_valid, f"{case['name']} partial data mismatch"
            tail = list(buffer[transfer_expected // AXIL_REGISTER_BYTES :])
            assert tail == [0] * len(tail), f"{case['name']} tail should be the caller's zero pre-fill"
        else:
            assert bytes(buffer[:transfer_expected]) == expected_valid, f"{case['name']} partial data mismatch"
            assert bytes(buffer[transfer_expected:]) == bytes(operation_length - transfer_expected), (
                f"{case['name']} tail should be the caller's zero pre-fill"
            )

        cocotb.log.info(f"{case['name']}: {transfer_expected} valid bytes retained in the caller buffer")

    cocotb.log.info("--- Completed read_into Partial Data Test ---")


@pytest.mark.parametrize("bandwidth_mode", [1, 2, 3, 4, 5, 6, 7])
def test_perftest_runner(bandwidth_mode):
    sim = os.getenv("SIM", "icarus")
    proj_path = Path(__file__).resolve().parent

    # okHost.v ships inside the installed cocotbext-frontpanel package, so resolve
    # it from there: the Verilog BFM then always matches the Python BFM you import,
    # and this example still builds when copied out of the repo.
    okhost_v = Path(str(files("cocotbext.frontpanel") / "okHost.v"))

    sources = [
        okhost_v,
        proj_path / "perftest/perftest_top.v",
        proj_path / "perftest/perftest_csr.v",
        proj_path / "perftest/perftest_core.v",
        proj_path / "perftest/perftest_logic/perftest_logic.v",
        proj_path / "perftest/perftest_logic/axi_full_checker.v",
        proj_path / "perftest/perftest_logic/axi_full_generator.v",
        proj_path / "perftest/perftest_logic/axi_stream_checker.v",
        proj_path / "perftest/perftest_logic/axi_stream_generator.v",
        proj_path / "perftest/perftest_logic/pattern_gen.v",
    ]

    build_dir = Path(f"sim_build_pytest_MODE_{bandwidth_mode}")

    runner = get_runner(sim)
    runner.build(
        sources=sources,
        hdl_toplevel="perftest_top",
        always=True,
        parameters={"SIM_BWMODE": bandwidth_mode},
        waves=True,
        build_dir=build_dir,
        clean=True,
    )

    runner.test(
        hdl_toplevel="perftest_top",
        test_module="test_perftest",
        waves=True,
        build_dir=build_dir,
    )


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        sys.exit("Usage: python3 test_perftest.py <bandwidth_mode>  (bandwidth_mode must be 1-7)")

    try:
        bandwidth_mode = int(sys.argv[1])
    except ValueError:
        sys.exit("Error: bandwidth_mode must be an integer between 1 and 7.")

    if not (1 <= bandwidth_mode <= 7):
        sys.exit("Error: bandwidth_mode must be between 1 and 7.")

    test_perftest_runner(bandwidth_mode)
