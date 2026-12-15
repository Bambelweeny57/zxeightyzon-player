"""Convert an AY tune into a ZXEightyZON player stream for the ZX81.

Inputs: .ay (runs the tune's Z80 player), .psg, .ym (YM2!, YM3!, YM3b, YM5!, YM6!, LHA-packed or not), .vtx,
or a built-in test tune (--test scale | tone).

Output (in --out, default build/):
  song.bin    the stream the Z80 player reads (format below)
  screen.bin  24 x 32 ZX81 characters for the display file (title, author, ...)

Stream format. The registers are split into 9 streams (STREAMS below: tone and volume
of each channel, noise, mixer, envelope), because tunes repeat per channel rather than
all channels at once. Offsets are relative to the data after the header:
  9 x dw start_offset     of each stream
  tokens:
    00mmmwww [values]               write register base+n for each mask bit n set, then
                                    leave the stream alone for w more frames
    01nnnnnn                        n+1 frames without changes
    10oooooo oooooooo nnnnnnnn      play the n tokens at offset o (14 bits, big-endian);
                                    they may be references too, nested up to MAX_DEPTH,
                                    and may belong to another stream
    11000000 llllllll hhhhhhhh      end: go on at offset hl (the loop point)
  The envelope stream is last, and R13 (shape, restarts the envelope) last in it.
"""

import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lha  # noqa: E402

ZX81_AY_CLOCK = 1625000     # ZX81 3.25 MHz / 2
SPECTRUM_AY_CLOCK = 1773400
REGS = 14
REG_MASKS = [0xFF, 0x0F, 0xFF, 0x0F, 0xFF, 0x0F, 0x1F, 0x3F,
             0x1F, 0x1F, 0x1F, 0xFF, 0xFF, 0x0F]


class Tune:
    def __init__(self):
        self.frames = []        # list of 14-entry lists: value, or None = not written
        self.clock = SPECTRUM_AY_CLOCK
        self.rate = 50
        self.loop = 0
        self.title = ""
        self.author = ""
        self.comment = ""


# ---------------------------------------------------------------- readers

def read_psg(data):
    if data[:4] != b"PSG\x1a":
        raise ValueError("not a PSG file")
    t = Tune()
    pos = 16
    t.frames.append([None] * REGS)          # writes before the first FF
    while pos < len(data):
        b = data[pos]
        pos += 1
        if b == 0xFF:                       # next interrupt
            t.frames.append([None] * REGS)
        elif b == 0xFE:                     # skip 4 * n interrupts
            n = data[pos] * 4 if pos < len(data) else 0
            pos += 1
            t.frames.extend([None] * REGS for _ in range(n))
        elif b == 0xFD:
            break
        else:
            if pos >= len(data):
                break
            if b < REGS:
                t.frames[-1][b] = data[pos]
            pos += 1
    if t.frames and not any(v is not None for v in t.frames[0]):
        t.frames.pop(0)                     # most files start with FF
    return t


def _cstr(data, pos):
    end = data.index(b"\0", pos)
    return data[pos:end].decode("latin-1").strip(), end + 1


def read_ym(data):
    if lha.is_lha_archive(data):
        _, data = lha.unpack_archive(data)
    t = Tune()
    t.clock = 2000000       # Atari ST, unless the header says otherwise
    magic = data[:4]
    if magic in (b"YM2!", b"YM3!", b"YM3b"):
        body = data[4:]
        if magic == b"YM3b":
            t.loop = struct.unpack_from("<I", body, len(body) - 4)[0]
            body = body[:-4]
        n = len(body) // 14
        regs = [body[r * n:(r + 1) * n] for r in range(14)]
        interleaved = True
        nregs = 14
    elif magic in (b"YM5!", b"YM6!"):
        if data[4:12] != b"LeOnArD!":
            raise ValueError("bad YM5/YM6 signature")
        n, attr, ndrums, clock, rate, loop, extra = struct.unpack_from(">IIHIHIH", data, 12)
        t.clock, t.rate, t.loop = clock, rate, loop
        pos = 34 + extra
        for _ in range(ndrums):
            size = struct.unpack_from(">I", data, pos)[0]
            pos += 4 + size
        if ndrums:
            print(f"  note: {ndrums} digidrum samples ignored", file=sys.stderr)
        t.title, pos = _cstr(data, pos)
        t.author, pos = _cstr(data, pos)
        t.comment, pos = _cstr(data, pos)
        interleaved = bool(attr & 1)
        nregs = 16
        body = data[pos:pos + 16 * n]
        regs = [body[r * n:(r + 1) * n] for r in range(16)] if interleaved else None
    else:
        raise ValueError(f"unknown YM type {magic!r}")
    for f in range(n):
        if interleaved:
            row = [regs[r][f] for r in range(14)]
        else:
            row = list(body[f * nregs:f * nregs + 14])
        if row[13] == 0xFF:
            row[13] = None
        t.frames.append(row)
    return t


def read_vtx(data):
    kind = data[:2].lower()
    if kind not in (b"ay", b"ym"):
        raise ValueError("not a VTX file")
    _stereo, loop, clock, rate, _year, size = struct.unpack_from("<BHIBHI", data, 2)
    t = Tune()
    t.clock, t.rate, t.loop = clock, rate, loop
    pos = 16
    t.title, pos = _cstr(data, pos)
    t.author, pos = _cstr(data, pos)
    _from, pos = _cstr(data, pos)
    _tracker, pos = _cstr(data, pos)
    t.comment, pos = _cstr(data, pos)
    body = lha.decode_lzh(data, size, "-lh5-", pos)
    n = size // 14
    for f in range(n):
        row = [body[r * n + f] for r in range(14)]
        if row[13] == 0xFF:
            row[13] = None
        t.frames.append(row)
    return t


def test_tune(kind):
    """Synthetic tunes, written as if for a Spectrum (1.7734 MHz) unless 'tone'."""
    t = Tune()
    t.author = "ZXEIGHTYZON-PLAYER"
    if kind == "tone":
        # A4 = 440 Hz at the ZX81's 1.625 MHz: period 231, not scaled. Used to
        # measure the AY clock an emulator uses for the ZON-X.
        t.clock = ZX81_AY_CLOCK
        t.title = "TEST: 440 HZ ON A AT 1.625 MHZ"
        first = [231 & 0xFF, 231 >> 8, 0, 0, 0, 0, 0, 0x3E, 15, 0, 0, 0, 0, None]
        t.frames = [first] + [[None] * REGS for _ in range(50 * 60 - 1)]
        return t
    t.title = "TEST: SCALE, CHORDS, BASS, DRUM"

    def period(note):       # note 0 = A4, Spectrum clock
        return round(SPECTRUM_AY_CLOCK / (16 * 440 * 2 ** (note / 12)))

    scale = [-9, -7, -5, -4, -2, 0, 2, 3, 3, 2, 0, -2, -4, -5, -7, -9]
    chord = [[3, 7, 10], [0, 3, 7], [5, 8, 12], [7, 11, 14]]
    for f in range(50 * 16):
        beat, sub = divmod(f, 25)           # 2 notes a second
        bar = (f // 100) % 4
        tone_a = period(scale[beat % 16])
        tone_b = period(chord[bar][f % 3] - 12)
        tone_c = period(chord[bar][0] - 33)
        vol_a = max(0, 15 - sub // 2)
        drum = sub < 3 and beat % 2 == 1
        noise = 0x0F if drum else 0
        mixer = 0x38 & ~(0x08 if drum else 0)      # tones on, noise on A for drums
        env = 0x400
        row = [tone_a & 0xFF, tone_a >> 8, tone_b & 0xFF, tone_b >> 8,
               tone_c & 0xFF, tone_c >> 8, noise, mixer,
               15 if drum else vol_a, 10, 0x10, env & 0xFF, env >> 8,
               0x0E if f % 100 == 0 else None]
        t.frames.append(row)
    return t


def load(path, song=None):
    with open(path, "rb") as fh:
        data = fh.read()
    ext = os.path.splitext(path)[1].lower()
    if ext == ".psg" or data[:4] == b"PSG\x1a":
        t = read_psg(data)
    elif ext == ".vtx" or data[:2].lower() in (b"ay", b"ym"):
        t = read_vtx(data)
    elif ext == ".ym" or lha.is_lha_archive(data) or data[:2] == b"YM":
        t = read_ym(data)
    elif ext == ".ay" or data[:8] == b"ZXAYEMUL":
        import ayfile
        t = ayfile.read_ay(data, song, log=lambda m: print(m, file=sys.stderr))
    else:
        raise SystemExit(f"{path}: unknown file type")
    if not t.title:
        t.title = os.path.splitext(os.path.basename(path))[0]
    return t


# ---------------------------------------------------------------- processing

def full_states(tune):
    """Turn write lists into full register states; returns (states, r13_written)."""
    state = [0] * 13 + [0]
    state[7] = 0x3F
    states, r13 = [], []
    for row in tune.frames:
        for r in range(13):
            if row[r] is not None:
                state[r] = row[r] & REG_MASKS[r]
        written = row[13] is not None
        if written:
            state[13] = row[13] & 0x0F
        states.append(list(state))
        r13.append(written)
    return states, r13


def scale_periods(states, ratio):
    if abs(ratio - 1) < 1e-9:
        return

    def sc(v, maxv):
        return 0 if v == 0 else max(1, min(maxv, round(v * ratio)))

    for s in states:
        for ch in range(3):
            p = sc(s[ch * 2] | (s[ch * 2 + 1] << 8), 0xFFF)
            s[ch * 2], s[ch * 2 + 1] = p & 0xFF, p >> 8
        s[6] = sc(s[6], 0x1F)
        e = sc(s[11] | (s[12] << 8), 0xFFFF)
        s[11], s[12] = e & 0xFF, e >> 8


# (first register, number of registers); must match stream_regs in player.asm
STREAMS = [(0, 2), (8, 1), (2, 2), (9, 1), (4, 2), (10, 1), (6, 1), (7, 1), (11, 3)]
MAX_DEPTH = 5       # reference nesting; must match STACK_DEPTH in player.asm


def stream_atoms(states, r13, loop, base, count):
    """One stream as literal tokens. Returns (tokens, index of the loop token).

    The first frame and the loop frame write all registers, whatever came before.
    """
    events = []         # (frame, mask, values)
    for i, s in enumerate(states):
        key = i == 0 or i == loop
        regs = [r for r in range(base, base + count)
                if (r13[i] if r == 13 else key or s[r] != states[i - 1][r])]
        if regs or key:
            events.append((i, sum(1 << (r - base) for r in regs), bytes(s[r] for r in regs)))
    atoms, loop_atom = [], 0
    for e, (i, mask, values) in enumerate(events):
        if i == loop:
            loop_atom = len(atoms)
        gap = (events[e + 1][0] if e + 1 < len(events) else len(states)) - i - 1
        wait = min(gap, 7)
        atoms.append(bytes([mask << 3 | wait]) + values)
        gap -= wait
        while gap:
            n = min(gap, 64)
            atoms.append(bytes([0x40 | (n - 1)]))
            gap -= n
    return atoms, loop_atom


def compress(streams, window=1000):
    """Greedy LZ with nested back-references over all streams: [(atoms, loop atom)].

    A reference replays n earlier tokens (literals or other references), so repeated
    patterns of patterns cost 3 bytes each. Returns header + tokens.
    """
    ids, aid = {}, []   # literal token -> id; ids of all streams' atoms in a row
    out = bytearray()
    toks = []           # (output offset, first atom, atom count, size, depth)
    index = {}          # first atom id -> token indexes starting with it
    starts = []
    for atoms, loop in streams:
        first = i = len(aid)
        aid += [ids.setdefault(x, len(ids)) for x in atoms]
        loop += first
        starts.append(len(out))
        while i < len(aid):
            if i == loop:
                loop_off = len(out)
            limit = loop if i < loop else len(aid)      # don't run over the loop point
            best = None                                 # (saving, tokens, atoms, k, depth)
            for k in reversed(index.get(aid[i], [])[-window:]):
                if toks[k][0] >= 0x4000:
                    continue
                pos, size, depth, t = i, 0, 0, k
                while t < len(toks) and t - k < 255 and toks[t] is not None:
                    _, start, cnt, tsize, tdepth = toks[t]
                    if (tdepth >= MAX_DEPTH or pos + cnt > limit
                            or aid[start:start + cnt] != aid[pos:pos + cnt]):
                        break
                    pos += cnt
                    size += tsize
                    depth = max(depth, tdepth + 1)
                    t += 1
                if size - 3 > (best[0] if best else 0):
                    best = (size - 3, t - k, pos - i, k, depth)
            index.setdefault(aid[i], []).append(len(toks))
            if best:
                _, ntok, cnt, k, depth = best
                o = toks[k][0]
                toks.append((len(out), i, cnt, 3, depth))
                out += bytes([0x80 | (o >> 8), o & 0xFF, ntok])
                i += cnt
            else:
                lit = atoms[i - first]
                toks.append((len(out), i, 1, len(lit), 0))
                out += lit
                i += 1
        out += bytes([0xC0, loop_off & 0xFF, loop_off >> 8])
        toks.append(None)       # references can't run over the end token
    return struct.pack("<9H", *starts) + bytes(out)


def play(song, nframes):
    """Decode song.bin as the Z80 player does; yields each frame's [(register, value)]."""
    data = song[18:]
    st = [[0, start, []] for start in struct.unpack_from("<9H", song)]     # wait, ptr, stack
    for _ in range(nframes):
        writes = []
        for (base, _count), s in zip(STREAMS, st):
            if s[0]:
                s[0] -= 1
                continue
            ptr, stack = s[1], s[2]
            while True:
                h = data[ptr]
                ptr += 1
                if h >= 0xC0:
                    ptr = data[ptr] | data[ptr + 1] << 8
                elif h >= 0x80:
                    if len(stack) >= MAX_DEPTH:
                        raise ValueError("references nested too deep")
                    stack.append([data[ptr + 1], ptr + 2])
                    ptr = (h & 0x3F) << 8 | data[ptr]
                else:
                    break
            if h >= 0x40:
                s[0] = h & 0x3F
            else:
                s[0] = h & 7
                for n in range(3):
                    if h >> (3 + n) & 1:
                        writes.append((base + n, data[ptr]))
                        ptr += 1
            while stack:
                stack[-1][0] -= 1
                if stack[-1][0]:
                    break
                ptr = stack.pop()[1]
            s[1] = ptr
        yield writes


def verify(song, states, r13, loop):
    """Play the stream, and the loop once more, and compare with the wanted registers."""
    order = list(range(len(states))) + list(range(loop, len(states))) + [loop]
    regs = [None] * REGS
    for n, (i, writes) in enumerate(zip(order, play(song, len(order)))):
        for r, v in writes:
            regs[r] = v
        if regs[:13] != states[i][:13] or (13 in dict(writes)) != r13[i] \
                or (r13[i] and regs[13] != states[i][13]):
            raise SystemExit(f"internal error: stream decodes wrongly at frame {n}")


# ---------------------------------------------------------------- output

ZX81_CHARS = {" ": 0x00, '"': 0x0B, "£": 0x0C, "$": 0x0D, ":": 0x0E, "?": 0x0F,
              "(": 0x10, ")": 0x11, ">": 0x12, "<": 0x13, "=": 0x14, "+": 0x15,
              "-": 0x16, "*": 0x17, "/": 0x18, ";": 0x19, ",": 0x1A, ".": 0x1B}
for _i in range(10):
    ZX81_CHARS[str(_i)] = 0x1C + _i
for _i in range(26):
    ZX81_CHARS[chr(65 + _i)] = 0x26 + _i


def zx81_text(text, inverse=False, width=32):
    codes = [ZX81_CHARS.get(c, ZX81_CHARS.get(c.upper(), 0x00)) for c in text[:width]]
    codes += [0] * (width - len(codes))
    return bytes(c | 0x80 if inverse else c for c in codes)


# Level bars: 3 bars, 8 rows high, drawn by the player; must match player.asm
BAR_ROW, BAR_COLUMN, BAR_STEP, BAR_WIDTH = 19, 2, 10, 7


def screen(tune, nframes, loop, size):
    rows = [zx81_text("")] * 24
    rows[0] = zx81_text("   ZXEIGHTYZON AY PLAYER        ", inverse=True)
    rows[3] = zx81_text(tune.title)
    rows[4] = zx81_text(tune.author)
    rows[5] = zx81_text(tune.comment)
    secs = nframes // 50
    rows[8] = zx81_text(f"LENGTH {secs // 60}:{secs % 60:02d}  LOOP AT {loop // 50 // 60}:{loop // 50 % 60:02d}")
    rows[9] = zx81_text(f"{nframes} FRAMES, {size} BYTES")
    labels = [" "] * 32
    for ch in range(3):
        labels[BAR_COLUMN + ch * BAR_STEP + BAR_WIDTH // 2] = "ABC"[ch]
    rows[BAR_ROW + 1] = zx81_text("".join(labels))
    rows[22] = zx81_text("PRESS ANY KEY TO STOP")
    return b"".join(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tune", nargs="?", help=".ay, .psg, .ym or .vtx file")
    ap.add_argument("--song", type=int, help="song number in an .ay file (1 = first)")
    ap.add_argument("--test", choices=["scale", "tone"], help="built-in test tune instead of a file")
    ap.add_argument("--out", default="build", help="output folder (default build)")
    ap.add_argument("--clock", type=int, help="source AY clock in Hz (default from file, else 1773400)")
    ap.add_argument("--no-scale", action="store_true", help="don't scale periods to 1.625 MHz")
    ap.add_argument("--loop", type=int, help="loop frame (default from file, else 0)")
    ap.add_argument("--start", type=int, default=0,
                    help="start at frame N (to split a long tune into parts; the part loops to its start)")
    ap.add_argument("--frames", type=int, help="use only N frames (from --start)")
    ap.add_argument("--title", help="title shown on screen")
    a = ap.parse_args()

    if a.test:
        tune = test_tune(a.test)
    elif a.tune:
        tune = load(a.tune, a.song - 1 if a.song else None)
    else:
        ap.error("give a tune file or --test")
    if a.clock:
        tune.clock = a.clock
    if a.title:
        tune.title = a.title
    if tune.rate != 50:
        print(f"  warning: tune is for {tune.rate} Hz, the player runs at 50 Hz", file=sys.stderr)

    # register state is worked out over the whole tune, so a part cut from the
    # middle starts with the right values (its first frame writes them all)
    states, r13 = full_states(tune)
    if a.start or a.frames:
        end = a.start + a.frames if a.frames else len(states)
        states, r13 = states[a.start:end], r13[a.start:end]
        if a.start:
            secs = a.start // 50
            tune.title = f"{tune.title} (FROM {secs // 60}:{secs % 60:02d})"
        tune.loop = a.loop if a.loop is not None else (tune.loop - a.start if a.start <= tune.loop < end else 0)
        tune.frames = tune.frames[a.start:end]
    elif a.loop is not None:
        tune.loop = a.loop
    if not states:
        raise SystemExit("tune has no frames")
    if not 0 <= tune.loop < len(states):
        tune.loop = 0
    ratio = 1.0 if a.no_scale else ZX81_AY_CLOCK / tune.clock
    scale_periods(states, ratio)
    song = compress([stream_atoms(states, r13, tune.loop, *g) for g in STREAMS])
    verify(song, states, r13, tune.loop)

    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "song.bin"), "wb") as fh:
        fh.write(song)
    with open(os.path.join(a.out, "screen.bin"), "wb") as fh:
        fh.write(screen(tune, len(states), tune.loop, len(song)))

    print(f"{tune.title!r}: {len(states)} frames ({len(states) / 50:.1f} s), loop at {tune.loop}, "
          f"clock {tune.clock} Hz x {ratio:.4f}; {len(song)} bytes")


if __name__ == "__main__":
    main()
