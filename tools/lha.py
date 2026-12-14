"""Minimal LHA decompression (-lh0- / -lh4- / -lh5- / -lh6- / -lh7-), pure Python.

.ym files are normally whole LHA archives holding one file; .vtx files hold a raw
-lh5- stream after their header. Speed is not a concern: tunes are small.
"""

import struct


class _Bits:
    def __init__(self, data, pos=0):
        self.data = data
        self.pos = pos          # byte position
        self.acc = 0            # bit accumulator
        self.n = 0              # bits in accumulator

    def get(self, count):
        while self.n < count:
            byte = self.data[self.pos] if self.pos < len(self.data) else 0
            self.pos += 1
            self.acc = (self.acc << 8) | byte
            self.n += 8
        self.n -= count
        value = (self.acc >> self.n) & ((1 << count) - 1)
        self.acc &= (1 << self.n) - 1
        return value


class _Huffman:
    """Canonical Huffman code from code lengths (as LHA's make_table builds it)."""

    def __init__(self, lengths=None, single=None):
        self.single = single
        self.codes = {}
        if lengths is None:
            return
        max_len = max(lengths) if lengths else 0
        count = [0] * (max_len + 2)
        for length in lengths:
            if length:
                count[length] += 1
        code = 0
        next_code = [0] * (max_len + 2)
        for bits in range(1, max_len + 1):
            code = (code + count[bits - 1]) << 1 if bits > 1 else 0
            next_code[bits] = code
        for sym, length in enumerate(lengths):
            if length:
                self.codes[(length, next_code[length])] = sym
                next_code[length] += 1

    def decode(self, bits):
        if self.single is not None:
            return self.single
        code = 0
        length = 0
        while True:
            code = (code << 1) | bits.get(1)
            length += 1
            sym = self.codes.get((length, code))
            if sym is not None:
                return sym
            if length > 16:
                raise ValueError("LHA: bad Huffman code")


NC = 510        # 256 literals + match lengths 3..256
CBIT = 9
NT = 19
TBIT = 5


def _read_pt(bits, nn, nbit, special):
    n = bits.get(nbit)
    if n == 0:
        return _Huffman(single=bits.get(nbit))
    lengths = []
    while len(lengths) < n:
        c = bits.get(3)
        if c == 7:
            while bits.get(1):
                c += 1
        lengths.append(c)
        if len(lengths) == special:
            lengths.extend([0] * bits.get(2))
    lengths.extend([0] * (nn - len(lengths)))
    return _Huffman(lengths[:nn])


def _read_c(bits, pt):
    n = bits.get(CBIT)
    if n == 0:
        return _Huffman(single=bits.get(CBIT))
    lengths = []
    while len(lengths) < n:
        c = pt.decode(bits)
        if c <= 2:
            if c == 0:
                run = 1
            elif c == 1:
                run = bits.get(4) + 3
            else:
                run = bits.get(CBIT) + 20
            lengths.extend([0] * run)
        else:
            lengths.append(c - 2)
    lengths.extend([0] * (NC - len(lengths)))
    return _Huffman(lengths[:NC])


def decode_lzh(data, original_size, method="-lh5-", pos=0):
    """Decode a -lhN- stream starting at data[pos] into original_size bytes."""
    if method == "-lh0-":
        return bytes(data[pos:pos + original_size])
    dicbit = {"-lh4-": 12, "-lh5-": 13, "-lh6-": 15, "-lh7-": 16}.get(method)
    if dicbit is None:
        raise ValueError(f"LHA method {method} not supported")
    np_ = dicbit + 1
    pbit = 4 if np_ <= 16 else 5
    bits = _Bits(data, pos)
    out = bytearray()
    blocksize = 0
    c_tab = p_tab = None
    while len(out) < original_size:
        if blocksize == 0:
            blocksize = bits.get(16)
            pt = _read_pt(bits, NT, TBIT, 3)
            c_tab = _read_c(bits, pt)
            p_tab = _read_pt(bits, np_, pbit, -1)
        blocksize -= 1
        c = c_tab.decode(bits)
        if c < 256:
            out.append(c)
            continue
        length = c - 253
        p = p_tab.decode(bits)
        if p:
            p = (1 << (p - 1)) + bits.get(p - 1)
        start = len(out) - p - 1
        if start < 0:
            raise ValueError("LHA: match before start of data")
        for i in range(length):
            out.append(out[start + i])
    return bytes(out[:original_size])


def is_lha_archive(data):
    return len(data) > 22 and data[2:4] == b"-l" and data[6:7] == b"-"


def unpack_archive(data):
    """Return (filename, bytes) of the first file in an LHA archive."""
    if not is_lha_archive(data):
        raise ValueError("not an LHA archive")
    method = data[2:7].decode("ascii")
    packed, original = struct.unpack_from("<II", data, 7)
    level = data[20]
    if level in (0, 1):
        hsize = data[0]
        name_len = data[21]
        name = data[22:22 + name_len].decode("latin-1")
        pos = hsize + 2
        if level == 1:
            nxt = struct.unpack_from("<H", data, pos - 2)[0]
            while nxt:
                pos += nxt
                packed -= nxt
                nxt = struct.unpack_from("<H", data, pos - 2)[0]
    elif level == 2:
        pos = struct.unpack_from("<H", data, 0)[0]
        name = ""
    else:
        raise ValueError(f"LHA header level {level} not supported")
    return name, decode_lzh(data[:pos + packed], original, method, pos)
