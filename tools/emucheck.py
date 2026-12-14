"""Run a built .P in ZEsarUX and check the player's AY writes against the stream.

  python tools/build.py --test scale
  python tools/emucheck.py build/test-scale.p --frames 900

Starts ZEsarUX headless with the remote protocol (ZRCP, port 10000), stops on every
OUT to the ZON-X latch (0xDF) and data (0x0F) ports, and records (register, value).
These must equal the register writes encoded in build/song.bin, frame after frame,
including the jump back to the loop point. Slow (one round trip per OUT): a few
thousand writes take about a minute.
"""

import argparse
import os
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ayconv  # noqa: E402

ZESARUX = os.environ.get("ZESARUX", "D:/Github/Tools/zesarux/ZEsarUX_windows-13.0/zesarux.exe")


class Zrcp:
    def __init__(self, port=10000):
        for _ in range(100):
            try:
                self.s = socket.create_connection(("127.0.0.1", port), timeout=30)
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise SystemExit("ZEsarUX remote protocol did not answer")
        self._read()

    def _read(self):
        buf = b""
        while not buf.endswith(b"command> ") and not buf.endswith(b"command@cpu-step> "):
            chunk = self.s.recv(65536)
            if not chunk:
                break
            buf += chunk
        return buf.decode(errors="replace")

    def cmd(self, c):
        self.s.sendall(c.encode() + b"\n")
        return self._read().rsplit("command", 1)[0].strip()


def expected_writes(song, nframes):
    loop_off = song[0] | (song[1] << 8)
    out = []
    for enc in ayconv.play(song[2:], loop_off, nframes):
        h = enc[0]
        lo = enc[1] if h & 0x40 else 0
        regs = [r for r in range(8) if lo >> r & 1] + [8 + r for r in range(6) if h >> r & 1]
        vals = enc[2:] if h & 0x40 else enc[1:]
        out.extend(zip(regs, vals))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pfile")
    ap.add_argument("--song", default=os.path.join(ROOT, "build", "song.bin"))
    ap.add_argument("--frames", type=int, default=300, help="frames of the stream to check")
    a = ap.parse_args()

    song = open(a.song, "rb").read()
    want = expected_writes(song, a.frames)
    emu = subprocess.Popen([ZESARUX, "--noconfigfile", "--machine", "ZX81", "--zx8081mem", "16",
                            "--vo", "null", "--ao", "null", "--ay-autoenable",
                            "--enable-remoteprotocol", a.pfile],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        z = Zrcp()
        # wait for the tape load to finish and the player (in line 1's REM) to run;
        # entering cpu-step mode during the load drops the connection
        for _ in range(300):
            if 0x4082 <= int(z.cmd("evaluate PC").split()[-1]) < 0x4200:
                break
            time.sleep(0.1)
        else:
            raise SystemExit("the player didn't start within 30 s")
        z.cmd("enter-cpu-step")
        z.cmd("enable-breakpoints")
        z.cmd("set-breakpoint 1 OUTFIRED=1 AND PWA&FFH=DFH")
        z.cmd("set-breakpoint 2 OUTFIRED=1 AND PWA&FFH=0FH")
        # the player may already be playing: record, then find where we joined the stream
        stream = expected_writes(song, a.frames + 600)
        need = len(want)
        got, reg = [], None
        t0 = time.time()
        while len(got) < need:
            z.cmd("run")
            v = int(z.cmd("evaluate PWV").split()[-1])
            port = int(z.cmd("evaluate PWA").split()[-1]) & 0xFF
            if port == 0xDF:
                reg = v
            elif reg is not None:
                got.append((reg, v))
        probe = got[8:72]       # skip the silence routine's writes, if we saw them
        for k in range(len(stream) - len(probe)):
            if stream[k:k + len(probe)] == probe:
                break
        else:
            raise SystemExit("MISMATCH: the player's writes don't appear in the stream at all")
        start = k - 8
        for j, w in enumerate(got[8:], 8):
            if start + j >= len(stream) or stream[start + j] != w:
                raise SystemExit(f"MISMATCH at write {j}: player wrote R{w[0]}={w[1]}, "
                                 f"stream says {stream[start + j] if start + j < len(stream) else 'end'}")
        print(f"OK: {len(got) - 8} AY writes from stream write {start + 8} on match "
              f"({time.time() - t0:.0f} s)")
    finally:
        emu.kill()


if __name__ == "__main__":
    main()
