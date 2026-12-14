# zxeightyzon-player – working notes for Claude

AY chiptune player for the **ZX81 with the ZXEightyZON** sound interface (the user's own board,
`D:\Github\Repos\zxeightyzon`). Tunes are built into a ZX81 `.P` file, loaded on the real machine
from **TouchDuino** (`D:\Github\Repos\esp32-touchduino`, the user's ESP32 tape player; its
CLAUDE.md has the project history and the user's machines). The user's general preferences and
workflow are in `~/.claude/CLAUDE.md`.

## Target hardware
- Cherry-key self-built ZX81, PAL (50 Hz), **16K RAM** active (of 32K; the user prefers the
  original ULA, so no 32K). Program + tune data must fit in about 15K.
- ZXEightyZON: YM2149F or AY-3-8910, write-only.
  - Register select: `OUT (0xDF),A` (also 0xCF). Data: `OUT (0x0F),A` (also 0x1F).
    Decoding is A0-A3 high, A7 = 1 latch / 0 data, A4-A6 ignored.
  - PSG clock 1.625 MHz (ZX81 3.25 MHz / 2). Spectrum 128 = 1.7734 MHz, so tone, noise and
    envelope periods taken from Spectrum tunes are scaled by 1.625 / 1.7734 (= 0.9163), or they
    play about 8% flat.
  - Stereo: A left, B or C mixed (jumper), the other right.
- The ZX81 ULA also decodes I/O: OUT with A0 = 0 (0xFE) turns the NMI generator on, A1 = 0
  (0xFD) turns it off. 0xDF and 0x0F have A0 = A1 = 1, so they don't disturb it.

## Plan (agreed 2026-12-14: straight to a tune player)
- **Tunes:** Spectrum 128 game music (e.g. Afterburner, Space Harrier), usually found as `.ay`
  files (they contain the game's own Z80 player and use the Spectrum's ports 0xFFFD / 0xBFFD
  and IM 2 interrupts), or as `.psg` / `.ym` / `.vtx` register dumps.
- **Approach:** do the hard part on the PC. A Python tool (`tools/`) turns a tune into a compact
  stream of AY register writes, one frame per 1/50 s:
  - `.ay`: run its init/play routines in a small Z80 emulator and capture the OUTs.
  - `.psg` / `.ym` / `.vtx`: read the frames directly.
  - Scale periods for 1.625 MHz, find the loop point, and compress (frames are mostly
    unchanged registers, and tunes repeat patterns, so LZ-style compression per register
    stream should fit a few minutes in well under 15K).
- **Z80 player** (sjasmplus) on the ZX81: decompress and write the registers once per frame.
  Frame timing by polling the FRAMES system variable (16436) in SLOW mode, so the display stays
  up; FAST mode would give more CPU but no picture.
- **Output:** sjasmplus writes the `.P` directly (BASIC line with a REM or a code block + RAND USR).
- **Testing:** ZEsarUX (ZX81 emulation; check its ZON-X sound option) with the DeZog VS Code
  debugger first, then the real ZX81 via TouchDuino.

## Build / tools
- No system Python: `~/.platformio/penv/Scripts/python.exe` (PlatformIO's).
- sjasmplus, ZEsarUX, DeZog: to be installed (not yet).

## Status
- [ ] Tools installed (sjasmplus, ZEsarUX, DeZog)
- [ ] Converter: .psg/.ym input, period scaling, compression
- [ ] Converter: .ay input (Z80 emulation)
- [ ] Z80 player + .P output, tested in ZEsarUX
- [ ] Plays on the real ZX81 + ZXEightyZON, loaded from TouchDuino
