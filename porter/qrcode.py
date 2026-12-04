# SPDX-License-Identifier: GPL-3.0-only
"""Zero-dependency ISO/IEC 18004 QR Code matrix generator (Byte mode, EC level M, versions 1-10)."""

# Version table for EC level M: (version, total_data_bytes, ec_bytes_per_block, ((count, data_bytes), ...))
_EC_M = (
    (1, 16, 10, ((1, 16),)),
    (2, 28, 16, ((1, 28),)),
    (3, 44, 26, ((1, 44),)),
    (4, 64, 18, ((2, 32),)),
    (5, 86, 24, ((2, 43),)),
    (6, 108, 16, ((4, 27),)),
    (7, 124, 18, ((4, 31),)),
    (8, 154, 22, ((2, 38), (2, 39))),
    (9, 182, 22, ((3, 36), (2, 37))),
    (10, 216, 26, ((4, 43), (1, 44))),
)

_ALIGN_CENTERS = {
    1: (),
    2: (6, 18),
    3: (6, 22),
    4: (6, 26),
    5: (6, 30),
    6: (6, 34),
    7: (6, 22, 38),
    8: (6, 24, 42),
    9: (6, 26, 46),
    10: (6, 28, 50),
}

_MASKS = (
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
)


def _gf_mul(a, b):
    res = 0
    for _ in range(8):
        if b & 1:
            res ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1D
        b >>= 1
    return res


def _rs_generator(degree):
    poly = [1]
    root = 1
    for _ in range(degree):
        nxt = [0] * (len(poly) + 1)
        for i, coeff in enumerate(poly):
            nxt[i] ^= coeff
            nxt[i + 1] ^= _gf_mul(coeff, root)
        poly = nxt
        root = _gf_mul(root, 2)
    return poly[1:]


def _rs_remainder(data, ec_len):
    gen = _rs_generator(ec_len)
    rem = [0] * ec_len
    for b in data:
        factor = b ^ rem[0]
        rem = rem[1:] + [0]
        if factor:
            for i, g in enumerate(gen):
                rem[i] ^= _gf_mul(g, factor)
    return rem


def _format_bits_m(mask_id):
    # EC level M format indicator is 0b00 -> 5-bit payload is mask_id (0..7)
    data = mask_id & 0x7
    rem = data << 10
    for shift in range(4, -1, -1):
        if rem & (1 << (shift + 10)):
            rem ^= 0x537 << shift
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version):
    rem = version << 12
    for shift in range(5, -1, -1):
        if rem & (1 << (shift + 12)):
            rem ^= 0x1F25 << shift
    return (version << 12) | rem


def _build_codewords(payload_bytes):
    n = len(payload_bytes)
    chosen = None
    for row in _EC_M:
        ver, data_cap, ec_len, groups = row
        count_bits = 8 if ver <= 9 else 16
        needed_bits = 4 + count_bits + n * 8
        if needed_bits <= data_cap * 8:
            chosen = row
            break
    if chosen is None:
        raise ValueError(f'QR payload too long ({n} bytes; max 213 bytes)')
    ver, data_cap, ec_len, groups = chosen
    count_bits = 8 if ver <= 9 else 16

    bits = []
    def push(val, width):
        for s in range(width - 1, -1, -1):
            bits.append((val >> s) & 1)

    push(0b0100, 4)  # Byte mode
    push(n, count_bits)
    for b in payload_bytes:
        push(b, 8)
    rem_bits = data_cap * 8 - len(bits)
    push(0, min(4, rem_bits))
    if len(bits) % 8:
        push(0, 8 - (len(bits) % 8))

    data_bytes = [
        sum(bits[i + j] << (7 - j) for j in range(8))
        for i in range(0, len(bits), 8)
    ]
    pad = (0xEC, 0x11)
    idx = 0
    while len(data_bytes) < data_cap:
        data_bytes.append(pad[idx & 1])
        idx += 1

    data_blocks, ec_blocks = [], []
    pos = 0
    for count, size in groups:
        for _ in range(count):
            blk = data_bytes[pos:pos + size]
            pos += size
            data_blocks.append(blk)
            ec_blocks.append(_rs_remainder(blk, ec_len))

    out = []
    max_data = max(len(b) for b in data_blocks)
    for i in range(max_data):
        for blk in data_blocks:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_len):
        for blk in ec_blocks:
            out.append(blk[i])
    return ver, out


def _draw_function_patterns(version):
    size = version * 4 + 17
    grid = [[False] * size for _ in range(size)]
    func = [[False] * size for _ in range(size)]

    def set_fn(r, c, dark):
        if 0 <= r < size and 0 <= c < size:
            grid[r][c] = dark
            func[r][c] = True

    def finder(top, left):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    dark = (0 <= dr <= 6 and 0 <= dc <= 6) and (
                        dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                    set_fn(r, c, dark)

    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        set_fn(6, i, i % 2 == 0)
        set_fn(i, 6, i % 2 == 0)

    # Alignment patterns
    centers = _ALIGN_CENTERS[version]
    for r0 in centers:
        for c0 in centers:
            if (r0 <= 8 and c0 <= 8) or (r0 <= 8 and c0 >= size - 8) or (r0 >= size - 8 and c0 <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    set_fn(r0 + dr, c0 + dc, max(abs(dr), abs(dc)) != 1)

    # Reserve format info areas and dark module
    for i in range(9):
        if i != 6:
            set_fn(8, i, False)
            set_fn(i, 8, False)
    for i in range(8):
        set_fn(8, size - 1 - i, False)
        set_fn(size - 1 - i, 8, False)
    set_fn(size - 8, 8, True)

    # Version info for V7+
    if version >= 7:
        vbits = _version_bits(version)
        for i in range(18):
            bit = bool((vbits >> i) & 1)
            a, b = size - 11 + (i % 3), i // 3
            set_fn(a, b, bit)
            set_fn(b, a, bit)

    return size, grid, func


def _place_format_info(size, grid, mask_id):
    bits = _format_bits_m(mask_id)
    # Bit 14 (MSB) -> index 0 in the standard placement sequence
    def b(i):
        return bool((bits >> (14 - i)) & 1)

    # Top-left horizontal & vertical
    coords1 = [(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
               (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8)]
    for i, (r, c) in enumerate(coords1):
        grid[r][c] = b(i)
    # Bottom-left vertical & top-right horizontal
    coords2 = [(size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
               (size - 5, 8), (size - 6, 8), (size - 7, 8),
               (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
               (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1)]
    for i, (r, c) in enumerate(coords2):
        grid[r][c] = b(i)


def _place_data(size, grid, func, codewords):
    bit_stream = [(cw >> s) & 1 for cw in codewords for s in range(7, -1, -1)]
    idx = 0
    up = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for row in rows:
            for dc in (0, -1):
                c = col + dc
                if not func[row][c]:
                    grid[row][c] = bool(bit_stream[idx]) if idx < len(bit_stream) else False
                    idx += 1
        up = not up
        col -= 2


def _penalty(size, grid):
    score = 0
    # Rule 1: runs of 5+ same color in rows and columns
    for r in range(size):
        run = 1
        for c in range(1, size):
            if grid[r][c] == grid[r][c - 1]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    for c in range(size):
        run = 1
        for r in range(1, size):
            if grid[r][c] == grid[r - 1][c]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    # Rule 2: 2x2 blocks
    for r in range(size - 1):
        for c in range(size - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3
    # Rule 3: finder-like patterns
    p1 = (True, False, True, True, True, False, True, False, False, False, False)
    p2 = (False, False, False, False, True, False, True, True, True, False, True)
    for r in range(size):
        row = tuple(grid[r])
        for c in range(size - 10):
            seg = row[c:c + 11]
            if seg == p1 or seg == p2:
                score += 40
    for c in range(size):
        col = tuple(grid[r][c] for r in range(size))
        for r in range(size - 10):
            seg = col[r:r + 11]
            if seg == p1 or seg == p2:
                score += 40
    # Rule 4: dark/light balance
    dark = sum(1 for r in range(size) for c in range(size) if grid[r][c])
    pct = (dark * 100) / (size * size)
    score += int(abs(pct - 50) // 5) * 10
    return score


def encode_qr(text):
    """Return a square 2D list of booleans (True = dark module) for `text` (UTF-8)."""
    payload = text.encode('utf-8') if isinstance(text, str) else bytes(text)
    version, codewords = _build_codewords(payload)
    size, base_grid, func = _draw_function_patterns(version)
    _place_data(size, base_grid, func, codewords)

    best_grid, best_score = None, None
    for mask_id, fn in enumerate(_MASKS):
        cand = [
            [base_grid[r][c] ^ (not func[r][c] and fn(r, c)) for c in range(size)]
            for r in range(size)
        ]
        _place_format_info(size, cand, mask_id)
        sc = _penalty(size, cand)
        if best_score is None or sc < best_score:
            best_score = sc
            best_grid = cand
    return best_grid
