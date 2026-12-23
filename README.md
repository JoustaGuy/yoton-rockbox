# Rockbox on the Yoton YM03

A port of [Rockbox](https://www.rockbox.org) to the Yoton YM03 MP3 player
(Actions ATJ2157: Cortex-M4 at 48 MHz, 320 KiB SRAM, 8 MiB SPI NOR, microSD,
128×128 LCD), plus the tools used to bring it up over USB.

Status, hardware notes and design: [FINDINGS.md](FINDINGS.md) (sections 13–14
cover the current state of the port and daily-driver optimizations).

## Layout

* `patches/` – the Rockbox port as numbered patches against upstream Rockbox
  (`0001`–`0016`, branched from Rockbox commit `da70363db3`).
* `yoton.py` – USB access to the player: boot-ROM recovery mode (ADFU), a small
  RAM monitor (`ymon`), NOR read/write, payload execution.
* `payloads/` – bare-metal code run from RAM or installed to NOR: the two-stage
  boot stub (`ym03boot1.c`, `ym03stub.c`), the NOR programmer, probes.
* `tools/ym03_pagelink.py` – links the demand-paged firmware (resident image +
  page store) using the profiled hot-section list `tools/ym03_hot.txt`.
* `tools/ym03_sdcard.py` – compiles the codecs and plugins that fit in RAM and
  assembles a lean, ready-to-copy `.rockbox/` folder for the microSD card
  (stripping bitmap theme assets like `cabbiev2` that exceed YM03's RAM).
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
* Copy the `sd-card/.rockbox` folder generated in step 4 above to the root of
  your FAT32 microSD card, along with your music, then safely unmount/eject.
* **Theme / RAM note:** Avoid bitmap backdrops or full bitmap themes like
  `cabbiev2` (its RGB565 bitmaps alone require ~96 KiB vs. the YM03's ~62 KiB
  `buflib` audio pool and will starve playback / blank WPS). Solid/gradient UI
  colors, built-in `08-Rockfont`, and built-in monochrome icons use zero extra
  RAM; `tools/ym03_sdcard.py` bundles 6 safe `.fnt` font options (~5–6 KiB each
  when active).

## Boot Keys & Recovery

* **Normal power-on (no key):** boots Rockbox.
* **Hold Select at power-on:** boots the untouched stock firmware.
* **Hold Right at power-on:** enters boot-ROM ADFU recovery mode.
* **Uninstall / restore stock sector 0** (in ADFU mode, with your
  `dumps/nor_backup_8m.bin` present):

```bash
python3 tools/ym03_install.py build/ym03-main restore-vendor
```
