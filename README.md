# zxeightyzon-player

AY chiptune player for the ZX81 with the [ZXEightyZON](https://github.com/Bambelweeny57/ZXEightyZON) sound interface.

A PC tool turns AY tunes (`.ay`, `.psg`, `.ym`, `.vtx`) into a compact stream of AY register writes, scaled for the ZXEightyZON's 1.625 MHz clock. A small Z80 player plays the stream on the ZX81. The two are built together into a `.P` file, which loads from tape or from [TouchDuino](https://github.com/Bambelweeny57/esp32-touchduino).

Work in progress.
