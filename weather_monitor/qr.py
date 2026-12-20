"""Small pure-Python QR code encoder for short URLs.

Byte mode, error correction level M, versions 1 to 10. The encoder follows
the ISO/IEC 18004 layout: finder, timing and alignment patterns, Reed-Solomon
error correction, block interleaving, data masks and format/version bits.
"""
from __future__ import annotations

from PIL import Image

# Version tables (index 0 = version 1). Error correction level M.
_TOTAL_CODEWORDS = (26, 44, 70, 100, 134, 172, 196, 242, 292, 346)
# Each entry: (ecc codewords per block, ((block count, data codewords), ...))
_BLOCKS_M = (
    (10, ((1, 16),)),
    (16, ((1, 28),)),
    (26, ((1, 44),)),
    (18, ((2, 32),)),
    (24, ((2, 43),)),
    (16, ((4, 27),)),
    (18, ((4, 31),)),
    (22, ((2, 38), (2, 39))),
    (22, ((3, 36), (2, 37))),
    (26, ((4, 43), (1, 44))),
)
_ALIGNMENT = (
    (),
    (6, 18),
    (6, 22),
    (6, 26),
    (6, 30),
    (6, 34),
    (6, 22, 38),
    (6, 24, 42),
    (6, 26, 46),
    (6, 28, 50),
)
_ECL_M_BITS = 0  # Format bits for error correction level M.


def _gf_mul(x: int, y: int) -> int:
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z & 0xFF


def _rs_divisor(degree: int) -> list[int]:
    result = [0] * degree
    result[degree - 1] = 1
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _gf_mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _gf_mul(root, 2)
    return result


def _rs_remainder(data: bytes | list[int], divisor: list[int]) -> list[int]:
    result = [0] * len(divisor)
    for value in data:
        factor = value ^ result.pop(0)
        result.append(0)
        for i, coef in enumerate(divisor):
            result[i] ^= _gf_mul(coef, factor)
    return result


def _data_capacity(version: int) -> int:
    _ecc, groups = _BLOCKS_M[version - 1]
    return sum(count * length for count, length in groups)


def _encode_data(payload: bytes) -> tuple[int, list[int]]:
    """Return (version, data codewords with padding)."""
    for version in range(1, len(_TOTAL_CODEWORDS) + 1):
        count_bits = 8 if version < 10 else 16
        needed_bits = 4 + count_bits + len(payload) * 8
        capacity_bits = _data_capacity(version) * 8
        if needed_bits <= capacity_bits:
            break
    else:
        raise ValueError("QR text is too long (maximum 10 versions, level M)")

    bits: list[int] = []

    def append(value: int, length: int) -> None:
        for i in range(length - 1, -1, -1):
            bits.append((value >> i) & 1)

    append(0b0100, 4)              # Byte mode indicator.
    append(len(payload), count_bits)  # Character count.
    for value in payload:
        append(value, 8)
    append(0, min(4, capacity_bits - len(bits)))  # Terminator.
    while len(bits) % 8:
        bits.append(0)
    data = bytearray()
    for i in range(0, len(bits), 8):
        byte = 0
        for bit in bits[i:i + 8]:
            byte = (byte << 1) | bit
        data.append(byte)
    pad = (0xEC, 0x11)
    index = 0
    while len(data) < _data_capacity(version):
        data.append(pad[index % 2])
        index += 1
    return version, list(data)


def _add_ecc(data: list[int], version: int) -> list[int]:
    ecc_len, groups = _BLOCKS_M[version - 1]
    divisor = _rs_divisor(ecc_len)
    blocks: list[list[int]] = []
    ecc_blocks: list[list[int]] = []
    offset = 0
    for count, length in groups:
        for _ in range(count):
            block = data[offset:offset + length]
            offset += length
            blocks.append(block)
            ecc_blocks.append(_rs_remainder(block, divisor))
    out: list[int] = []
    max_data = max(len(block) for block in blocks)
    for i in range(max_data):
        for block in blocks:
            if i < len(block):
                out.append(block[i])
    for i in range(ecc_len):
        for block in ecc_blocks:
            out.append(block[i])
    expected = _TOTAL_CODEWORDS[version - 1]
    if len(out) != expected:
        raise RuntimeError(f"QR codeword count mismatch: {len(out)} != {expected}")
    return out


def _draw_function_patterns(version: int) -> tuple[list[list[bool]], list[list[bool]]]:
    size = 17 + 4 * version
    modules = [[False] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(x: int, y: int, dark: bool) -> None:
        if 0 <= x < size and 0 <= y < size:
            modules[y][x] = bool(dark)
            is_func[y][x] = True

    # Finder patterns with separators.
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                dist = max(abs(dx), abs(dy))
                set_func(cx + dx, cy + dy, dist != 2 and dist != 4)

    # Timing patterns (between the finder separators).
    for i in range(8, size - 8):
        set_func(6, i, i % 2 == 0)
        set_func(i, 6, i % 2 == 0)

    # Alignment patterns.
    positions = _ALIGNMENT[version - 1]
    for i, cy in enumerate(positions):
        for j, cx in enumerate(positions):
            if (i == 0 and j == 0) or (i == 0 and j == len(positions) - 1) \
                    or (i == len(positions) - 1 and j == 0):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    dist = max(abs(dx), abs(dy))
                    set_func(cx + dx, cy + dy, dist != 1)

    # Reserve format area (draw dummy bits; real bits are added later).
    _draw_format_bits(modules, is_func, size, 0)
    # Version information for versions 7 and up.
    if version >= 7:
        rem = version
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        bits = (version << 12) | rem
        for i in range(18):
            bit = bool((bits >> i) & 1)
            a = size - 11 + i % 3
            b = i // 3
            set_func(a, b, bit)
            set_func(b, a, bit)
    return modules, is_func


def _draw_format_bits(modules: list[list[bool]], is_func: list[list[bool]], size: int,
                      mask: int) -> None:
    data = (_ECL_M_BITS << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    bits = ((data << 10) | rem) ^ 0x5412

    def set_bit(x: int, y: int, bit: int) -> None:
        modules[y][x] = bool(bit)
        is_func[y][x] = True

    bit = lambda i: (bits >> i) & 1  # noqa: E731
    for i in range(6):
        set_bit(8, i, bit(i))
    set_bit(8, 7, bit(6))
    set_bit(8, 8, bit(7))
    set_bit(7, 8, bit(8))
    for i in range(9, 15):
        set_bit(14 - i, 8, bit(i))
    for i in range(8):
        set_bit(size - 1 - i, 8, bit(i))
    for i in range(8, 15):
        set_bit(8, size - 15 + i, bit(i))
    set_bit(8, size - 8, 1)  # Dark module.


def _place_codewords(modules: list[list[bool]], is_func: list[list[bool]],
                     codewords: list[int]) -> None:
    size = len(modules)
    bits: list[int] = []
    for byte in codewords:
        for shift in range(7, -1, -1):
            bits.append((byte >> shift) & 1)
    index = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                upward = ((right + 1) & 2) == 0
                y = size - 1 - vert if upward else vert
                if not is_func[y][x]:
                    modules[y][x] = bool(bits[index]) if index < len(bits) else False
                    index += 1
        right -= 2


def _mask_bit(mask: int, x: int, y: int) -> bool:
    if mask == 0:
        return (x + y) % 2 == 0
    if mask == 1:
        return y % 2 == 0
    if mask == 2:
        return x % 3 == 0
    if mask == 3:
        return (x + y) % 3 == 0
    if mask == 4:
        return (x // 3 + y // 2) % 2 == 0
    if mask == 5:
        return (x * y) % 2 + (x * y) % 3 == 0
    if mask == 6:
        return ((x * y) % 2 + (x * y) % 3) % 2 == 0
    return ((x + y) % 2 + (x * y) % 3) % 2 == 0


def _apply_mask(base: list[list[bool]], is_func: list[list[bool]], mask: int) -> list[list[bool]]:
    size = len(base)
    out = [row[:] for row in base]
    for y in range(size):
        for x in range(size):
            if not is_func[y][x] and _mask_bit(mask, x, y):
                out[y][x] = not out[y][x]
    return out


def _penalty(modules: list[list[bool]]) -> int:
    size = len(modules)
    score = 0
    lines = ["".join("1" if cell else "0" for cell in row) for row in modules]
    cols = ["".join("1" if modules[y][x] else "0" for y in range(size)) for x in range(size)]

    # Rule 1: runs of five or more.
    for line in lines + cols:
        run_char = line[0]
        run_len = 1
        for ch in line[1:]:
            if ch == run_char:
                run_len += 1
            else:
                if run_len >= 5:
                    score += 3 + run_len - 5
                run_char, run_len = ch, 1
        if run_len >= 5:
            score += 3 + run_len - 5

    # Rule 2: 2 x 2 blocks of the same colour.
    for y in range(size - 1):
        for x in range(size - 1):
            c = modules[y][x]
            if c == modules[y][x + 1] == modules[y + 1][x] == modules[y + 1][x + 1]:
                score += 3

    # Rule 3: finder-like pattern 1:1:3:1:1 with four light modules on a side.
    patterns = ("00001011101", "10111010000")
    for line in lines + cols:
        for pattern in patterns:
            start = 0
            while True:
                pos = line.find(pattern, start)
                if pos < 0:
                    break
                score += 40
                start = pos + 1

    # Rule 4: dark/light balance.
    dark = sum(sum(1 for cell in row if cell) for row in modules)
    total = size * size
    score += (abs(dark * 20 - total * 10) + total - 1) // total * 10
    return score


def qr_matrix(text: str) -> list[list[bool]]:
    """Return the QR module matrix for *text* (True = dark)."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    payload = text.encode("utf-8")
    version, data = _encode_data(payload)
    codewords = _add_ecc(data, version)
    base, is_func = _draw_function_patterns(version)
    _place_codewords(base, is_func, codewords)

    best: list[list[bool]] | None = None
    best_score = None
    for mask in range(8):
        candidate = _apply_mask(base, is_func, mask)
        _draw_format_bits(candidate, is_func, len(candidate), mask)
        score = _penalty(candidate)
        if best_score is None or score < best_score:
            best, best_score = candidate, score
    assert best is not None
    return best


def qr_image(text: str, box_size: int = 6, border: int = 2) -> Image.Image:
    """Render a QR code as a grayscale PIL image (black modules on white)."""
    box_size = max(1, int(box_size))
    border = max(0, int(border))
    matrix = qr_matrix(text)
    size = len(matrix)
    side = (size + 2 * border) * box_size
    image = Image.new("L", (side, side), 255)
    pixels = image.load()
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if not dark:
                continue
            x0 = (x + border) * box_size
            y0 = (y + border) * box_size
            for py in range(y0, y0 + box_size):
                for px in range(x0, x0 + box_size):
                    pixels[px, py] = 0
    return image
