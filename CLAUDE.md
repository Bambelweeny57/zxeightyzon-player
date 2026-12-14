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
- No system Python: `~/.platformio/penv/Scripts/python.exe` (PlatformIO's, Python 3.11+; enough
  for the converter, no separate install needed).
- **sjasmplus 1.24.1:** `D:/Github/Tools/sjasmplus/sjasmplus-1.24.1.win/sjasmplus.exe`
- **ZEsarUX 13.0:** `D:/Github/Tools/zesarux/ZEsarUX_windows-13.0/zesarux.exe` (`--machine ZX81`,
  `--zx8081mem 16`, `--enable-remoteprotocol` for DeZog). Its ZON-X81 emulation
  (src/operaciones.c) takes latch on 0xDF or 0xCF and data on 0x0F or 0x1F, the same as the
  ZXEightyZON, so use 0xDF / 0x0F. Check which AY clock it uses for the ZX81: if it is the
  Spectrum's 1.7734 MHz, tunes scaled for 1.625 MHz will sound about 8% sharp in the emulator
  only.
- **DeZog:** VS Code extension, installed by the user.
- Downloads are kept in `D:/Github/Tools/_dl` (outside the repo).

## Layout and usage
- `tools/build.py <tune> [--song N] [--start F --frames N] [--loop F]` (or `--test scale|tone`):
  converts the tune (`tools/ayconv.py`), assembles `src/player.asm` with sjasmplus and writes
  `build/<name>.p`. `build/song.bin` and `build/screen.bin` are the intermediate files.
- `tools/ayconv.py`: readers for .ay (`tools/ayfile.py` runs the tune's own player on
  `tools/z80.py`), .psg, .ym, .vtx (`tools/lha.py` unpacks LHA). Scales periods for 1.625 MHz,
  encodes frames as register deltas, compresses with nested whole-frame back-references (format
  in the ayconv docstring) and checks the result by decoding it again.
- `tools/emucheck.py build/x.p --frames N`: runs the .P headless in ZEsarUX over ZRCP, records
  every OUT to 0xDF / 0x0F and checks them against `build/song.bin` (build that .P last).
  ZRCP needs `enter-cpu-step` before `run`, and the checker waits for the tape load to finish
  first (entering step mode during the load drops the connection).
- `tunes/` is git-ignored (copyrighted game music).

## Findings (2026-12-14)
- ZEsarUX plays the ZON-X on the ZX81 at 1.625 MHz (440 Hz test tone measured 438 Hz), so
  scaled tunes sound right in the emulator.
- tools/z80.py checked against ZEsarUX's own .ay player: 1480 of 1480 AY writes identical.
- .ay loops are found by an exact repeat of the whole machine state at a frame boundary.
- Afterburner (2 songs): exact loops, 5.3K and 7.4K compressed; .P files 6.5K and 8.6K. Song 1
  sounds right in ZEsarUX. Song 2 sounds odd, but the same as the original .ay in ZEsarUX's
  128K AY player, so that is the tune itself; the user dropped it.
- D.N.A. Warrior: its player adds a pseudo-random detune to channel B every frame, so the
  233 s tune barely repeats (39K compressed). Dropped by the user. Tunes like it would need
  the original player running on the ZX81 instead (relocation, port patching, IX/AF' clash
  with the SLOW-mode display).

## Status
- [x] Tools installed (sjasmplus, ZEsarUX; DeZog by the user) 2026-12-14
- [x] Converter: .psg/.ym/.vtx input, period scaling, compression (readers untested: no files yet)
- [x] Converter: .ay input (Z80 emulation)
- [x] Z80 player + .P output, tested in ZEsarUX (emucheck: AY writes match the stream)
- [x] Plays on the real ZX81 + ZXEightyZON, loaded from TouchDuino 2026-12-14 (Afterburner song 1,
      pitch right at 1.625 MHz)

## Ideas for later (user, 2026-12-14; to think about at the weekend)
- Run .ay files on the ZX81 itself, converting in real time (the tune's own Z80 player on the
  ZX81: relocation from 0xC000+ into 16K, Spectrum ports 0xFFFD/0xBFFD to 0xDF/0x0F (careful:
  C = 0xFD on the ZX81 turns the NMI off), period scaling, IX/AF' clash with SLOW mode).
  Would also handle tunes like D.N.A. Warrior.
- Three-channel level bars on screen (volumes R8-R10 per frame).
