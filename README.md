# Rockbox on the Yoton YM03

A daily-driver fork of [timschmidt/yoton-rockbox](https://github.com/timschmidt/yoton-rockbox)
porting [Rockbox](https://www.rockbox.org) to the Yoton YM03 MP3 player
(Actions ATJ2157: Cortex-M4 at 48 MHz, 320 KiB SRAM, 8 MiB SPI NOR, microSD,
128×128 LCD), plus the USB bring-up and flashing tools.

### Highlights of this fork (`0005`–`0019`)

* **Clean hardware audio (`0007`, `0008`):** Matches the stock `AUD_DEV.DRV`
  DAC/PA setup and replaces software volume scaling with a native ATJ2157
  hardware DAC volume codec (`-72..0 dB`, soft-ramp, mute-on-stop) — removes
  background DAC buzz and expands usable volume headroom.
* **2.8× larger audio RAM (`0005`, `0006`, `0009`–`0012`):** Frees ~40 KiB of
  SRAM0 (giving **61.7 KiB** `audiobuffer`, vs. ~22 KiB stock port) while
  keeping full `.rock` plugin ABI compatibility (`rockbox_api = 0x604`).
* **Gapless transitions & smooth UI (`0013`–`0015`, `0018`):** Eliminates
  end-of-track stalls and transition stutter, fixes duplicate WPS seek bars,
  sleeps the ST7735S LCD panel with the backlight, and yields during the 120 ms
  screen-wake delay so audio never underruns on wake.
* **Fast main-menu `Shuffle All` & quality-of-life (`0016`, `0017`, `0019`):**
  One-click `Shuffle All` streaming 8 KiB sector-aligned `CMD25` writes to
  `/.rockbox/shuffle_all.m3u8` (up to 2000 tracks by default), real USB VBUS /
  charging status monitoring, 4.8 V BATADC scaling, `Filter First Keypress`
  enabled by default, and 6 safe bundled `.fnt` font sizes.

Status, hardware notes and design: [FINDINGS.md](FINDINGS.md) (sections 13–14
cover the current state of the port and daily-driver optimizations).

## Layout

* `patches/` – the Rockbox port as numbered patches against upstream Rockbox
  (`0001`–`0019`, branched from Rockbox commit `da70363db3`).
* `yoton.py` – USB access to the player: boot-ROM recovery mode (ADFU), a small
  RAM monitor (`ymon`), NOR read/write, payload execution.
* `payloads/` – bare-metal code run from RAM or installed to NOR: the two-stage
  boot stub (`ym03boot1.c`, `ym03stub.c`), the NOR programmer, probes.
* `tools/ym03_pagelink.py` – links the demand-paged firmware (resident image +
  page store) using the profiled hot-section list `tools/ym03_hot.txt`.
* `tools/ym03_sdcard.py` – compiles the codecs and plugins that fit in RAM and
  assembles a lean, ready-to-copy `.rockbox/` + `Playlists/` tree for the
  microSD card (bundling 6 safe `.fnt` fonts and stripping heavy bitmap themes
  like `cabbiev2` that exceed YM03's RAM).
* `tools/ym03_install.py` – stages Rockbox to NOR and installs/restores the boot
  stub (`stage`, `flash-stub --i-have-a-backup`, `restore-vendor`).
* `tools/ym03_maintest.py` – boots a build from RAM in test mode and reads the
  results back (playback timing, UI key injection, fault/CPU profiles, …).

## Prerequisites (Linux)

* ARM cross-compiler (`arm-none-eabi-gcc` / `gcc-arm-none-eabi` + binutils)
* `git`, `make`, `perl`, `gcc` (host compiler for Rockbox build tools)
* Python 3 with `pyusb` (`python3-usb` / `pip install pyusb`); `pillow` is
  optional for `yoton.py screenshot` / `ym03_maintest.py`
* udev permissions for non-root USB and `/dev/sg*` access:

```bash
sudo cp 99-actions-yoton.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

## Building

*(Want to skip installing `arm-none-eabi-gcc` and cloning Rockbox? Extract the
pre-built archive from the GitHub **Releases** page into your clone of this repo
and jump straight to **Installing on a Stock Yoton YM03**.)*

`tools/xbin` provides the `arm-elf-eabi-*` symlinks Rockbox's build system
expects (pointing to `/usr/bin/arm-none-eabi-*`).

```bash
git clone https://github.com/JoustaGuy/yoton-rockbox
cd yoton-rockbox

# 1. Clone Rockbox at the matching base commit and apply all port patches
git clone https://github.com/Rockbox/rockbox ext/rockbox
git -C ext/rockbox checkout da70363db3f96b12af2808c9aa879b3ac9c5e8f8
git -C ext/rockbox am "$PWD"/patches/*.patch
# (If git reports "Committer identity unknown", configure user.name/user.email first)

# 2. Configure and build the demand-paged firmware
mkdir -p build/ym03-main
(export PATH="$PWD/tools/xbin:$PATH"
 cd build/ym03-main && ../../ext/rockbox/tools/configure --target=yotonym03 --type=N)
python3 tools/ym03_pagelink.py build/ym03-main link

# 3. Build all USB/NOR helper payloads and the two-stage NOR boot stub
make -C payloads

# 4. Assemble lean .rockbox/ (loadable codecs, working plugins, failsafe WPS)
python3 tools/ym03_sdcard.py build/ym03-main sd-card
```

*(Pass `EXTRA_DEFINES=-DYM03_TESTMODE` when building for `tools/ym03_maintest.py`
profiling/key-injection harnesses; test hooks are compiled out of normal release
builds.)*

## Installing on a Stock Yoton YM03

> **Safety warning:** Different hardware revisions of the Yoton YM03 exist.
> Always verify the chip ID and SPI NOR JEDEC ID **and** save a full 8 MiB NOR
> backup of your specific unit before writing anything to NOR.

### 1. Enter ADFU recovery mode and verify hardware

Plug in the stock player over USB (it appears as `10d6:1101` / `/dev/sg0`), then
reboot it into boot-ROM ADFU mode (`10d6:10d6`):

```bash
python3 actions_probe.py --sg /dev/sg0 adfu-reboot
```

*(You can also enter ADFU at any time by holding **Right** while powering on or
plugging in USB.)*

Confirm this unit has the supported **ATJ2157** SoC and **8 MiB Zbit SPI NOR**:

```bash
python3 actions_probe.py --usb adfu-info        # must print: chip id 0x3051 -> ATJ2157
python3 yoton.py run payloads/spiid.bin         # must contain JEDEC ID: 5e 40 17
```

Do **not** proceed if either ID differs.

### 2. Back up your unit's full 8 MiB SPI NOR

`tools/ym03_install.py` requires **both** the raw and descrambled 8 MiB backups
under `dumps/` (keep these files somewhere safe):

```bash
mkdir -p dumps
python3 yoton.py nordump 0 0x800000 dumps/nor_backup_8m.bin
python3 yoton.py nordump --descramble 0 0x800000 dumps/nor_descrambled_8m.bin
```

### 3. Stage Rockbox and install the boot stub

```bash
python3 tools/ym03_install.py build/ym03-main stage
python3 tools/ym03_install.py build/ym03-main flash-stub --i-have-a-backup
```

### 4. Cold-boot into Rockbox and copy `.rockbox/` to the microSD card

Reboot out of ADFU into Rockbox:

```bash
python3 yoton.py run payloads/bkflag.bin --args 1
python3 yoton.py run payloads/wdreset.bin       # USB disconnect error here is normal
```

Rockbox enumerates over USB as `10d6:1157` (`Rockbox media player`).

* **MicroSD format:** Rockbox requires **MBR + FAT32**. Large microSD cards
  (64–256 GB) typically ship as exFAT and must be reformatted to MBR + FAT32
  first.
* Copy the `sd-card/.rockbox` and `sd-card/Playlists` folders generated in
  step 4 above to the root of your FAT32 microSD card, along with your music,
  then safely unmount/eject.
* **Theme / RAM note:** Avoid bitmap backdrops or full bitmap themes like
  `cabbiev2` (its RGB565 bitmaps alone require ~96 KiB vs. the YM03's ~62 KiB
  `buflib` audio pool and will starve playback / blank WPS). Solid/gradient UI
  colors, built-in `08-Rockfont`, and built-in monochrome icons use zero extra
  RAM; `tools/ym03_sdcard.py` bundles 6 safe `.fnt` font options (~5–6 KiB each
  when active).

## Updating an Already-Installed Player

Once the boot stub is installed and your NOR backup is safely saved, firmware
updates only rewrite the Rockbox staging region (never sector 0):

```bash
# With Rockbox plugged in (10d6:1157, unmounted), or hold Right while plugging in:
python3 actions_probe.py --sg /dev/sg0 adfu-reboot
sleep 3
python3 tools/ym03_install.py build/ym03-main stage
python3 yoton.py run payloads/bkflag.bin --args 1
python3 yoton.py run payloads/wdreset.bin       # USB disconnect error is normal
```

## Controls & Boot Keys

| Context | Key | Action |
|---|---|---|
| **Boot** | *(none)* | Boot Rockbox (3 failed boots fall back to ADFU automatically) |
| **Boot** | Hold **Select** | Boot untouched stock Yoton firmware |
| **Boot** | Hold **Right** | Enter boot-ROM ADFU recovery mode (`10d6:10d6`) |
| **Menus / Lists** | **Up / Down** | Move selection |
| **Menus / Lists** | **Select** / **Right** | Open / confirm (hold **Select** = context menu) |
| **Menus / Lists** | **Back** / **Left** | Back (hold **Back** = jump to Now Playing) |
| **Menus / Lists** | **Menu** | Main menu (hold **Menu** = Quick Screen) |
| **Menus / Lists** | **Vol+ / Vol−** | Adjust hardware DAC volume directly from lists |
| **Now Playing** | **Select** / **Power** | Play / Pause (hold **Select** = context menu) |
| **Now Playing** | **Left / Right** | Previous / Next track (hold = rewind / fast-forward) |
| **Now Playing** | **Up / Down** or **Vol+ / Vol−** | Volume up / down (`-72..0 dB`) |
| **Now Playing** | **Back** | Return to browser (hold **Back** = stop playback) |
| **Main Menu** | **Shuffle All** | Scan `/Music` (or `/`) to `shuffle_all.m3u8`, shuffle, and play |

* **Uninstall / restore stock sector 0** (in ADFU mode, with your
  `dumps/nor_backup_8m.bin` present):

```bash
python3 tools/ym03_install.py build/ym03-main restore-vendor
```
