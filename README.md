![ZXEightyZON Player: Spectrum 128 AY music on a 16K ZX81](docs/banner.png)

# zxeightyzon-player

**Three-channel ZX Spectrum 128 game music, with moving level bars, on a 16K ZX81 from 1981.**

This player turns AY chiptunes into `.P` files for the ZX81 with the [ZXEightyZON](https://github.com/Bambelweeny57/ZXEightyZON) sound interface. A PC tool does the hard work of converting and compressing a tune. A small Z80 player then plays it on the real machine, 50 times a second, in whatever time the ZX81 has left over from drawing the screen.

<p align="center">
  <img src="docs/outrun-bars.gif" width="576" alt="The player's ZX81 screen, with the level bars for channels A, B and C moving to Outrun">
  <br><em>The level bars moving to Outrun (drawn from the tune data; no sound here, sadly)</em>
</p>

## On the real machine

| Outrun | D.N.A. Warrior |
|---|---|
| ![Outrun playing on a real ZX81](docs/outrun-zx81.jpg) | ![D.N.A. Warrior playing on a real ZX81](docs/dna-warrior-zx81.jpg) |

Both are photographed from the screen of a self-built ZX81 with 16K of RAM, loaded from [TouchDuino](https://github.com/Bambelweeny57/esp32-touchduino), an ESP32 touch-screen tape player:

<p align="center"><img src="docs/touchduino.jpg" width="480" alt="TouchDuino loading Outrun into the ZX81"></p>

## Features

- **Plays `.ay` files**, the usual format for Spectrum 128 game music. Readers for `.psg`, `.ym` and `.vtx` are included but not tested yet.
- **Long tunes in 16K.** Outrun's "Magical Sound Shower" is 3 minutes 33 seconds and takes 5.7 KB.
- **Right pitch.** Notes are adjusted for the ZXEightyZON's 1.625 MHz sound clock. Without that, Spectrum tunes would play about 8% flat.
- **Loops where the original does**, whenever the tool can find the loop point.
- **Level bars** for channels A, B and C, with the title, author and length on screen.
- **Starts by itself** after loading. Any key stops it.

## What you need

- A ZX81 with 16K of RAM and a [ZXEightyZON](https://github.com/Bambelweeny57/ZXEightyZON), or the [ZEsarUX](https://github.com/chernandezba/zesarux) emulator
- A way to load `.P` files, such as TouchDuino
- On the PC: Python 3 and [sjasmplus](https://github.com/z00m128/sjasmplus)
- Some tunes. **None are included**, because the music belongs to its composers and publishers. Project AY has a large collection of `.ay` files.

## Building a tune

Set the `SJASMPLUS` environment variable to the path of your sjasmplus program, then:

```
python tools/build.py tunes/Outrun1.ay --song 1     # build/Outrun - Magical Sound Shower.p
python tools/build.py --test scale                  # a built-in test tune, no files needed
```

Many `.ay` files hold several songs; `--song` picks one, counting from 1. Other useful options:

| Option | What it does |
|---|---|
| `--title "TEXT"` | Changes the title shown on screen |
| `--loop N` | Loops back to frame N (50 frames a second) |
| `--start N`, `--frames N` | Uses only part of a tune |

To try the result in ZEsarUX:

```
zesarux --machine ZX81 --zx8081mem 16 --ay-autoenable "build/Outrun - Magical Sound Shower.p"
```

## How it works

1. **Record.** An `.ay` file contains the game's own Z80 music player. The tool runs it in a small Z80 emulator and records what it writes to the sound chip in each 1/50 second frame. When the emulated machine returns to a state it has been in before, the tune has looped.
2. **Adjust.** Tone, noise and envelope periods are scaled from the Spectrum's 1.7734 MHz sound clock to 1.625 MHz.
3. **Compress.** The chip's registers are split into nine streams: tone and volume for each channel, then noise, mixer and envelope. Tunes repeat channel by channel, so each stream is mostly references back to something already played. This is what makes the music fit:

   | Tune | All registers together | Nine streams |
   |---|---|---|
   | Outrun - Magical Sound Shower | 24.6 KB | 5.7 KB |
   | D.N.A. Warrior - Title | 39 KB | 8.6 KB |
   | Afterburner - Title & In-Game | 5.3 KB | 1.3 KB |

4. **Play.** The Z80 player follows the nine streams directly, with no unpacking buffer. Each frame it writes the music to the sound chip first, then moves the bars. It runs in SLOW mode, so the picture stays up.

The stream format is described at the top of [tools/ayconv.py](tools/ayconv.py).

## Tunes that fit

All of these have been built as 16K `.P` files. Outrun's "Magical Sound Shower", D.N.A. Warrior, Afterburner and Cybernoid 2's "Title & In-Game" have been played on the real ZX81.

| Game | Songs | `.P` size |
|---|---|---|
| Afterburner | Title & In-Game | 2.7 KB |
| Cybernoid 2 | Title & In-Game, Hall of Fame | 4.5 to 6.3 KB |
| D.N.A. Warrior | Title | 10.0 KB |
| Marauder | Title, In-Game, Enter Your Name | 4.1 to 7.4 KB |
| Outrun | Magical Sound Shower, Splash Wave | 7.1 to 8.7 KB |
| Pac-Land | In-Game 1 to 3, High Score | 2.0 to 2.8 KB |
| Sanxion | Title, Hi-Score | 9.2 to 15.4 KB |
| Space Harrier 2 | Songs 1 to 5 | 2.2 to 3.4 KB |

A `.P` can be up to about 15.5 KB. Beeper-only tunes have nothing for the AY chip to play.

## Questions

**Can I try it without the hardware?**
Yes, in the ZEsarUX emulator, which plays the sound too. The command is under [Building a tune](#building-a-tune).

**Will it work with a ZON X-81 or another AY board?**
It should, if the board uses the ZON X-81's ports (`0xDF` to select a register, `0x0F` for data) and a 1.625 MHz sound clock. So far it has only been tested on the ZXEightyZON and in ZEsarUX. If you try another board, please [open an issue](https://github.com/Bambelweeny57/zxeightyzon-player/issues) and say how it went.

**Where can I download the `.P` files?**
There aren't any here, because the music isn't ours to give out. You can build your own from `.ay` files, with one command per tune.

**A tune won't convert, or sounds wrong. What now?**
First play the original `.ay` file in ZEsarUX's Spectrum 128 mode, as some tunes just sound like that. If the original is fine, [open an issue](https://github.com/Bambelweeny57/zxeightyzon-player/issues) with the name of the `.ay` file and the song number.

## Testing

- **Every build** is checked automatically: `tools/simcheck.py` runs the finished player for 20,000 frames and compares every sound chip write, and every level bar, with what they should be.
- **In ZEsarUX**, `tools/emucheck.py` checks the same writes on an emulated ZX81, and with `--timing` checks that no frame is ever late. Set `ZESARUX` to the emulator's path to use it.

## Files

| Path | What it is |
|---|---|
| `src/player.asm` | The ZX81 player |
| `tools/build.py` | Builds a `.P` from a tune |
| `tools/ayconv.py` | Converter and compressor |
| `tools/ayfile.py`, `tools/z80.py` | `.ay` reader and Z80 emulator |
| `tools/lha.py` | Unpacks `.ym` and `.vtx` files |
| `tools/simcheck.py`, `tools/emucheck.py` | Checks |

## Licence

The code is under the [MIT licence](LICENSE). That doesn't cover the music, which belongs to its owners.
