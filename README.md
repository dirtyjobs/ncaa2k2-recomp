# NCAA College Football 2K2: Road to the Rose Bowl — native Linux recompilation

<p align="center">
  <img src="assets/ncaa2k2-cover-art.jpg" alt="NCAA College Football 2K2: Road to the Rose Bowl cover art" width="250">
</p>

A native Linux port of **NCAA College Football 2K2: Road to the Rose Bowl** (Sega Sports /
Visual Concepts, 2001, Sega Dreamcast, USA) built by **static recompilation** of the SH-4 game
code with [dcrecomp](https://github.com/sp00nznet/dcrecomp). The PowerVR2 renderer, AICA sound,
GD-ROM, Maple controller and VMU are handled by the hal layer; the SH-4 game binary itself is
translated ahead of time to C and compiled natively. There is no emulator, no interpreter and no
BIOS in the loop.

![Header](assets/art-header.png)

## Status

**Playable end to end (v0.1.3).** The port boots through the Dreamcast loader, plays the intro
movie, reaches the main menu, team select, coin toss and play calling, and runs full games with
the 3D field, players, HUD, commentary, PA and stadium audio, controller/keyboard input and VMU
saving. Testing on this release covered repeated multi-hour games on two machines; the original
freeze bugs (SH-4 clock wrap and an AICA voice-completion race) are fixed.

### Known issues

- Online play is untested; there is no modem/netplay support.
- The port is x86-64 Linux only. There is no Windows/macOS build in this release.

## Screenshots

All screenshots are captured from the native port at 640x480.

| | |
|---|---|
| ![Title screen](assets/shot-title.png) **Title screen** | ![Main menu](assets/shot-menu.png) **Main menu** |
| ![Coin toss](assets/shot-coin-toss.png) **Coin toss** | ![Play calling](assets/shot-play-call.png) **Play calling** |
| ![Field goal](assets/shot-field-goal.png) **Field goal attempt** | ![Gameplay](assets/shot-gameplay.png) **Gameplay** |

## Download and play

Grab the AppImage from the [Releases](../../releases) page:

```sh
chmod +x NCAA2K2Recomp-linux-x86_64-v0.1.3.AppImage
./NCAA2K2Recomp-linux-x86_64-v0.1.3.AppImage /path/to/your/gdi-folder
```

Point it at the folder that contains your own GDI dump (`track01.bin`, `track03.bin`,
`track05.bin` and the `.gdi`), or at the `.gdi` file itself. Launching the AppImage from the
desktop with no arguments opens a native folder picker on first run and validates the
selection. On first launch the launcher:

1. remembers the disc folder for next time,
2. extracts `1ST_READ.BIN` from your own GDI data track into `~/.local/share/ncaa2k2/disc/`
   (this needs `python3` once; no game file is downloaded or bundled),
3. copies a blank VMU image there if you do not have one yet, and
4. starts the game.

After that, just run the AppImage with no arguments. Saves live in
`~/.local/share/ncaa2k2/disc/vmu.bin`; delete that file to start with a fresh memory card.

### Controls

On first launch the game may show the Dreamcast "No VMU found" prompt; the blank VMU is
inserted automatically, so press **A** (or **Enter** on the keyboard) to continue if it appears.

| Action | Keyboard | Controller |
|---|---|---|
| D-pad | Arrow keys | D-pad |
| A | Z | A / Cross |
| B | X | B / Circle |
| X | A | X / Square |
| Y | S | Y / Triangle |
| Start | Enter | Start |
| L trigger | Q | Left trigger |
| R trigger | W | Right trigger |
| Analog stick | — | Left stick |
| Fullscreen | F11 | — |

Close the game window (or `Ctrl+C` in the terminal) to quit. Controllers are auto-detected via
SDL2; the first supported controller plugged in is used.

### Requirements

- 64-bit x86 Linux with glibc 2.35 or newer (Ubuntu 22.04+, Debian 12+, Fedora 36+, Mint 21+)
- SDL2 (bundled in the AppImage), GLEW and OpenGL 3.3 (Mesa llvmpipe works; ~30 fps)
- An X11 or XWayland display

## How it works

- `1ST_READ.BIN` is the Dreamcast loader; `MAIN.BIN` is the 8 MB SH-4 game image.
- [dcrecomp](https://github.com/sp00nznet/dcrecomp) translates both SH-4 binaries to C at build
  time and provides the Dreamcast hardware layer (PowerVR2, AICA, GD-ROM, Maple/VMU).
- The 82 patches in `patches/` are applied to dcrecomp before translation. They fix recompiler
  and HLE behaviour the game depends on: instruction/delay-slot handling, interrupt delivery,
  GD-ROM streaming, AICA register semantics, the SH-4 timer wrap, PVR2 rendering fixes and more.
  The last four (0079-0082) fix the two long-standing freezes (the SH-4 microsecond clock
  wrap at 5 h 07 min and the AICA voice-completion race that could deadlock a streaming sound
  queue), add 4:3 letterbox scaling with F11 fullscreen, and make CMake find GLEW/OpenGL on
  Debian/Ubuntu so the windowed renderer is actually built.
- `tools/` contains the build pipeline, post-translation fixups, disc helpers and analysis
  scripts. All generated game code and disc data are local and gitignored; nothing derived from
  the game image is published.

## Building from source

You need your own disc rip plus SDL2, GLEW and OpenGL development packages, CMake, GCC and
Python 3. This mirrors the development pipeline; the prebuilt AppImage is the supported route
for players.

```sh
git clone --recurse-submodules https://github.com/dirtyjobs/ncaa2k2-recomp.git
cd ncaa2k2-recomp

# Extract your own disc locally (nothing here is committed):
#   disc/MAIN.BIN, disc/1ST_READ.BIN  - from your GDI
#   export DCRECOMP_GDI_DIR=/path/to/your/gdi-folder

python3 tools/apply_runtime_patches.py          # apply patches/0001..0082 to dcrecomp
python3 dcrecomp/tools/static_recompile.py disc/MAIN.BIN src/game include/game --base 0x0C010000
python3 tools/patch_dispatch.py
python3 tools/patch_rte.py
python3 tools/patch_ctx_switch.py
python3 tools/patch_delay_calls.py
python3 tools/loader_gen.py                     # loader tree + 1ST_READ.BIN
python3 tools/p272_fov_fix.py
python3 tools/p348_mc_preserve.py
python3 tools/p287_slice_rewind.py
python3 tools/p349_delay_slot_irq.py

cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target ncaa2k2 -j"$(nproc)"
```

The result is `build/ncaa2k2`. To run it from the source tree:

```sh
export DCRECOMP_GDROM=1 DCRECOMP_BOOT_LOADER=1 DCRECOMP_WINDOW=1 \
       DCRECOMP_KEEP_SAMPLER=1 DCRECOMP_TA_ASYNC=1
export DCRECOMP_GDI_DIR=/path/to/your/gdi-folder
./build/ncaa2k2 disc/1ST_READ.BIN
```

To rebuild an AppImage, install `appimagetool` and run
`packaging/build_appimage.sh build/ncaa2k2`.

## Repository layout

```
assets/            cover art, art crops, icon and screenshots
dcrecomp/          submodule: SH-4 recompiler + Dreamcast hardware layer
patches/           dcrecomp patches 0001-0082 (freeze fixes 0079/0080, scaling 0081, CMake GLEW 0082)
tools/             translation, fixup and disc scripts
main.c stubs.c     port entry point and unimplemented-call stubs
packaging/         AppRun, desktop entry, blank VMU image, AppImage helper
analysis/          seed address lists used by the translation pipeline
CMakeLists.txt     builds dcrecomp_core + ncaa2k2
```

## Credits

- [sp00nznet/dcrecomp](https://github.com/sp00nznet/dcrecomp) — the Dreamcast static
  recompiler and HLE that makes this port possible.
- [mstan/segagenesisrecomp](https://github.com/mstan/segagenesisrecomp) — the project structure
  and tooling conventions this release follows.
- The [Flycast](https://github.com/flyinghead/flycast) and Reicast teams — reference hardware
  behaviour used while bringing up the PowerVR2, AICA and GD-ROM layers.
- Cover art: *NCAA College Football 2K2: Road to the Rose Bowl*, Sega Sports / Visual Concepts,
  2001; image via Wikipedia, used for identification only.
- Screenshots and testing from the native port on x86-64 Linux.

## License

Project glue (`main.c`, `stubs.c`, `tools/`, `packaging/` and the patches) is MIT-licensed — see
`LICENSE`. The `dcrecomp` submodule is GPL-2.0; the combined port is distributed under GPL-2.0.

This is a fan preservation project. It is not affiliated with or endorsed by Sega, Visual
Concepts, 2K Sports or the NCAA. No game code, disc data, BIOS or assets from the original game
are included in this repository or its release assets. You must supply your own legally acquired
disc dump.
