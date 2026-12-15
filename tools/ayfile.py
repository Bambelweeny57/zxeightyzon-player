"""Read .ay (ZXAYEMUL) files: run the tune's own Z80 player and record its AY writes.

Memory and start-up follow the usual AY emulator convention (as in Project AY's
players): RAM 0x4000-0xFFFF zeroed, 0x0000-0x00FF = RET with EI at 0x38,
0x0100-0x3FFF = 0xFF, I = 3, all register pairs = the song's HiReg:LoReg, and a stub
at 0x0000 that calls INIT, then INTERRUPT once per 1/50 s frame (or, if INTERRUPT is
0, sits in IM 2 and lets the tune's own interrupt handler play).

The loop point is found by watching the whole machine state (memory and registers)
at each frame boundary: when it equals a state seen before, the tune has looped.
Some players never repeat exactly (free-running counters); for those the loop is taken
from the register output, if its tail repeats for long enough (output_loop).
"""

import struct

from z80 import Z80

SEL_MASK, SEL_PORT, DATA_PORT = 0xC002, 0xC000, 0x8000     # 0xFFFD / 0xBFFD


def _rel(d, p):
    return p + struct.unpack_from(">h", d, p)[0]


def _cstr(d, p):
    return d[p:d.index(b"\0", p)].decode("latin-1").strip()


def songs(data):
    """List of (song name, song data offset)."""
    if data[:8] != b"ZXAYEMUL":
        raise ValueError("not an .ay (ZXAYEMUL) file")
    first = _rel(data, 18)
    out = []
    for s in range(data[16] + 1):
        p = first + 4 * s
        out.append((_cstr(data, _rel(data, p)), _rel(data, p + 2)))
    return out


def output_loop(tune, min_repeat=1000):
    """(loop frame, total frames) from the longest periodic tail of the output, or None."""
    from ayconv import full_states
    states, r13 = full_states(tune)
    ids = {}
    seq = [ids.setdefault((tuple(s[:13]), s[13] if w else None), len(ids))
           for s, w in zip(states, r13)][::-1]
    n = len(seq)
    z, lo, hi = [0] * n, 0, 0       # z[p]: frames for which the tail repeats at period p
    for i in range(1, n):
        if i < hi:
            z[i] = min(hi - i, z[i - lo])
        while i + z[i] < n and seq[z[i]] == seq[i + z[i]]:
            z[i] += 1
        if i + z[i] > hi:
            lo, hi = i, i + z[i]
    good = [(z[p], -p) for p in range(1, n) if z[p] >= max(p, min_repeat)]
    if not good:
        return None
    repeat, period = max(good)
    return n - repeat + period, n - repeat


def read_ay(data, song=None, max_frames=None, log=print):
    from ayconv import Tune, REGS, SPECTRUM_AY_CLOCK
    lst = songs(data)
    if song is None:
        song = data[17] if data[17] < len(lst) else 0
    if not 0 <= song < len(lst):
        raise SystemExit(f"song {song + 1} doesn't exist: this file has {len(lst)}")
    name, sd = lst[song]
    length = struct.unpack_from(">H", data, sd + 4)[0]
    hi, lo = data[sd + 8], data[sd + 9]
    points = _rel(data, sd + 10)
    blocks = _rel(data, sd + 12)
    stack, init, inter = struct.unpack_from(">HHH", data, points)

    mem = bytearray(65536)
    mem[0x0000:0x0100] = b"\xC9" * 0x100
    mem[0x0100:0x4000] = b"\xFF" * 0x3F00
    mem[0x38] = 0xFB
    p = blocks
    first_block = None
    while True:
        addr = struct.unpack_from(">H", data, p)[0]
        if addr == 0:
            break
        size = struct.unpack_from(">H", data, p + 2)[0]
        off = _rel(data, p + 4)
        size = min(size, 0x10000 - addr, len(data) - off)
        mem[addr:addr + size] = data[off:off + size]
        first_block = first_block if first_block is not None else addr
        p += 6
    if init == 0:
        init = first_block
    if inter == 0:
        stub = [0xF3, 0xCD, init & 0xFF, init >> 8, 0xED, 0x5E, 0xFB, 0x76, 0x18, 0xFA]
    else:
        stub = [0xF3, 0xCD, init & 0xFF, init >> 8, 0xED, 0x56, 0xFB, 0x76,
                0xCD, inter & 0xFF, inter >> 8, 0x18, 0xF7]
    mem[0:len(stub)] = bytes(stub)

    cpu = Z80(mem)
    reg = (hi << 8) | lo
    for i in range(6):
        cpu.r[i] = cpu.alt[i] = hi if i % 2 == 0 else lo
    cpu.r[7] = cpu.alt[7] = hi
    cpu.f = cpu.alt_f = lo
    cpu.ix = cpu.iy = reg
    cpu.sp, cpu.i, cpu.pc = stack, 3, 0

    ay = [0] * 16
    sel = [0]
    frame = [None] * REGS

    def out(port, v):
        if port & SEL_MASK == SEL_PORT:
            sel[0] = v
        elif port & SEL_MASK == DATA_PORT and sel[0] < 16:
            ay[sel[0]] = v
            if sel[0] < REGS:
                frame[sel[0]] = v

    def inp(port):
        if port & SEL_MASK == SEL_PORT and sel[0] < 16:
            return ay[sel[0]]
        return 0xFF

    cpu.out, cpu.inp = out, inp

    def state():
        return hash((bytes(cpu.mem), tuple(cpu.r), cpu.f, tuple(cpu.alt), cpu.alt_f,
                     cpu.ix, cpu.iy, cpu.sp, cpu.pc, cpu.i, cpu.im, cpu.iff1))

    if max_frames is None:
        max_frames = max(2 * length, 50 * 60 * 5) if length else 50 * 60 * 10
    t = Tune()
    t.clock = SPECTRUM_AY_CLOCK
    t.title = name
    t.author = _cstr(data, _rel(data, 12))
    t.comment = _cstr(data, _rel(data, 14))
    seen = {}
    loop = None
    for f in range(max_frames):
        steps = 0
        while not cpu.halted:
            cpu.step()
            steps += 1
            if steps > 2_000_000:
                raise SystemExit(f"the tune's player didn't HALT within frame {f} (pc {cpu.pc:04X})")
        t.frames.append(frame[:])
        frame[:] = [None] * REGS
        key = state()
        if key in seen:
            loop = seen[key] + 1
            break
        seen[key] = f
        if not cpu.interrupt():
            raise SystemExit(f"interrupts disabled at HALT in frame {f} (pc {cpu.pc:04X})")
    if loop is not None:
        t.loop = loop
        log(f"  {name}: loops after {len(t.frames)} frames back to frame {loop} "
            f"(file says length {length})")
    elif (found := output_loop(t)) is not None:
        t.loop, total = found
        t.frames = t.frames[:total]
        log(f"  {name}: output loops after {total} frames back to frame {t.loop} "
            f"(file says length {length})")
    else:
        if length:
            t.frames = t.frames[:length]
        t.loop = 0
        log(f"  {name}: no exact loop found in {max_frames} frames; using {len(t.frames)} "
            f"frames, looping to the start")
    return t
