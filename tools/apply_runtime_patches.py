#!/usr/bin/env python3
"""Restore every runtime + generator change this project makes to dcrecomp.

The dcrecomp working tree is reset between sessions, which silently drops all
of it. Run this before any recompile:

    python3 tools/apply_runtime_patches.py

Then re-translate, patch_dispatch and build as usual.
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
DC   = os.environ.get("DC_DIR") or os.path.join(PROJ, "dcrecomp")
PATCH = os.path.join(PROJ, "patches")

# 0002 and 0003 are generator edits that upstream text keeps drifting away
# from, so they live as anchored insertions in apply_dcrecomp_patches.py
# rather than as .patch files. 0001/0004/0005 are plain patches.
PLAIN = [
    "dcrecomp-0001-time-h.patch",
    "dcrecomp-0004-gdrom-entry-alias.patch",
    "dcrecomp-0005-gdrom-vccd-protocol.patch",
    "dcrecomp-0006-write-trap.patch",
    "dcrecomp-0008-irq-keep-regs.patch",
    "dcrecomp-0009-gdrom-fad-dma.patch",
    "dcrecomp-0011-pad-mask.patch",
    "dcrecomp-0018-maple-devinfo.patch",
    "dcrecomp-0019-pad-seq.patch",
    "dcrecomp-0024-texprobe-dbg.patch",
    "dcrecomp-0025-watch-all.patch",
    "dcrecomp-0026-ch2-trace.patch",
    "dcrecomp-0027-ta-async.patch",
    "dcrecomp-0028-ta-async-vblank.patch",
    "dcrecomp-0030-pvr2-textures.patch",
    "dcrecomp-0031-pvr2-fog-flip-yuv.patch",
    "dcrecomp-0032-pvr2-modvols.patch",
    "dcrecomp-0033-pvr2-background.patch",
    "dcrecomp-0034-pvr2-mipmaps.patch",
    "dcrecomp-0035-pvr2-bgquad-nonfinite.patch",
    "dcrecomp-0036-pvr2-cull-invisible.patch",
    "dcrecomp-0037-sq-mmu-prefetch.patch",
    "dcrecomp-0038-pvr2-list-depth.patch",
    "dcrecomp-0039-aica-pcm.patch",
    "dcrecomp-0040-pvr2-translucent-sort.patch",
    "dcrecomp-0041-maple-response-header.patch",
    "dcrecomp-0042-rtrap-byte-loads.patch",
    "dcrecomp-0043-sb-sbrev.patch",
    "dcrecomp-0044-maple-nop-stride.patch",
    "dcrecomp-0045-maple-vmu-slot1.patch",
    "dcrecomp-0046-maple-vmu-complete.patch",
    "dcrecomp-0047-maple-vmu-blockwrite-phases.patch",
    "dcrecomp-0048-loader-stage-bios.patch",
    "dcrecomp-0049-boundary-delay-slot-args.patch",
    "dcrecomp-0050-gdlog-env.patch",
    "dcrecomp-0051-ldc-ssr-spc.patch",
    "dcrecomp-0052-literal-load-pc.patch",
    "dcrecomp-0053-padseq-restart.patch",
    "dcrecomp-0054-vclock.patch",
    "dcrecomp-0055-bsr-boundary-delay-slot.patch",
    "dcrecomp-0056-boundary-jmp-delay-slot.patch",
    "dcrecomp-0057-arm7-ldm-pc-bank-switch.patch",
    "dcrecomp-0059-arm7-boot-at-release.patch",
    "dcrecomp-0060-boundary-cond-branch-delay-slot.patch",
    "dcrecomp-0061-delay-slot-irq-defer.patch",
    "dcrecomp-0062-pvr-yuv-converter.patch",
    "dcrecomp-0063-padseq-frames-rearm.patch",
    "dcrecomp-0064-intensity-color-clamp.patch",
    "dcrecomp-0065-depth-test-each-frame.patch",
    "dcrecomp-0066-authored-mip-levels.patch",
    "dcrecomp-0067-tex-sig-length.patch",
    "dcrecomp-0068-anisotropic-option.patch",
    "dcrecomp-0069-perspective-correct-interp.patch",
    "dcrecomp-0070-timer-a-catchup.patch",
    "dcrecomp-0071-swap-interval-option.patch",
    "dcrecomp-0072-vq-mip-bound.patch",
    "dcrecomp-0073-feg-value-init.patch",
    "dcrecomp-0074-trans-endzone-depth-offset.patch",
    "dcrecomp-0075-stick-deadzone.patch",
    "dcrecomp-0076-sdl-depth24.patch",
    "dcrecomp-0077-quit-and-event-pump.patch",
    "dcrecomp-0078-trans-additive-field.patch",
    "dcrecomp-0079-clock-wrap-and-arm7-debt.patch",
    "dcrecomp-0080-kyonb-release-and-strip-probes.patch",
    "dcrecomp-0081-letterbox-fullscreen.patch",
    "dcrecomp-0082-cmake-glew-fallback.patch",
]

# Applied when the marker is in the tree. Later patches in the set build on
# earlier ones, so a reverse-apply check alone reports a false failure once
# 0005 sits on top of 0004.
PRESENT = {
    "dcrecomp-0001-time-h.patch": ("src/platform/platform_sdl2.c", "<time.h>"),
    "dcrecomp-0004-gdrom-entry-alias.patch": ("src/hal/dc_bios.c", "8C0010F0"),
    "dcrecomp-0005-gdrom-vccd-protocol.patch": ("src/hal/dc_bios.c", ("GDC_ID_SLOTS", "G1_DMA_END")),
    "dcrecomp-0009-gdrom-fad-dma.patch": ("src/hal/dc_bios.c", "G1_DMA_END"),
    "dcrecomp-0010-vtrap.patch": ("src/recompiler/sh4_cpu.c", "DCRECOMP_VTRAP"),
    "dcrecomp-0011-pad-mask.patch": ("src/hal/dc_hardware.c", "DCRECOMP_PAD"),
    "dcrecomp-0018-maple-devinfo.patch": ("src/hal/dc_hardware.c", "funcdef 0x000F06FE"),
    "dcrecomp-0019-pad-seq.patch": ("src/hal/dc_hardware.c", "DCRECOMP_PADSEQ"),
    "dcrecomp-0024-texprobe-dbg.patch": ("src/hal/dc_hardware.c", "DCRECOMP_TEXPROBE"),
    "dcrecomp-0025-watch-all.patch": ("src/recompiler/sh4_cpu.c", "DCRECOMP_WATCHALL"),
    "dcrecomp-0026-ch2-trace.patch": ("src/hal/dc_hardware.c", "DCRECOMP_CH2TRACE"),
    "dcrecomp-0027-ta-async.patch": ("src/hal/dc_hardware.c", "DCRECOMP_TA_ASYNC"),
    "dcrecomp-0028-ta-async-vblank.patch": ("src/hal/dc_hardware.c", "dc_hw_flush_ta_eol_all"),
    "dcrecomp-0030-pvr2-textures.patch": ("include/hal/pvr2.h", "pvr2_ta_get_material"),
    "dcrecomp-0031-pvr2-fog-flip-yuv.patch": ("src/hal/pvr2_render.c", "fog_mode2"),
    "dcrecomp-0032-pvr2-modvols.patch": ("src/hal/pvr2_render.c", "draw_modvols"),
    "dcrecomp-0033-pvr2-background.patch": ("src/hal/pvr2_render.c", "draw_background"),
    "dcrecomp-0034-pvr2-mipmaps.patch": ("src/hal/pvr2_render.c", "GL_LINEAR_MIPMAP_NEAREST"),
    "dcrecomp-0035-pvr2-bgquad-nonfinite.patch": ("src/hal/pvr2_render.c", "filter_finite_tris"),
    "dcrecomp-0036-pvr2-cull-invisible.patch": ("src/hal/pvr2_render.c", "k_cull_poly"),
    "dcrecomp-0037-sq-mmu-prefetch.patch": ("src/recompiler/sh4_cpu.c", "mmu_full_SQ"),
    "dcrecomp-0038-pvr2-list-depth.patch": ("src/hal/pvr2_render.c", "SetGPState"),
    "dcrecomp-0039-aica-pcm.patch": ("src/hal/dc_hardware.c", "aica_mix"),
    "dcrecomp-0040-pvr2-translucent-sort.patch": ("src/hal/pvr2_render.c", "sort_translucent_tris"),
    "dcrecomp-0041-maple-response-header.patch": ("src/hal/dc_hardware.c", "attached-devices"),
    "dcrecomp-0042-rtrap-byte-loads.patch": ("src/recompiler/sh4_cpu.c", "rtrap_check(addr, phys, 0);"),
    "dcrecomp-0043-sb-sbrev.patch": ("src/hal/dc_hardware.c", "SB_SBREV"),
    "dcrecomp-0044-maple-nop-stride.patch": ("src/hal/dc_hardware.c", "maple_op == 0) ? (8 + plen * 4) : 4"),
    "dcrecomp-0045-maple-vmu-slot1.patch": ("src/hal/dc_hardware.c", "slot1_vmu"),
    "dcrecomp-0046-maple-vmu-complete.patch": ("src/hal/dc_hardware.c", "g_vmu_lcd"),
    "dcrecomp-0047-maple-vmu-blockwrite-phases.patch": ("src/hal/dc_hardware.c", "4 phases of 128 B per block"),
    "dcrecomp-0048-loader-stage-bios.patch": ("src/hal/dc_bios.c", "GDC Version 1.10 1999-03-31"),
    "dcrecomp-0049-boundary-delay-slot-args.patch": ("tools/static_recompile.py", "boundary_slot_after"),
    "dcrecomp-0050-gdlog-env.patch": ("src/hal/dc_bios.c", "DCRECOMP_GDLOG"),
    "dcrecomp-0051-ldc-ssr-spc.patch": ("tools/static_recompile.py", "LDC Rm, SSR"),
    "dcrecomp-0052-literal-load-pc.patch": ("tools/static_recompile.py", "pc=0x{pc:08X}"),
    "dcrecomp-0053-padseq-restart.patch": ("src/hal/dc_hardware.c", "dc_hw_padseq_restart"),
    "dcrecomp-0054-vclock.patch": ("src/recompiler/sh4_cpu.c", "sh4_now_ms"),
    "dcrecomp-0055-bsr-boundary-delay-slot.patch": ("tools/static_recompile.py", "bsr (boundary delay slot)"),
    "dcrecomp-0056-boundary-jmp-delay-slot.patch": ("tools/static_recompile.py", "across boundary (jmp)"),
    "dcrecomp-0057-arm7-ldm-pc-bank-switch.patch": ("src/hal/arm7.c", "Switch the register bank along with the CPSR"),
    "dcrecomp-0059-arm7-boot-at-release.patch": ("src/hal/dc_hardware.c", "ARM7 booted its driver"),
    "dcrecomp-0060-boundary-cond-branch-delay-slot.patch": ("tools/static_recompile.py", "0060 boundary conditional branch"),
    "dcrecomp-0061-delay-slot-irq-defer.patch": ("src/recompiler/sh4_cpu.c", "sh4_delay_slot_guard"),
    "dcrecomp-0062-pvr-yuv-converter.patch": ("src/hal/dc_hardware.c", "PVR_YUV_ADDR_REG"),
    "dcrecomp-0063-padseq-frames-rearm.patch": ("src/hal/dc_hardware.c", "_pq_rearm"),
    "dcrecomp-0064-intensity-color-clamp.patch": ("src/hal/pvr2_ta.c", "ta_sat01"),
    "dcrecomp-0065-depth-test-each-frame.patch": ("src/hal/pvr2_render.c", "0065: the framebuffer presenter disables"),
    "dcrecomp-0066-authored-mip-levels.patch": ("src/hal/pvr2_render.c", "0066: authored mip levels"),
    "dcrecomp-0067-tex-sig-length.patch": ("src/hal/pvr2_render.c", "0067: hash exactly the bytes"),
    "dcrecomp-0068-anisotropic-option.patch": ("src/hal/pvr2_render.c", "0068: optional anisotropic filtering"),
    "dcrecomp-0069-perspective-correct-interp.patch": ("src/hal/pvr2_render.c", "0069: perspective-correct interpolation"),
    "dcrecomp-0070-timer-a-catchup.patch": ("src/hal/dc_hardware.c", "g_timer_a_pending"),
    "dcrecomp-0071-swap-interval-option.patch": ("src/platform/platform_sdl2.c", "DCRECOMP_VSYNC"),
    "dcrecomp-0072-vq-mip-bound.patch": ("src/hal/pvr2_render.c", "0072: VQ mip bound"),
    "dcrecomp-0073-feg-value-init.patch": ("src/hal/dc_hardware.c", "0073: the filter envelope starts from FLV0"),
    "dcrecomp-0074-trans-endzone-depth-offset.patch": ("src/hal/pvr2_render.c", "0074 trans depth offset"),
    "dcrecomp-0075-stick-deadzone.patch": ("src/platform/platform_sdl2.c", "DCRECOMP_STICK_DZ"),
    "dcrecomp-0076-sdl-depth24.patch": ("src/platform/platform_sdl2.c", "SDL_GL_DEPTH_SIZE, 24"),
    "dcrecomp-0077-quit-and-event-pump.patch": ("src/platform/platform_sdl2.c", "0077: closing the window has to terminate"),
    "dcrecomp-0078-trans-additive-field.patch": ("src/hal/pvr2_render.c", "0078 additive field pass"),
    "dcrecomp-0079-clock-wrap-and-arm7-debt.patch": ("src/platform/platform_sdl2.c", "P451: (counter * 1000000) overflows"),
    "dcrecomp-0080-kyonb-release-and-strip-probes.patch": ("src/hal/dc_hardware.c", "P453: do not touch the KYONB register bit"),
    "dcrecomp-0081-letterbox-fullscreen.patch": ("src/hal/pvr2_render.c", "0081: g_width/g_height are the Dreamcast's logical screen size"),
    "dcrecomp-0082-cmake-glew-fallback.patch": ("CMakeLists.txt", "Debian/Ubuntu's libglew-dev ships no GLEWConfig.cmake"),
    "dcrecomp-0006-write-trap.patch": ("src/recompiler/sh4_cpu.c", "DCRECOMP_WTRAP"),
    "dcrecomp-0008-irq-keep-regs.patch": ("src/recompiler/sh4_cpu.c", "sh4_irq_keep_registers"),
}

MARKERS = [
    ("src/hal/dc_bios.c", "8C0010F0", "0004 gdrom entry alias"),
    ("src/hal/dc_bios.c", "gdc_dma_transfer", "0005 streaming read path (0009 rewrites it)"),
    ("src/hal/dc_bios.c", "G1_DMA_END", "0009 gdrom FAD + multi-read DMA"),
    ("include/hal/dc_bios.h", "sh4_bios_set_gdrom_track_ctrl", "0009 gdrom track ctrl"),
    ("tools/static_recompile.py", "find_function(cpu->pc)", "0002 dispatch alias fallback"),
    ("tools/static_recompile.py", "L_SLOTEND_", "0005b entry-delay-slot calls"),
    ("tools/static_recompile.py", "LDC.L @Rm+, GBR", "0003 ldc.l/stc.l"),
    ("src/recompiler/sh4_cpu.c", "DCRECOMP_WTRAP", "0006 write trap"),
    ("src/recompiler/sh4_cpu.c", "sh4_irq_keep_registers", "0008 irq keep-registers"),
    ("src/recompiler/sh4_cpu.c", "DCRECOMP_VTRAP", "0010 value trap"),
    ("src/hal/dc_hardware.c", "DCRECOMP_PAD", "0011 pad mask"),
    ("src/hal/dc_hardware.c", "funcdef 0x000F06FE", "0018 maple devinfo"),
    ("src/hal/dc_hardware.c", "DCRECOMP_PADSEQ", "0019 pad sequence"),
    ("src/hal/dc_hardware.c", "dc_hw_padseq_restart", "0053 padseq restart"),
    ("src/recompiler/sh4_cpu.c", "DCRECOMP_VCLOCK", "0054 vclock"),
    ("include/hal/dc_hardware.h", "dc_hw_padseq_restart", "0053 padseq restart decl"),
    ("src/hal/dc_hardware.c", "DCRECOMP_TEXPROBE", "0024 texprobe dbg"),
    ("src/recompiler/sh4_cpu.c", "sh4_debug_pc", "0024 sh4_debug_pc"),
    ("src/recompiler/sh4_cpu.c", "DCRECOMP_WATCHALL", "0025 watch all"),
    ("src/hal/dc_hardware.c", "DCRECOMP_CH2TRACE", "0026 ch2 trace"),
    ("src/hal/dc_hardware.c", "dc_hw_flush_ta_eol", "0027 ta async"),
    ("src/hal/dc_hardware.c", "dc_hw_flush_ta_eol_all", "0028 ta async vblank"),
    ("include/hal/pvr2.h", "pvr2_ta_get_material", "0030 pvr2 textures"),
    ("src/hal/pvr2_render.c", "tex_parse", "0030 pvr2 textures renderer"),
    ("src/hal/pvr2_render.c", "fog_mode2", "0031 pvr2 fog"),
    ("src/hal/pvr2_render.c", "scan && vq", "0031 pvr2 yuv/planar-vq"),
    ("src/platform/platform_sdl2.c", "SDL_CONTROLLERBUTTONDOWN", "0031 sdl controller"),
    ("src/hal/pvr2_render.c", "draw_modvols", "0032 pvr2 modvols"),
    ("src/hal/pvr2_ta.c", "modvol_vert_b", "0032 modvol parse"),
    ("src/platform/platform_sdl2.c", "SDL_GL_STENCIL_SIZE", "0032 sdl stencil"),
    ("src/hal/pvr2_render.c", "draw_background", "0033 pvr2 background polygon"),
    ("src/hal/pvr2_render.c", "GL_LINEAR_MIPMAP_NEAREST", "0034 pvr2 mipmap filter"),
    ("src/hal/pvr2_render.c", "filter_finite_tris", "0035 bg quad + non-finite filter"),
    ("src/hal/pvr2_render.c", "k_cull_poly", "0036 polygon cull + invisible depth-only mesh"),
    ("src/recompiler/sh4_cpu.c", "mmu_full_SQ", "0037 store queue writeback uses the MMU/UTLB"),
    ("src/hal/pvr2_render.c", "SetGPState", "0038 punch-through/translucent depth >=, skip rule removed, modvol VAO/VBO restore"),
    ("src/hal/dc_hardware.c", "aica_pump_audio", "0039 AICA PCM channels + mixer + audio queue"),
    ("src/hal/pvr2_render.c", "sort_translucent_tris", "0040 translucent list per-triangle depth sort"),
    ("src/hal/dc_hardware.c", "attached-devices", "0041 maple response header (send/recipient+attached)"),
    ("src/recompiler/sh4_cpu.c", "rtrap_check(addr, phys, 0);", "0042 RTRAP covers 8/16-bit loads"),
    ("src/hal/dc_hardware.c", "SB_SBREV", "0043 SB_SBREV reports 4 controller ports"),
    ("src/hal/dc_hardware.c", "maple_op == 0) ? (8 + plen * 4) : 4", "0044 maple DMA walks NOP descriptors as 4 bytes"),
    ("src/hal/dc_hardware.c", "slot1_vmu", "0045 VMU in slot 1 (device info, media info, block read/write)"),
    ("src/hal/dc_hardware.c", "g_vmu_lcd", "0046 VMU function dispatch, formatted media info, write-through image"),
    ("src/hal/dc_hardware.c", "4 phases of 128 B per block", "0047 VMU BlockWrite 4x128 B phases"),
    ("src/hal/dc_bios.c", "GDC Version 1.10 1999-03-31", "0048 loader stage: GD GET_VERSION + INTEVT"),
    ("src/recompiler/sh4_cpu.c", "sh4_intevt_value", "0048 INTEVT/INTEVT2 read value"),
    ("tools/static_recompile.py", "LDC.L @Rm+, SPC", "0007 ssr/spc forms"),
    ("tools/static_recompile.py", "MOV.L @Rm+,Rn self-load", "0009 self-load"),
    ("tools/static_recompile.py", "0013 exact pc before reads", "0013 exact pc before reads"),
    ("tools/static_recompile.py", "0013b delay indirect", "0013b delay indirect"),
    ("tools/static_recompile.py", "0014: resume points", "0014 mid-entry resume points"),
    ("tools/static_recompile.py", "0017 fmov read pc", "0017 fmov read pc"),
    ("tools/static_recompile.py", "0015: the delay-slot instruction", "0015 delay-slot mid entries"),
    ("src/recompiler/sh4_cpu.c", "sh4_fadd", "0016 FPU double precision"),
    ("include/recompiler/sh4_cpu.h", "sh4_fadd", "0016 FPU declarations"),
    ("tools/static_recompile.py", "slot_is_target", "0020 branch into delay slot"),
    ("tools/static_recompile.py", "0021 bsr sets PR", "0021 bsr sets PR"),
    ("tools/static_recompile.py", "0022 bank registers", "0022 bank registers"),
    ("tools/static_recompile.py", "0023 no_split", "0023 no_split"),
    ("tools/static_recompile.py", "0029 boundary bra", "0029 boundary bra"),
    ("tools/static_recompile.py", "_collect_boundary_slot_mids", "0049 boundary delay-slot call arguments"),
    ("tools/static_recompile.py", "bsr (boundary delay slot)", "0055 bsr boundary delay-slot call"),
    ("tools/static_recompile.py", "across boundary (jmp)", "0056 jmp across boundary delay slot"),
    ("src/hal/arm7.c", "Switch the register bank along with the CPSR", "0057 ARM7 LDM^ pc bank switch"),
    ("src/hal/dc_hardware.c", "ARM7 booted its driver", "0059 ARM7 boot at release"),
    ("tools/static_recompile.py", "0060 boundary conditional branch", "0060 boundary conditional branch delay slot"),
    ("src/recompiler/sh4_cpu.c", "sh4_delay_slot_guard", "0061 delay-slot irq defer"),
    ("src/hal/dc_hardware.c", "dc_hw_yuv_data", "0062 PVR YUV converter"),
    ("include/hal/dc_hardware.h", "dc_hw_yuv_data", "0062 PVR YUV converter decl"),
    ("src/recompiler/sh4_cpu.c", "SQ burst to the PVR YUV converter", "0062 SQ burst to YUV converter"),
    ("src/hal/pvr2_render.c", "TSP bits 3-5 = U size", "0062 TSP texU/texV fix"),
    ("src/hal/dc_hardware.c", "_pq_rearm", "0063 PADSEQ FRAMES rearm"),
    ("src/hal/pvr2_ta.c", "ta_sat01", "0064 intensity/face colour clamp (Flycast float_to_satu8)"),
    ("src/hal/pvr2_render.c", "0065: the framebuffer presenter disables", "0065 re-enable depth test each frame"),
    ("src/hal/pvr2_render.c", "0066: authored mip levels", "0066 upload authored VRAM mip levels"),
    ("src/hal/pvr2_render.c", "0067: hash exactly the bytes", "0067 texture cache signature length"),
    ("src/hal/pvr2_render.c", "0068: optional anisotropic filtering", "0068 DCRECOMP_ANISO optional AF"),
    ("src/hal/pvr2_render.c", "0069: perspective-correct interpolation", "0069 perspective-correct interpolation"),
    ("src/hal/dc_hardware.c", "g_timer_a_pending", "0070 Timer A overflow catch-up (streamed audio)"),
    ("src/hal/pvr2_render.c", "0072: VQ mip bound", "0072 VQ mip level size bound (black icon quads)"),
    ("src/hal/dc_hardware.c", "0073: the filter envelope starts from FLV0", "0073 FEG value initialised from FLV0 (silent centred streams)"),
    ("src/hal/pvr2_render.c", "0074 trans depth offset", "0074 translucent depth offset scoped to packed-colour endzone quads"),
    ("src/platform/platform_sdl2.c", "0075 stick deadzone", "0075 stick deadzone"),
    ("src/platform/platform_sdl2.c", "SDL_GL_DEPTH_SIZE, 24", "0076 24-bit depth request"),
    ("src/platform/platform_sdl2.c", "0077: closing the window has to terminate", "0077 window close exits the process"),
    ("src/recompiler/sh4_cpu.c", "0077: pump SDL events here too", "0077 SDL event pump from the poll path"),
    ("src/hal/pvr2_render.c", "0078 additive field pass", "0078 skip additive translucent field-tile pass"),
    ("src/platform/platform_sdl2.c", "P451: (counter * 1000000) overflows", "0079 clock wrap split conversion"),
    ("src/hal/dc_hardware.c", "if (dt_us < 0) dt_us = 0;", "0079 arm7 debt clamp"),
    ("src/hal/dc_hardware.c", "P453: do not touch the KYONB register bit", "0080 KYONB kept on release (Family 2 freeze fix)"),
    ("src/hal/pvr2_render.c", "0081: g_width/g_height are the Dreamcast's logical screen size", "0081 letterboxed 4:3 scaling"),
    ("src/platform/platform_sdl2.c", "0081: F11 toggles borderless fullscreen", "0081 F11 fullscreen toggle"),
    ("CMakeLists.txt", "Debian/Ubuntu's libglew-dev ships no GLEWConfig.cmake", "0082 GLEW OpenGL detection fallback"),
]


def sh(cmd, cwd=None):
    r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def apply_plain(name):
    p = os.path.join(PATCH, name)
    if not os.path.exists(p):
        print("  missing: %s" % name)
        return
    rel, needle = PRESENT.get(name, (None, None))
    if rel:
        fp = os.path.join(DC, rel)
        needles = needle if isinstance(needle, tuple) else (needle,)
        if os.path.exists(fp):
            txt = open(fp, errors="replace").read()
            if any(n in txt for n in needles):
                print("  already applied: %s" % name)
                return True
    rc, out = sh("git apply '%s'" % p, cwd=DC)
    if rc == 0:
        print("  applied: %s" % name)
        return True
    print("  FAILED: %s\n%s" % (name, out.strip()))
    return False


def main():
    print("dcrecomp runtime patches")
    retry = []
    for n in PLAIN:
        if not apply_plain(n) and n not in ("dcrecomp-0010-vtrap.patch",):
            retry.append(n)

    print("generator patches (0002/0003/0005b)")
    rc, out = sh("%s '%s'" % (sys.executable,
                              os.path.join(PROJ, "tools/apply_dcrecomp_patches.py")))
    for line in out.strip().splitlines():
        if line and not line.startswith("wrote"):
            print("  " + line)

    print("FPU double-precision + resume-entry patches (0014/0015/0016)")
    rc, out = sh("%s '%s'" % (sys.executable,
                              os.path.join(PROJ, "tools/apply_fpu_double_patch.py")))
    for line in out.strip().splitlines():
        if line and not line.startswith("wrote"):
            print("  " + line)

    print("value trap patch (0010, applies after FPU helpers)")
    apply_plain("dcrecomp-0010-vtrap.patch")

    print("generator patches (0020 branch-into-delay-slot, 0021 bsr sets PR)")
    for tool in ("tools/apply_branch_slot_patch.py", "tools/apply_bsr_pr_patch.py",
                 "tools/apply_bank_reg_patch.py", "tools/apply_no_split_patch.py",
                 "tools/apply_boundary_bra_patch.py"):
        rc, out = sh("%s '%s'" % (sys.executable, os.path.join(PROJ, tool)))
        print("  " + (out.strip().replace("\n", "\n  ") or "(no output)"))

    if retry:
        # Patches to tools/static_recompile.py that sit on context the generator
        # patches above add: retry them once the generator is in its final shape.
        print("retrying generator-dependent patches")
        for n in retry:
            apply_plain(n)

    print("verifying markers")
    bad = 0
    for rel, needle, label in MARKERS:
        path = os.path.join(DC, rel)
        ok = os.path.exists(path) and needle in open(path, errors="replace").read()
        print("  %s %s" % ("ok   " if ok else "MISS ", label))
        bad += 0 if ok else 1
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
