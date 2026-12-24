#!/usr/bin/env python3
"""Build fitting codecs/plugins and assemble a lean .rockbox/ tree for the SD card.

  python3 tools/ym03_sdcard.py BUILDDIR OUTDIR

Compiles all loadable codecs and plugins that fit in the YM03's memory limits
(ignoring oversized targets that fail to link), runs Rockbox's buildzip.pl to
populate OUTDIR/.rockbox/ (codecs, plugins, codepages, viewers.config, failsafe
WPS), strips heavy bitmap themes (cabbiev2 backdrops/icons/WPS) that exceed
YM03's ~62 KiB buflib RAM, compiles 6 safe .fnt font options, prunes unusable
overlay-only plugin stubs, and creates OUTDIR/Playlists/.

OUTDIR can be a local staging folder (e.g. sd-card) or the mount point of a
FAT32-formatted microSD card.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ROCKBOX_DIR = os.path.join(ROOT, "ext", "rockbox")

# Overlay stubs that compile as tiny loaders but require a large audio buffer
# at fixed RAM addresses (see FINDINGS.md section 13).
OVERLAY_STUBS = {
    "chessbox.rock",
    "chessbox.ovl",
    "goban.rock",
    "goban.ovl",
    "pictureflow.rock",
    "pictureflow.ovl",
    "rockboy.rock",
    "rockboy.ovl",
    "zxbox.rock",
    "zxbox.ovl",
}


# Curated safe .fnt options compiled from Rockbox BDF sources (~5-6 KiB
# buflib RAM each when active, leaving ~56 KiB for audio).
SAFE_FONTS = [
    "10-Nimbus",
    "10-Adobe-Helvetica",
    "12-Nimbus",
    "12-Adobe-Helvetica",
    "12-ProFont",
    "14-Nimbus",
]


def ensure_convbdf(build):
    for candidate in (
        os.path.join(build, "tools", "convbdf"),
        os.path.join(build, "convbdf"),
    ):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    out = os.path.join(build, "ym03_convbdf")
    src = os.path.join(ROCKBOX_DIR, "tools", "convbdf.c")
    subprocess.run(["gcc", "-O2", "-o", out, src], check=True)
    return out


def main():
    args = [a for a in sys.argv[1:] if a != "--verbose"]
    verbose = "--verbose" in sys.argv[1:]
    if len(args) != 2:
        sys.exit(__doc__)

    build = os.path.abspath(args[0])
    outdir = os.path.abspath(args[1])

    if not os.path.isfile(os.path.join(build, "rockbox.ym03")):
        sys.exit(
            f"missing {os.path.join(build, 'rockbox.ym03')} — run "
            f"tools/ym03_pagelink.py {sys.argv[1]} link first"
        )

    env = os.environ.copy()
    env["PATH"] = os.path.join(HERE, "xbin") + ":" + env.get("PATH", "")
    jobs = str(os.cpu_count() or 4)

    out = None if verbose else subprocess.DEVNULL

    print("Building loadable codecs (skipping codecs too large for YM03)...")
    subprocess.run(
        ["make", "-k", f"-j{jobs}", "codecs"],
        cwd=build,
        env=env,
        stdout=out,
        stderr=out,
    )

    # configure sets plugins="" for yotonym03; regenerate make.dep with
    # ENABLEDPLUGINS=yes so plugin targets are included.
    dep = os.path.join(build, "make.dep")
    if os.path.exists(dep):
        os.remove(dep)

    print("Building plugins (skipping plugins too large for YM03)...")
    subprocess.run(
        ["make", "-k", f"-j{jobs}", "ENABLEDPLUGINS=yes", "rocks"],
        cwd=build,
        env=env,
        stdout=out,
        stderr=out,
    )

    os.makedirs(outdir, exist_ok=True)
    buildzip = os.path.join(ROCKBOX_DIR, "tools", "buildzip.pl")
    subprocess.run(
        [
            buildzip,
            f"--install={outdir}",
            "-m", "yotonym03",
            "-i", "134",
            "-r", ROCKBOX_DIR,
            "--rbdir=/.rockbox",
            "-f", "0",
            "-DYOTON_YM03",
            "rockbox.ym03",
        ],
        cwd=build,
        env=env,
        check=True,
    )

    rb = os.path.join(outdir, ".rockbox")
    os.makedirs(os.path.join(outdir, "Playlists"), exist_ok=True)

    # Firmware lives in NOR, not on the SD card.
    ym03_copy = os.path.join(rb, "rockbox.ym03")
    if os.path.exists(ym03_copy):
        os.remove(ym03_copy)

    # Remove bitmap theme assets (cabbiev2 backdrops/WPS/icons/fonts demand
    # ~96+ KiB of RGB565 buflib RAM vs ~62 KiB total audiobuffer, starving
    # playback and leaving WPS black). Keep only text-only rockbox_failsafe.*
    # so Rockbox uses zero-RAM built-in 08-Rockfont, built-in icons, and
    # solid/gradient UI colors.
    for empty_dir in ("backdrops", "fonts", "icons", "themes"):
        d = os.path.join(rb, empty_dir)
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d, exist_ok=True)

    # Install curated safe .fnt options so users can choose text sizes under
    # Settings -> Theme Settings -> Font without bitmap theme overhead.
    convbdf = ensure_convbdf(build)
    fonts_dst = os.path.join(rb, "fonts")
    n_fonts = 0
    for font in SAFE_FONTS:
        bdf = os.path.join(ROCKBOX_DIR, "fonts", f"{font}.bdf")
        if os.path.isfile(bdf):
            subprocess.run(
                [convbdf, "-f", "-o", os.path.join(fonts_dst, f"{font}.fnt"), bdf],
                check=True,
                stdout=out,
                stderr=out,
            )
            n_fonts += 1

    wps_dir = os.path.join(rb, "wps")
    if os.path.isdir(wps_dir):
        for entry in os.listdir(wps_dir):
            if not entry.startswith("rockbox_failsafe."):
                p = os.path.join(wps_dir, entry)
                if os.path.isdir(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)

    # Prune unusable overlay plugin stubs.
    removed = []
    rocks_dir = os.path.join(rb, "rocks")
    for dirpath, _, filenames in os.walk(rocks_dir):
        for fn in filenames:
            if fn in OVERLAY_STUBS:
                os.remove(os.path.join(dirpath, fn))
                removed.append(fn)

    codecs_dir = os.path.join(rb, "codecs")
    n_codecs = (
        len([f for f in os.listdir(codecs_dir) if f.endswith(".codec")])
        if os.path.isdir(codecs_dir)
        else 0
    )
    n_rocks = sum(
        1
        for _, _, fns in os.walk(rocks_dir)
        for f in fns
        if f.endswith(".rock")
    )
    print(
        f"Assembled {rb}: {n_codecs} codecs, {n_rocks} plugins, {n_fonts} fonts "
        f"(excluded {len(removed)} overlay stubs: {', '.join(sorted(removed)) or 'none'})"
    )


if __name__ == "__main__":
    main()
