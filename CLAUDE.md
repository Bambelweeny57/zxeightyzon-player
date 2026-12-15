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
  `build/<name>.p` (.ay: named "Game - Song"). `build/song.bin` and `build/screen.bin` are the intermediate files.
- `tools/ayconv.py`: readers for .ay (`tools/ayfile.py` runs the tune's own player on
  `tools/z80.py`), .psg, .ym, .vtx (`tools/lha.py` unpacks LHA). Scales periods for 1.625 MHz,
  splits the registers into 9 streams (tone and volume per channel, noise, mixer, envelope),
  compresses them with nested back-references (format in the ayconv docstring) and checks the
  result by decoding it again.
- `tools/simcheck.py` (run by build.py): runs the assembled player in tools/z80.py for 20000
  frames and compares every AY write with `build/<name>.song`.
- `tools/emucheck.py build/x.p --frames N`: runs the .P headless in ZEsarUX over ZRCP, records
  every OUT to 0xDF / 0x0F and checks them against `build/<name>.song`. With `--timing` it checks
  instead that the player never misses a frame in SLOW mode.
  ZRCP needs `enter-cpu-step` before `run`, and the checker waits for the tape load to finish
  first (entering step mode during the load drops the connection).
- `tunes/` is git-ignored (copyrighted game music).

## Findings (2026-12-14)
- ZEsarUX plays the ZON-X on the ZX81 at 1.625 MHz (440 Hz test tone measured 438 Hz), so
  scaled tunes sound right in the emulator.
- tools/z80.py checked against ZEsarUX's own .ay player: 1480 of 1480 AY writes identical.
- .ay loops are found by an exact repeat of the whole machine state at a frame boundary, else
  from a long repeat in the register output, else the file's length (or 10 minutes) is used.
- 2026-12-15: 9 separate streams instead of whole frames made tunes 3 to 5 times smaller,
  because tunes repeat per channel (Afterburner 1: 5.3K to 1.3K; Outrun 1: 24.6K to 5.7K;
  D.N.A. Warrior: 39K to 8.6K, so it fits after all). All the music in `tunes/` now fits.
- Player timing in ZEsarUX with the level bars: 0 late frames in 4000 for each of 7 tunes.
- Marauder's title tune sounds fuzzy (noise on channel C), but so does the original .ay.
- Level bars (2026-12-15): `bars` in player.asm draws A, B, C as 16-step bars in rows 12-19 after
  the music of each frame: up at once, down one step per frame. Muted channels and finished
  envelopes show nothing, repeating envelopes show full. The layout is also in ayconv.py (BAR_*);
  simcheck.py checks the bars every frame. The user likes the look and timing (Outrun, ZEsarUX).
- Afterburner uses envelope mode without ever writing R13, so `silence` sets R13 = 0 first.
- emucheck.py is slow (10-20 frames a second): give it time. Killing it early looks like a
  dropped ZRCP connection. `--port` lets several run at once.
- The user's ZX81 runs about 2.3% fast, measured from iPad recordings of Outrun matched against
  the stream: pitch +40 cents (AY clock about 1.66 MHz, so CPU about 3.33 MHz) and 51.8 frames/s.
  Its clock is a 6.5 MHz resonator (board: `D:\Github\Repos\ZX81\zx81c`), so it runs at ~6.65 MHz.
  A ZX81 at exactly 3.25 MHz gives 50.65 (310 lines x 207 T), so tunes always play a little
  fast. The speed was the same in all 6 clips: no slowing down. Not worth correcting by default.
- `video/` is git-ignored (recordings of the real machine).
- Player state is at 0x7D00 (not in the .P), so the .P must end by 0x7C80 (ASSERT).
- Afterburner song 2 sounds odd, but the same in the original .ay; dropped by the user.

## Status
- [x] Tools installed (sjasmplus, ZEsarUX; DeZog by the user) 2026-12-14
- [x] Converter: .psg/.ym/.vtx input, period scaling, compression (readers untested: no files yet)
- [x] Converter: .ay input (Z80 emulation)
- [x] Z80 player + .P output, tested in ZEsarUX (emucheck: AY writes match the stream)
- [x] Plays on the real ZX81 + ZXEightyZON, loaded from TouchDuino 2026-12-14 (Afterburner song 1,
      pitch right at 1.625 MHz)
- [x] 9-stream player with level bars on the real ZX81, loaded from TouchDuino 2026-12-15
      (Outrun - Magical Sound Shower, D.N.A. Warrior and Cybernoid 2 title; picture, bars and music all good)

## Ideas for later (user, 2026-12-14; to think about at the weekend)
- Run .ay files on the ZX81 itself, converting in real time (the tune's own Z80 player on the
  ZX81: relocation from 0xC000+ into 16K, Spectrum ports 0xFFFD/0xBFFD to 0xDF/0x0F (careful:
  C = 0xFD on the ZX81 turns the NMI off), period scaling, IX/AF' clash with SLOW mode).
