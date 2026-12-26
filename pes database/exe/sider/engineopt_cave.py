#!/usr/bin/env python3
"""Assemble & verify the D3D9 SetSamplerState caves for EngineOpt.lua v1."""

import struct

MIPBIAS_CAVE = 0x03EEAFD0   # 33 B inside 46 B pure-0x00 gap (v4 & v5, 0 refs, 0 overlaps)
MAXMIP_CAVE = 0x0419E676    # 23 B inside 28 B pure-0xcc gap (v4 & v5, 0 refs, 0 overlaps)
MAXANISO_CAVE = 0x0419D53E  # 17 B inside 25 B pure-0xcc gap (v4 & v5, 0 refs, 0 overlaps)

MIPBIAS_HOOK = 0x0419A653   # 8b 4f 1c 8b 06 -> ret 0x0419a658
MAXMIP_HOOK = 0x0419A665    # 8b 4f 20 8b 06 -> ret 0x0419a66a
MAXANISO_HOOK = 0x0419A677  # 8b 4f 24 8b 06 -> ret 0x0419a67c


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


if __name__ == "__main__":
    from capstone import Cs, CS_ARCH_X86, CS_MODE_32

    md = Cs(CS_ARCH_X86, CS_MODE_32)
    for name, addr, code, hook in [
        ("MIPBIAS", MIPBIAS_CAVE, build_mipbias_cave(), MIPBIAS_HOOK),
        ("MAXMIP", MAXMIP_CAVE, build_maxmip_cave(), MAXMIP_HOOK),
        ("MAXANISO", MAXANISO_CAVE, build_maxaniso_cave(), MAXANISO_HOOK),
    ]:
        print(f"=== {name} @{addr:#010x} ({len(code)} B)  hook @{hook:#010x}: {jmp_rel32(hook, addr).hex(' ')} ===")
        for ins in md.disasm(code, addr):
            print(f"  {ins.address:#010x}  {ins.bytes.hex():16s} {ins.mnemonic:6s} {ins.op_str}")
