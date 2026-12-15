"""Build a ZX81 .P file: convert a tune, then assemble the player around it.

  python tools/build.py tunes/foo.psg            -> build/foo.p
  python tools/build.py tunes/Outrun1.ay --song 2  -> build/Outrun - Splash Wave.p
                                                 (.ay: named after the game and the song)
  python tools/build.py --test scale             -> build/test-scale.p
  python tools/build.py tunes/foo.ym --loop 123  (extra options go to ayconv.py)
"""

import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SJASMPLUS = os.environ.get("SJASMPLUS", "D:/Github/Tools/sjasmplus/sjasmplus-1.24.1.win/sjasmplus.exe")


def ay_name(path, song=None):
    """'Game - Song' for a song (1 = first) in an .ay file, as a safe file name."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import ayfile
    with open(path, "rb") as fh:
        data = fh.read()
    titles = [t for t, _ in ayfile.songs(data)]
    if song is None:
        song = data[17] + 1 if data[17] < len(titles) else 1
    if not 1 <= song <= len(titles):
        raise SystemExit(f"song {song} doesn't exist: this file has {len(titles)}")

    def plain(text):
        return re.sub(r"[^a-z0-9]", "", text.lower())

    title = titles[song - 1]
    stem = os.path.splitext(os.path.basename(path))[0]
    game = re.sub(r"(?<=[a-z])1$", "", stem)        # Outrun1 is just the first rip of Outrun
    name = title if plain(title).startswith(plain(game)) else f"{game} - {title}"
    if titles.count(title) > 1:
        name += f" {song}" if not name[-1:].isdigit() else f" - Song {song}"
    name = re.sub(r"\s*\(AY\)", "", name).replace("/", " & ")
    return re.sub(r'[<>:"\\|?*\x00-\x1f]', "", name).strip(" .") or f"{stem}-{song}"


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return
    if "--test" in args:
        name = "test-" + args[args.index("--test") + 1]
    else:
        name = os.path.splitext(os.path.basename(args[0]))[0]
        if args[0].lower().endswith(".ay"):
            name = ay_name(args[0], int(args[args.index("--song") + 1]) if "--song" in args else None)
        if "--start" in args:
            name += "-from" + args[args.index("--start") + 1]
    build = os.path.join(ROOT, "build")
    os.makedirs(build, exist_ok=True)

    subprocess.run([sys.executable, os.path.join(ROOT, "tools", "ayconv.py"), *args, "--out", build],
                   check=True)
    subprocess.run([SJASMPLUS, "--nologo", "--msg=war", "-Ibuild",
                    "--fullpath", "--sld=build/player.sld", "--lst=build/player.lst", "--sym=build/player.sym", "src/player.asm"],
                   cwd=ROOT, check=True)
    out = os.path.join(build, name + ".p")
    shutil.copyfile(os.path.join(build, "player.p"), out)
    shutil.copyfile(os.path.join(build, "song.bin"), os.path.join(build, name + ".song"))
    subprocess.run([sys.executable, os.path.join(ROOT, "tools", "simcheck.py"), out], check=True)
    print(f"{os.path.relpath(out, ROOT)}: {os.path.getsize(out)} bytes")


if __name__ == "__main__":
    main()
