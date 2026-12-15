"""Build a ZX81 .P file: convert a tune, then assemble the player around it.

  python tools/build.py tunes/foo.psg            -> build/foo.p
  python tools/build.py tunes/foo.ay --song 2    -> build/foo-2.p
  python tools/build.py --test scale             -> build/test-scale.p
  python tools/build.py tunes/foo.ym --loop 123  (extra options go to ayconv.py)
"""

import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SJASMPLUS = os.environ.get("SJASMPLUS", "D:/Github/Tools/sjasmplus/sjasmplus-1.24.1.win/sjasmplus.exe")


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return
    if "--test" in args:
        name = "test-" + args[args.index("--test") + 1]
    else:
        name = os.path.splitext(os.path.basename(args[0]))[0]
        if "--song" in args:
            name += "-" + args[args.index("--song") + 1]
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
