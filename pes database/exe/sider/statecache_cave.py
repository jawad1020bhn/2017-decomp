#!/usr/bin/env python3
"""Assemble & verify the zero-visual-loss D3D9 SetSamplerState deduplication caves for StateCache.lua v2."""

import struct

CACHE_PS = 0x0298C040     # 56 B (14 x 4 B), 64-B aligned, single cache line inside .text RW- zero stub (0% SMC stalls; NoReplayLogo ends @ 0x0298c014, MLSimToDate starts @ 0x0298c0e0)
DEDUP_CAVE = 0x045EA44A   # 42 B inside 60 B pure-0xcc gap (.trace RWX, v4 & v5, 0 refs, 0 overlaps)
INVAL_CAVE = 0x0387CC8F   # 48 B inside 56 B pure-0xcc gap (.trace RWX, v4 & v5, 0 refs, 0 overlaps)

SAMPLER_ENTRY_HOOK = 0x0419A59D  # 55 89 e5 53 8b 5d 0c (7 B) -> ret 0x0419a5a4
FLUSH_CALL_HOOK = 0x04197163     # e8 d9 ea ff ff (5 B) -> call 0x04195c41
FLUSH_TARGET = 0x04195C41
CASE28_HOOK = 0x04196B0A         # 8b 8a 14 01 00 00 (6 B) -> ret 0x04196b10

CACHE_SLOTS = 14
CACHE_BYTES = CACHE_SLOTS * 4
DEDUP_CAVE_MAX = 60
INVAL_CAVE_MAX = 56


def jmp_rel32(src, dst):
    return b"\xe9" + struct.pack("<i", dst - (src + 5))


def call_rel32(src, dst):
    return b"\xe8" + struct.pack("<i", dst - (src + 5))


def build_dedup_cave(cache_va=CACHE_PS, cave_va=DEDUP_CAVE, hook_va=SAMPLER_ENTRY_HOOK):
    """Skip redundant 13x IDirect3DDevice9::SetSamplerState calls when desc_ptr matches cache[stage]."""
    b = bytearray()
    b += b"\x8b\x44\x24\x08"                              # mov  eax, [esp + 0x08]  (stage)
    b += b"\x83\xf8" + bytes([CACHE_SLOTS])               # cmp  eax, 14
    j_apply = len(b)
    b += b"\x73\x00"                                      # jae  .apply
    b += b"\x8b\x4c\x24\x0c"                              # mov  ecx, [esp + 0x0c]  (desc_ptr)
    b += b"\x39\x0c\x85" + struct.pack("<I", cache_va)    # cmp  [cache_va + eax*4], ecx
    j_skip = len(b)
    b += b"\x74\x00"                                      # je   .skip
    b += b"\x89\x0c\x85" + struct.pack("<I", cache_va)    # mov  [cache_va + eax*4], ecx
    apply = len(b)
    b += b"\x55\x89\xe5\x53\x8b\x5d\x0c"                  # push ebp; mov ebp,esp; push ebx; mov ebx,[ebp+0x0c]
    b += jmp_rel32(cave_va + len(b), hook_va + 7)
    skip = len(b)
    b += b"\xc3"                                          # ret

    b[j_apply + 1] = apply - (j_apply + 2)
    b[j_skip + 1] = skip - (j_skip + 2)
    assert len(b) <= DEDUP_CAVE_MAX, f"DEDUP_CAVE overflow: {len(b)} > {DEDUP_CAVE_MAX}"
    return bytes(b)


def build_inval_cave(cache_va=CACHE_PS, cave_va=INVAL_CAVE, flush_va=FLUSH_TARGET, case28_va=CASE28_HOOK):
    """Two invalidation entries:
      Entry A (offset 0, from 0x04197163 call): zero all 14 cache slots, tail-jmp to fcn_04195c41.
      Entry B (returned offset, from 0x04196b0a jmp): zero cache[eax] if eax < 14, resume case 0x28.
    """
    b = bytearray()
    # Entry A: flush reset
    b += b"\x50\x51\x57"                            # push eax; push ecx; push edi
    b += b"\xfc"                                    # cld
    b += b"\x31\xc0"                                # xor  eax, eax
    b += b"\x6a" + bytes([CACHE_SLOTS]) + b"\x59"   # push 14; pop ecx
    b += b"\xbf" + struct.pack("<I", cache_va)      # mov  edi, cache_va
    b += b"\xf3\xab"                                # rep  stosd
    b += b"\x5f\x59\x58"                            # pop  edi; pop ecx; pop eax
    b += jmp_rel32(cave_va + len(b), flush_va)

    # Entry B: case 0x28 direct single SetSamplerState (eax = stage, ecx = dead, edx = *edi)
    entry_b_off = len(b)
    b += b"\x83\xf8" + bytes([CACHE_SLOTS])               # cmp  eax, 14
    j_done = len(b)
    b += b"\x73\x00"                                      # jae  .done
    b += b"\x83\x24\x85" + struct.pack("<I", cache_va) + b"\x00"  # and dword [cache_va + eax*4], 0
    done = len(b)
    b += b"\x8b\x8a\x14\x01\x00\x00"                      # mov  ecx, [edx + 0x114]
    b += jmp_rel32(cave_va + len(b), case28_va + 6)

    b[j_done + 1] = done - (j_done + 2)
    assert len(b) <= INVAL_CAVE_MAX, f"INVAL_CAVE overflow: {len(b)} > {INVAL_CAVE_MAX}"
    return bytes(b), entry_b_off


if __name__ == "__main__":
    from capstone import Cs, CS_ARCH_X86, CS_MODE_32

    md = Cs(CS_ARCH_X86, CS_MODE_32)
    dedup = build_dedup_cave()
    inval, entry_b = build_inval_cave()
    dh = (jmp_rel32(SAMPLER_ENTRY_HOOK, DEDUP_CAVE) + b"\x90\x90").hex(" ")
    print(f"=== DEDUP @{DEDUP_CAVE:#010x} ({len(dedup)} B / {DEDUP_CAVE_MAX} B)  hook @{SAMPLER_ENTRY_HOOK:#010x}: {dh} ===")
    for ins in md.disasm(dedup, DEDUP_CAVE):
        print(f"  {ins.address:#010x}  {ins.bytes.hex():20s} {ins.mnemonic:6s} {ins.op_str}")
    print(f"=== INVAL @{INVAL_CAVE:#010x} ({len(inval)} B / {INVAL_CAVE_MAX} B, EntryB=+{entry_b} @{INVAL_CAVE+entry_b:#010x}) ===")
    for ins in md.disasm(inval[:entry_b], INVAL_CAVE):
        print(f"  [A] {ins.address:#010x}  {ins.bytes.hex():20s} {ins.mnemonic:6s} {ins.op_str}")
    for ins in md.disasm(inval[entry_b:], INVAL_CAVE + entry_b):
        print(f"  [B] {ins.address:#010x}  {ins.bytes.hex():20s} {ins.mnemonic:6s} {ins.op_str}")
