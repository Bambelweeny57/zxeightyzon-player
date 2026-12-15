"""Run the assembled player from a .P in our own Z80 emulator, for the whole tune.

  python tools/simcheck.py build/foo.p     (build.py does this after every build)

Calls init once and play_frame once per frame, and compares each frame's AY writes with
build/<name>.song, including a full pass from the loop point. Uses the addresses in
build/player.sym, so check a .P right after building it. Doesn't cover the ROM, the
display or timing: emucheck.py does that in ZEsarUX.
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ayconv  # noqa: E402
from z80 import Z80  # noqa: E402


def main():
    pfile = sys.argv[1]
    song = open(os.path.splitext(pfile)[0] + ".song", "rb").read()
    syms = {m[1]: int(m[2], 16) for m in re.finditer(
        r"^(\w+): EQU 0x([0-9A-F]+)", open(os.path.join(ROOT, "build", "player.sym")).read(), re.M)}
    cpu = Z80()
    image = open(pfile, "rb").read()
    cpu.mem[0x4009:0x4009 + len(image)] = image
    writes, latch = [], [None]

    def out(port, v):
        if port & 0xFF == 0xDF:
            latch[0] = v
        elif port & 0xFF == 0x0F:
            writes.append((latch[0], v))
        else:
            raise SystemExit(f"simcheck: OUT to unexpected port {port & 0xFF:02X}")
    cpu.out = out

    def call(addr):
        cpu.sp, cpu.pc, steps = 0x7FF0, addr, 0
        cpu.push(0)
        while cpu.pc:
            cpu.step()
            steps += 1
            if steps > 100000:
                raise SystemExit("simcheck: the player doesn't return")
        return steps

    # long enough for the tune and the loop again: every stream's data gets used
    nframes = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    call(syms["init"])
    worst = total = 0
    for f, want in enumerate(ayconv.play(song, nframes)):
        writes.clear()
        steps = call(syms["play_frame"])
        worst, total = max(worst, steps), total + steps
        if writes != want:
            raise SystemExit(f"simcheck: frame {f}: player wrote {writes}, stream says {want}")
    print(f"simcheck OK: {nframes} frames; instructions per frame: "
          f"{total / nframes:.0f} average, {worst} worst")


if __name__ == "__main__":
    main()
