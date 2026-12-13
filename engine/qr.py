"""QR code of a quiz's link, so it can be opened on a phone by scanning the screen.

    python qr.py <quiz folder>      the link is `artifact` in its quiz.toml; writes <quiz>/qr.png
    python qr.py <url> [out.png]    any link; writes out.png (default qr.png in the current folder)

Prints the code to the terminal as well. Pure Python (Pillow only for the PNG): byte mode, error
correction level M, versions 1-10 (links up to 213 bytes), the mask with the lowest penalty.
"""
import sys
import tomllib
from pathlib import Path

# Per version 1..10 (index 0 unused), error correction level M.
ECC_PER_BLOCK = (None, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26)
NUM_BLOCKS = (None, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5)
MAX_VERSION = 10
LEVEL_M_FORMAT = 0  # the two format bits of level M


def gf_mul(x: int, y: int) -> int:
    """Multiply in GF(2^8) modulo x^8 + x^4 + x^3 + x^2 + 1."""
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def rs_divisor(degree: int) -> list[int]:
    """Coefficients of the generator polynomial, highest power first, leading 1 dropped."""
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = gf_mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = gf_mul(root, 0x02)
    return result


def rs_remainder(data: list[int], divisor: list[int]) -> list[int]:
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i, coef in enumerate(divisor):
            result[i] ^= gf_mul(coef, factor)
    return result


def raw_modules(ver: int) -> int:
    """Modules left for data and error correction once the function patterns are drawn."""
    result = (16 * ver + 128) * ver + 64
    if ver >= 2:
        n = ver // 7 + 2
        result -= (25 * n - 10) * n - 55
        if ver >= 7:
            result -= 36
    return result


def data_codewords(ver: int) -> int:
    return raw_modules(ver) // 8 - ECC_PER_BLOCK[ver] * NUM_BLOCKS[ver]


def alignment_positions(ver: int) -> list[int]:
    if ver == 1:
        return []
    n = ver // 7 + 2
    step = (ver * 8 + n * 3 + 5) // (n * 4 - 4) * 2
    result = [6]
    pos = ver * 4 + 17 - 7
    while len(result) < n:
        result.insert(1, pos)
        pos -= step
    return result


def format_bits(mask: int) -> int:
    data = LEVEL_M_FORMAT << 3 | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return (data << 10 | rem) ^ 0x5412


def encode_data(payload: bytes) -> tuple[int, list[int]]:
    """Choose the smallest version, return it and the data codewords with padding."""
    for ver in range(1, MAX_VERSION + 1):
        count_bits = 8 if ver <= 9 else 16
        capacity = data_codewords(ver) * 8
        if 4 + count_bits + 8 * len(payload) <= capacity:
            break
    else:
        raise ValueError(f"link too long for a version-{MAX_VERSION} QR code: {len(payload)} bytes")
    bits: list[int] = []

    def put(value: int, n: int) -> None:
        bits.extend((value >> i) & 1 for i in reversed(range(n)))

    put(0b0100, 4)  # byte mode
    put(len(payload), count_bits)
    for b in payload:
        put(b, 8)
    put(0, min(4, capacity - len(bits)))  # terminator
    put(0, -len(bits) % 8)
    codewords = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(codewords) < capacity // 8:
        codewords.append(pad)
        pad ^= 0xEC ^ 0x11
    return ver, codewords


def add_ecc_and_interleave(ver: int, data: list[int]) -> list[int]:
    n_blocks, ecc_len = NUM_BLOCKS[ver], ECC_PER_BLOCK[ver]
    raw = raw_modules(ver) // 8
    n_short = n_blocks - raw % n_blocks
    short_len = raw // n_blocks
    divisor = rs_divisor(ecc_len)
    blocks, k = [], 0
    for i in range(n_blocks):
        dat = data[k:k + short_len - ecc_len + (0 if i < n_short else 1)]
        k += len(dat)
        ecc = rs_remainder(dat, divisor)
        if i < n_short:
            dat = dat + [0]  # placeholder, skipped below
        blocks.append(dat + ecc)
    result = []
    for i in range(len(blocks[0])):
        for j, blk in enumerate(blocks):
            if i != short_len - ecc_len or j >= n_short:
                result.append(blk[i])
    return result


MASKS = (
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
)


class Matrix:
    def __init__(self, ver: int):
        self.ver = ver
        self.size = ver * 4 + 17
        self.dark = [[False] * self.size for _ in range(self.size)]
        self.function = [[False] * self.size for _ in range(self.size)]

    def set_function(self, x: int, y: int, dark: bool) -> None:
        self.dark[y][x] = dark
        self.function[y][x] = True

    def draw_function_patterns(self) -> None:
        size = self.size
        for i in range(size):  # timing
            self.set_function(6, i, i % 2 == 0)
            self.set_function(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):  # finders with separators
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < size and 0 <= y < size:
                        self.set_function(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        pos = alignment_positions(self.ver)
        last = len(pos) - 1
        for i, ax in enumerate(pos):
            for j, ay in enumerate(pos):
                if (i, j) in ((0, 0), (0, last), (last, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.set_function(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)
        self.draw_format(0)  # reserves the area; redrawn with the chosen mask
        if self.ver >= 7:
            rem = self.ver
            for _ in range(12):
                rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
            bits = self.ver << 12 | rem
            for i in range(18):
                bit = (bits >> i) & 1 == 1
                a, b = size - 11 + i % 3, i // 3
                self.set_function(a, b, bit)
                self.set_function(b, a, bit)

    def draw_format(self, mask: int) -> None:
        bits = format_bits(mask)
        size = self.size

        def bit(i: int) -> bool:
            return (bits >> i) & 1 == 1

        for i in range(6):
            self.set_function(8, i, bit(i))
        self.set_function(8, 7, bit(6))
        self.set_function(8, 8, bit(7))
        self.set_function(7, 8, bit(8))
        for i in range(9, 15):
            self.set_function(14 - i, 8, bit(i))
        for i in range(8):
            self.set_function(size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.set_function(8, size - 15 + i, bit(i))
        self.set_function(8, size - 8, True)  # the dark module

    def draw_codewords(self, codewords: list[int]) -> None:
        size, i = self.size, 0
        right = size - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(size):
                for j in range(2):
                    x = right - j
                    upward = ((right + 1) & 2) == 0
                    y = size - 1 - vert if upward else vert
                    if not self.function[y][x] and i < len(codewords) * 8:
                        self.dark[y][x] = (codewords[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
            right -= 2

    def apply_mask(self, mask: int) -> None:
        test = MASKS[mask]
        for y in range(self.size):
            for x in range(self.size):
                if not self.function[y][x] and test(x, y):
                    self.dark[y][x] = not self.dark[y][x]

    def penalty(self) -> int:
        size, grid = self.size, self.dark
        score = 0
        lines = [row for row in grid] + [[grid[y][x] for y in range(size)] for x in range(size)]
        finder_like = ("10111010000", "00001011101")
        for line in lines:
            run = 1
            for a, b in zip(line, line[1:]):
                if a == b:
                    run += 1
                else:
                    score += 3 + run - 5 if run >= 5 else 0
                    run = 1
            score += 3 + run - 5 if run >= 5 else 0
            text = "".join("1" if v else "0" for v in line)
            score += 40 * sum(text.count(p) for p in finder_like)
        for y in range(size - 1):
            for x in range(size - 1):
                if grid[y][x] == grid[y][x + 1] == grid[y + 1][x] == grid[y + 1][x + 1]:
                    score += 3
        dark = sum(map(sum, grid))
        score += int(abs(dark * 100 / size ** 2 - 50) // 5) * 10
        return score


def make_qr(text: str) -> list[list[bool]]:
    """The module grid (True = dark), without the quiet zone."""
    ver, data = encode_data(text.encode("utf-8"))
    codewords = add_ecc_and_interleave(ver, data)
    best = None
    for mask in range(8):
        m = Matrix(ver)
        m.draw_function_patterns()
        m.draw_codewords(codewords)
        m.apply_mask(mask)
        m.draw_format(mask)
        score = m.penalty()
        if best is None or score < best[0]:
            best = (score, m)
    return best[1].dark


def to_text(grid: list[list[bool]], quiet: int = 2) -> str:
    """Two rows per line with half blocks. Light modules are printed as filled blocks, so the code
    reads right on a dark terminal (light text on a dark background); the PNG is the reliable copy."""
    size = len(grid) + 2 * quiet

    def light(x: int, y: int) -> bool:
        gx, gy = x - quiet, y - quiet
        inside = 0 <= gx < len(grid) and 0 <= gy < len(grid) and 0 <= y < size
        return not (inside and grid[gy][gx])

    lines = []
    for y in range(0, size, 2):
        chars = []
        for x in range(size):
            top, bottom = light(x, y), light(x, y + 1) if y + 1 < size else True
            chars.append({(True, True): "█", (True, False): "▀", (False, True): "▄",
                          (False, False): " "}[(top, bottom)])
        lines.append("".join(chars))
    return "\n".join(lines)


def to_png(grid: list[list[bool]], path: Path, scale: int = 10, quiet: int = 4) -> None:
    from PIL import Image

    size = (len(grid) + 2 * quiet) * scale
    img = Image.new("L", (size, size), 255)
    px = img.load()
    for y, row in enumerate(grid):
        for x, dark in enumerate(row):
            if dark:
                for dy in range(scale):
                    for dx in range(scale):
                        px[(x + quiet) * scale + dx, (y + quiet) * scale + dy] = 0
    img.save(path)


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    target = Path(argv[0])
    if target.is_dir():
        cfg = tomllib.loads((target / "quiz.toml").read_text(encoding="utf-8"))
        url = cfg.get("artifact", "")
        if not url:
            print(f"ERROR: no artifact link in {target / 'quiz.toml'}; publish the quiz first")
            return 1
        out = target / "qr.png"
    else:
        url = argv[0]
        out = Path(argv[1]) if len(argv) > 1 else Path("qr.png")
    grid = make_qr(url)
    to_png(grid, out)
    sys.stdout.reconfigure(encoding="utf-8")
    print(to_text(grid))
    print(f"{url}\nQR code: {out.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
