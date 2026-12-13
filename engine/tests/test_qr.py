"""qr.py against published QR values, and a read-back of the codes it makes."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import qr  # noqa: E402

# Format strings of level M, masks 0-7 (ISO/IEC 18004, table C.1).
LEVEL_M_FORMATS = ("101010000010010", "101000100100101", "101111001111100", "101101101001011",
                   "100010111111001", "100000011001110", "100111110010111", "100101010100000")


def test_format_bits_match_the_standard():
    assert [format(qr.format_bits(m), "015b") for m in range(8)] == list(LEVEL_M_FORMATS)


def test_reed_solomon_matches_the_hello_world_example():
    # "HELLO WORLD", version 1-M: the standard worked example.
    data = [32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17]
    assert qr.rs_remainder(data, qr.rs_divisor(10)) == [196, 35, 39, 119, 235, 215, 231, 226, 93, 23]


def test_capacities_match_the_standard():
    # Data codewords at level M, versions 1-10.
    assert [qr.data_codewords(v) for v in range(1, 11)] == [16, 28, 44, 64, 86, 108, 124, 154, 182, 216]


def test_alignment_positions():
    assert qr.alignment_positions(2) == [6, 18]
    assert qr.alignment_positions(7) == [6, 22, 38]
    assert qr.alignment_positions(10) == [6, 28, 50]


def read_back(grid: list[list[bool]]) -> str:
    """Decode a grid made by make_qr: format, mask, codewords, error correction check, byte mode."""
    size = len(grid)
    ver = (size - 17) // 4
    fmt = 0
    for i in range(15):  # second copy: bottom-left column then top-right row
        x, y = (8, size - 15 + i) if i >= 8 else (size - 1 - i, 8)
        fmt |= grid[y][x] << i
    assert fmt in [qr.format_bits(m) for m in range(8)], "format bits are not a level-M code"
    mask = [qr.format_bits(m) for m in range(8)].index(fmt)
    template = qr.Matrix(ver)
    template.draw_function_patterns()
    bits = []
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not template.function[y][x]:
                    bits.append(grid[y][x] ^ qr.MASKS[mask](x, y))
        right -= 2
    raw = qr.raw_modules(ver) // 8
    codewords = [int("".join(str(int(b)) for b in bits[i * 8:i * 8 + 8]), 2) for i in range(raw)]
    n_blocks, ecc_len = qr.NUM_BLOCKS[ver], qr.ECC_PER_BLOCK[ver]
    n_short, short_len = n_blocks - raw % n_blocks, raw // n_blocks
    blocks = [[] for _ in range(n_blocks)]
    it = iter(codewords)
    for i in range(short_len + 1):
        for j in range(n_blocks):
            if i != short_len - ecc_len or j >= n_short:
                blocks[j].append(next(it))
    data = []
    for j, blk in enumerate(blocks):
        # Every syndrome of a valid block is zero: the block polynomial vanishes at alpha^0..alpha^(e-1).
        alpha = 1
        for _ in range(ecc_len):
            acc = 0
            for c in blk:
                acc = qr.gf_mul(acc, alpha) ^ c
            assert acc == 0, f"block {j} fails its error correction check"
            alpha = qr.gf_mul(alpha, 2)
        data += blk[:len(blk) - ecc_len]
    stream = "".join(format(b, "08b") for b in data)
    assert stream[:4] == "0100", "not byte mode"
    count_bits = 8 if ver <= 9 else 16
    n = int(stream[4:4 + count_bits], 2)
    start = 4 + count_bits
    return bytes(int(stream[start + 8 * i:start + 8 * i + 8], 2) for i in range(n)).decode("utf-8")


@pytest.mark.parametrize("text", [
    "https://claude.ai/artifact/FkuGLtgm7MermDQ8RKS8MN",
    "a",
    "https://example.com/" + "x" * 150,  # several blocks, version 7+ with version information
])
def test_read_back(text):
    grid = qr.make_qr(text)
    assert read_back(grid) == text


def test_finder_patterns_in_three_corners():
    grid = qr.make_qr("https://claude.ai/artifact/FkuGLtgm7MermDQ8RKS8MN")
    size = len(grid)
    finder = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]
    for ox, oy in ((0, 0), (size - 7, 0), (0, size - 7)):
        got = ["".join("1" if grid[oy + y][ox + x] else "0" for x in range(7)) for y in range(7)]
        assert got == finder


def test_too_long_is_refused():
    with pytest.raises(ValueError):
        qr.make_qr("x" * 300)


def test_png(tmp_path):
    out = tmp_path / "q.png"
    assert qr.main(["https://claude.ai/artifact/x", str(out)]) == 0
    from PIL import Image
    assert Image.open(out).size[0] > 200
