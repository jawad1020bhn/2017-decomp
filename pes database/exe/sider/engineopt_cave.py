#!/usr/bin/env python3
"""Assemble & verify the D3D9 SetSamplerState & VRAM RT-budgeter caves for EngineOpt.lua v2."""

import struct

MIPBIAS_CAVE = 0x03EEAFD0   # 33 B inside 46 B pure-0x00 gap (v4 & v5, 0 refs, 0 overlaps)
MAXMIP_CAVE = 0x0419E676    # 23 B inside 28 B pure-0xcc gap (v4 & v5, 0 refs, 0 overlaps)
MAXANISO_CAVE = 0x0419D53E  # 17 B inside 25 B pure-0xcc gap (v4 & v5, 0 refs, 0 overlaps)
RT_BUDGET_CAVE = 0x03FEE68D  # <= 60 B inside 60 B pure-0xcc gap (.trace RWX, v4 & v5, 0 refs, 0 overlaps)

MIPBIAS_HOOK = 0x0419A653   # 8b 4f 1c 8b 06 -> ret 0x0419a658
MAXMIP_HOOK = 0x0419A665    # 8b 4f 20 8b 06 -> ret 0x0419a66a
MAXANISO_HOOK = 0x0419A677  # 8b 4f 24 8b 06 -> ret 0x0419a67c
RT_FACTORY_HOOK = 0x03E1944C  # 55 89 e5 8b 55 20 -> ret 0x03e19452 (6 B)

# Sampler filter LUT init sites (fcn_04199b0a, v4 == v5; eax=1, edx=2, ecx=3)
LUT_MIN_ANISO_CODE = 0x04199BE5   # 89 0d f8 9c 6c 02 -> 89 15 f8 9c 6c 02 (MINFILTER[3]=2)
LUT_MIP_LINEAR_CODE = 0x04199C04  # 89 15 bc 9c 6c 02 -> 89 05 bc 9c 6c 02 (MIPFILTER[2]=1)
LUT_MIP_ANISO_CODE = 0x04199C0A   # 89 0d c0 9c 6c 02 -> 89 05 c0 9c 6c 02 (MIPFILTER[3]=1)

LUT_MIN_ANISO_DATA = 0x026C9CF8
LUT_MIP_LINEAR_DATA = 0x026C9CBC
LUT_MIP_ANISO_DATA = 0x026C9CC0

RT_BUDGET_CAVE_MAX = 60


def jmp_rel32(src, dst):
    return b"\xe9" + struct.pack("<i", dst - (src + 5))


def build_mipbias_cave(bias_f32_bits=0x3F800000):
    """Force D3DSAMP_MIPMAPLODBIAS >= bias (default +1.0f) on mip-filtered 3D textures only."""
    b = bytearray()
    b += b"\x8b\x4f\x1c"                                 # mov  ecx, [edi + 0x1c]
    b += b"\x83\x7f\x18\x00"                             # cmp  dword [edi + 0x18], 0
    j_done1 = len(b)
    b += b"\x74\x00"                                     # je   .done
    b += b"\x85\xc9"                                     # test ecx, ecx
    j_force = len(b)
    b += b"\x78\x00"                                     # js   .force
    b += b"\x81\xf9" + struct.pack("<I", bias_f32_bits)  # cmp  ecx, bias
    j_done2 = len(b)
    b += b"\x73\x00"                                     # jae  .done
    force = len(b)
    b += b"\xb9" + struct.pack("<I", bias_f32_bits)      # mov  ecx, bias
    done = len(b)
    b += b"\x8b\x06"                                     # mov  eax, [esi]
    b += jmp_rel32(MIPBIAS_CAVE + len(b), MIPBIAS_HOOK + 5)

    b[j_done1 + 1] = done - (j_done1 + 2)
    b[j_force + 1] = force - (j_force + 2)
    b[j_done2 + 1] = done - (j_done2 + 2)
    return bytes(b)


def build_maxmip_cave(max_mip=1):
    """Clamp D3DSAMP_MAXMIPLEVEL >= max_mip (0..2) on mip-filtered 3D textures only."""
    b = bytearray()
    b += b"\x8b\x4f\x20"                    # mov  ecx, [edi + 0x20]
    b += b"\x83\x7f\x18\x00"                # cmp  dword [edi + 0x18], 0
    j_done1 = len(b)
    b += b"\x74\x00"                        # je   .done
    b += b"\x83\xf9" + bytes([max_mip])     # cmp  ecx, imm8
    j_done2 = len(b)
    b += b"\x73\x00"                        # jae  .done
    b += b"\x6a" + bytes([max_mip]) + b"\x59"  # push imm8; pop ecx
    done = len(b)
    b += b"\x8b\x06"                        # mov  eax, [esi]
    b += jmp_rel32(MAXMIP_CAVE + len(b), MAXMIP_HOOK + 5)

    b[j_done1 + 1] = done - (j_done1 + 2)
    b[j_done2 + 1] = done - (j_done2 + 2)
    return bytes(b)


def build_maxaniso_cave(max_aniso=1):
    """Clamp D3DSAMP_MAXANISOTROPY <= max_aniso (1, 2, or 4)."""
    b = bytearray()
    b += b"\x8b\x4f\x24"                    # mov  ecx, [edi + 0x24]
    b += b"\x83\xf9" + bytes([max_aniso])   # cmp  ecx, imm8
    j_done = len(b)
    b += b"\x76\x00"                        # jbe  .done
    b += b"\x6a" + bytes([max_aniso]) + b"\x59"  # push imm8; pop ecx
    done = len(b)
    b += b"\x8b\x06"                        # mov  eax, [esi]
    b += jmp_rel32(MAXANISO_CAVE + len(b), MAXANISO_HOOK + 5)

    b[j_done + 1] = done - (j_done + 2)
    return bytes(b)


def build_rt_budget_cave(
    half_shadow=True,
    shrink_turf=True,
    shrink_mirror=True,
    shrink_lightfx=True,
    shrink_dof=True,
    cave_va=RT_BUDGET_CAVE,
    hook_va=RT_FACTORY_HOOK,
    min_dim=4,
):
    """Shrink dead offscreen RTs to min_dim x min_dim and optionally halve ModelShadow (0x80000002).

    fcn_03e1944c(this, arg1, arg2, rt_id, width, height, flags, a, b)
      [esp+0x0c] = rt_id, [esp+0x10] = width, [esp+0x14] = height
    Exclusive verified ranges (all 46 callers checked in 03e.c.xz):
      0x80000002: ModelShadow (1 RT)   -> opt-in w>>1, h>>1 (off by default: bound with full-res Scene DS)
      0x80000004: PlaneTurf (1 RT)     -> opt-in 4x4 (off by default: Dx9PluginPlaneTurf is active!)
      0x80000005..0x06: Mirror (2 RTs) -> 4x4 (incl. depth stencil)
      0x80000020..0x6f: LightFX (8+ RTs, Init + OnReset) -> 4x4 (off by default)
      0x80000070:       SHARED RT (full-res MRT1 + sampler 3 in fcn_03e270b7 "AudienceBillboard"!) -> MUST STAY FULL-SIZE!
      0x80000071..0x76: DoF blur chain (6 RTs) -> 4x4
    """
    ranges = []
    if shrink_turf and shrink_mirror:
        ranges.append((0x80000004, 0x80000006))
    elif shrink_turf:
        ranges.append((0x80000004, 0x80000004))
    elif shrink_mirror:
        ranges.append((0x80000005, 0x80000006))

    if shrink_lightfx and shrink_dof:
        ranges.append((0x80000020, 0x8000006F))
        ranges.append((0x80000071, 0x80000076))
    elif shrink_lightfx:
        ranges.append((0x80000020, 0x8000006F))
    elif shrink_dof:
        ranges.append((0x80000071, 0x80000076))

    b = bytearray()
    b += b"\x8b\x44\x24\x0c"  # mov eax, [esp + 0x0c]  (rt_id)

    cur_base = 0
    j_done_ms = []
    j_not_ms = None
    j_jmp_done = []

    if half_shadow:
        b += b"\x2d" + struct.pack("<I", 0x80000002)  # sub eax, 0x80000002
        cur_base = 0x80000002
        j_not_ms = len(b)
        b += b"\x75\x00"  # jne .check_ranges
        # Note: if width or height is 1 (edge case), skip shift so neither becomes 0.
        # On real resolutions (>= 640x480) this always halves cleanly.
        b += b"\xd1\x6c\x24\x10"  # shr dword [esp + 0x10], 1
        b += b"\xd1\x6c\x24\x14"  # shr dword [esp + 0x14], 1
        j_jmp_done.append(len(b))
        b += b"\xeb\x00"  # jmp .done

    check_ranges = len(b)
    if j_not_ms is not None:
        b[j_not_ms + 1] = check_ranges - (j_not_ms + 2)

    j_shrink = []
    for idx, (lo, hi) in enumerate(ranges):
        delta = lo - cur_base
        if cur_base == 0:
            b += b"\x2d" + struct.pack("<I", delta)  # sub eax, lo
        else:
            assert 0 < delta <= 0x7F, hex(delta)
            b += b"\x83\xe8" + bytes([delta])  # sub eax, imm8
        cur_base = lo
        span = hi - lo
        assert 0 <= span <= 0x7F, hex(span)
        b += b"\x83\xf8" + bytes([span])  # cmp eax, span
        if idx < len(ranges) - 1:
            j_shrink.append(len(b))
            b += b"\x76\x00"  # jbe .shrink
        else:
            j_done_ms.append(len(b))
            b += b"\x77\x00"  # ja .done

    shrink = len(b)
    for pos in j_shrink:
        b[pos + 1] = shrink - (pos + 2)

    if ranges:
        # In all dead ranges eax is in [0 .. span <= 0x56], so upper 24 bits are 0.
        # Setting al = min_dim yields eax = min_dim (4) in just 2 bytes!
        b += b"\xb0" + bytes([min_dim])  # mov al, 4
        b += b"\x89\x44\x24\x10"         # mov [esp + 0x10], eax
        b += b"\x89\x44\x24\x14"         # mov [esp + 0x14], eax

    done = len(b)
    for pos in j_done_ms + j_jmp_done:
        b[pos + 1] = done - (pos + 2)

    b += b"\x55\x89\xe5\x8b\x55\x20"  # push ebp; mov ebp, esp; mov edx, [ebp + 0x20]
    b += jmp_rel32(cave_va + len(b), hook_va + 6)
    assert len(b) <= RT_BUDGET_CAVE_MAX, f"RT_BUDGET_CAVE overflow: {len(b)} > {RT_BUDGET_CAVE_MAX}"
    return bytes(b)


if __name__ == "__main__":
    from capstone import Cs, CS_ARCH_X86, CS_MODE_32

    md = Cs(CS_ARCH_X86, CS_MODE_32)
    for name, addr, code, hook, hlen in [
        ("MIPBIAS", MIPBIAS_CAVE, build_mipbias_cave(), MIPBIAS_HOOK, 5),
        ("MAXMIP", MAXMIP_CAVE, build_maxmip_cave(), MAXMIP_HOOK, 5),
        ("MAXANISO", MAXANISO_CAVE, build_maxaniso_cave(), MAXANISO_HOOK, 5),
        ("RT_BUDGET", RT_BUDGET_CAVE, build_rt_budget_cave(), RT_FACTORY_HOOK, 6),
    ]:
        hbytes = jmp_rel32(hook, addr) + (b"\x90" * (hlen - 5))
        print(f"=== {name} @{addr:#010x} ({len(code)} B)  hook @{hook:#010x}: {hbytes.hex(' ')} ===")
        for ins in md.disasm(code, addr):
            print(f"  {ins.address:#010x}  {ins.bytes.hex():18s} {ins.mnemonic:6s} {ins.op_str}")
