#!/usr/bin/env python3
"""Split RW/RWX cave assembler for NoReplayLogo.lua v2 (PES 2017 1.04 & 1.05).

Memory layout (verified pure zeros on v4 & v5, zero overlap with all 18 other modules):
  DATA     = 0x0298c000 (20 B RW in .text padding 0x0298c000..0x0298c0e0)
    +0x00 u32 count        wipes shown in the current match
    +0x04 u32 active       1 if the active wipe runs vanilla, 0 if skipped
    +0x08 u32 max_count    maximum wipes per match (default 2; 0 = disable all)
    +0x0c u32 smart_split  1 = save 2nd+ wipe for 2H/ET or goal/penalty, 0 = first N
    +0x10 u32 last_period  match period (status+0x1168) of the last shown wipe
  CODE_IN  = 0x02e8b6c8 (<= 168 B RWX in .trace hole 0x02e8b6c6..0x02e8b770;
                         between MLGrowth's CAVE_WALK and CAVE_CFG)
  CODE_OUT = 0x03eeb050 (<= 128 B RWX in .trace zero padding 0x03eeb050..0x03eeb0d0;
                         right before fcn_03eeb0d0)

Entry hooks:
  START_IN  0x0410617e (7B overwritten -> jmp cave_start_in  + 2 NOPs, resumes 0x04106185)
  START_OUT 0x041061de (7B overwritten -> jmp cave_start_out + 2 NOPs, resumes 0x041061e5)
  UPDATE    0x04106a16 (6B overwritten -> jmp cave_update    + 1 NOP,  resumes 0x04106a1c)
"""

import struct

DATA = 0x0298C000
DATA_SIZE = 0x14  # 20 B

CODE_IN = 0x02E8B6C8
CODE_IN_MAX = 0x02E8B770 - CODE_IN  # 168 B

CODE_OUT = 0x03EEB050
CODE_OUT_MAX = 0x03EEB0D0 - CODE_OUT  # 128 B

MATCH_PTR = 0x025A9E68
OFF_STATUS = 0x124
OFF_PERIOD = 0x1168
OFF_RESTART = 0x150C
OFF_PEN_FLAG1 = 0x1520
OFF_PEN_FLAG2 = 0x153D

SITE_IN = 0x0410617E
SITE_IN_RESUME = 0x04106185
SITE_IN_ORIG = bytes.fromhex("5589e5d9450856")  # 7 B

SITE_OUT = 0x041061DE
SITE_OUT_RESUME = 0x041061E5
SITE_OUT_ORIG = bytes.fromhex("5589e5d9450856")  # 7 B

SITE_UPD = 0x04106A16
SITE_UPD_RESUME = 0x04106A1C
SITE_UPD_ORIG = bytes.fromhex("5589e583ec68")  # 6 B

D_COUNT = DATA + 0x00
D_ACTIVE = DATA + 0x04
D_MAX = DATA + 0x08
D_SMART = DATA + 0x0C
D_LASTP = DATA + 0x10


class Asm:
    def __init__(self, base):
        self.base = base
        self.buf = bytearray()
        self.labels = {}
        self.fixups = []

    @property
    def pc(self):
        return self.base + len(self.buf)

    def label(self, name):
        self.labels[name] = self.pc

    def emit(self, b):
        self.buf.extend(b)

    def u32(self, v):
        self.buf.extend(struct.pack("<I", v & 0xFFFFFFFF))

    def rel8(self, opcode, lbl):
        self.emit(bytes([opcode]))
        self.fixups.append((len(self.buf), 1, lbl))
        self.emit(b"\x00")

    def rel32(self, opcode_bytes, target):
        self.emit(opcode_bytes)
        self.fixups.append((len(self.buf), 4, target))
        self.emit(b"\x00\x00\x00\x00")

    def finish(self, ext_labels=None):
        labels = dict(ext_labels or {})
        labels.update(self.labels)
        for pos, sz, target in self.fixups:
            t = labels[target] if isinstance(target, str) else target
            delta = t - (self.base + pos + sz)
            if sz == 1:
                assert -128 <= delta <= 127, f"rel8 out of range for {target}: {delta}"
                struct.pack_into("<b", self.buf, pos, delta)
            else:
                struct.pack_into("<i", self.buf, pos, delta)
        return bytes(self.buf)


def assemble():
    # Build CODE_IN first with placeholder rel32 for chk_pen; resolve once CODE_OUT labels exist.
    a_in = Asm(CODE_IN)

    a_in.label("start_in")
    a_in.emit(b"\x53\xbb")                  # push ebx; mov ebx, DATA
    a_in.u32(DATA)

    a_in.emit(b"\x83\x79\x04\x00")          # cmp dword ptr [ecx+4], 0
    a_in.rel8(0x74, "is_idle")
    a_in.emit(b"\x83\x7b\x04\x00")          # cmp dword ptr [ebx+4], 0
    a_in.rel8(0x74, "skip")
    a_in.rel32(b"\xe9", "vanilla_in")

    a_in.label("is_idle")
    a_in.emit(b"\x31\xd2")                  # xor edx, edx (period)
    a_in.emit(b"\xa1")                      # mov eax, [MATCH_PTR]
    a_in.u32(MATCH_PTR)
    a_in.emit(b"\x85\xc0")                  # test eax, eax
    a_in.rel8(0x74, "check_cap")
    a_in.emit(b"\x8b\x80")                  # mov eax, [eax+OFF_STATUS]
    a_in.u32(OFF_STATUS)
    a_in.emit(b"\x85\xc0")                  # test eax, eax
    a_in.rel8(0x74, "check_cap")
    a_in.emit(b"\x8b\x90")                  # mov edx, [eax+OFF_PERIOD]
    a_in.u32(OFF_PERIOD)

    # Auto-reset on rematch: if edx == 1 && last_period >= 3 -> count=0, last_period=0
    a_in.emit(b"\x83\xfa\x01")              # cmp edx, 1
    a_in.rel8(0x75, "check_cap")
    a_in.emit(b"\x83\x7b\x10\x03")          # cmp dword ptr [ebx+0x10], 3
    a_in.rel8(0x72, "check_cap")
    a_in.emit(b"\x83\x23\x00")              # and dword ptr [ebx], 0
    a_in.emit(b"\x83\x63\x10\x00")          # and dword ptr [ebx+0x10], 0

    a_in.label("check_cap")
    a_in.emit(b"\x50")                      # push eax (status or 0)
    a_in.emit(b"\x8b\x03")                  # mov eax, [ebx] (count)
    a_in.emit(b"\x3b\x43\x08")              # cmp eax, [ebx+8] (max_count)
    a_in.rel8(0x73, "skip_pop")             # jae skip_pop
    a_in.emit(b"\x85\xc0")                  # test eax, eax
    a_in.rel8(0x74, "allow_pop")            # je allow_pop
    a_in.emit(b"\x83\x7b\x0c\x00")          # cmp dword ptr [ebx+0xc], 0 (smart_split)
    a_in.rel8(0x74, "allow_pop")            # je allow_pop

    # Smart gate: count >= 1 && count < max_count && smart_split != 0
    a_in.emit(b"\x58")                      # pop eax (status or 0)
    a_in.emit(b"\x85\xc0")                  # test eax, eax
    a_in.rel8(0x74, "allow")                # jz allow (no status)
    a_in.emit(b"\x83\xfa\x03")              # cmp edx, 3 (2H / ET)
    a_in.rel8(0x72, "chk_rst")
    a_in.emit(b"\x83\x7b\x10\x03")          # cmp dword ptr [ebx+0x10], 3
    a_in.rel8(0x72, "allow")                # crossed into 2H / ET -> allow!

    a_in.label("chk_rst")
    # Jump to CODE_OUT's chk_pen helper (checks KICK_OFF=1, PENALTY=6, flagged FREE_KICK=5)
    a_in.rel32(b"\xe9", "chk_pen")

    a_in.label("skip_pop")
    a_in.emit(b"\x58")                      # pop eax
    a_in.label("skip")
    a_in.emit(b"\x83\x63\x04\x00")          # and dword ptr [ebx+4], 0 (active = 0)
    a_in.emit(b"\x5b")                      # pop ebx
    a_in.emit(b"\xc7\x41\x04\x02\x00\x00\x00")  # mov dword ptr [ecx+4], 2
    a_in.emit(b"\xb0\x01\xc2\x08\x00")      # mov al, 1; ret 8

    a_in.label("allow_pop")
    a_in.emit(b"\x58")                      # pop eax
    a_in.label("allow")
    a_in.emit(b"\xff\x03")                  # inc dword ptr [ebx] (count++)
    a_in.emit(b"\xc7\x43\x04\x01\x00\x00\x00")  # mov dword ptr [ebx+4], 1 (active = 1)
    a_in.emit(b"\x89\x53\x10")              # mov dword ptr [ebx+0x10], edx (last_period)
    a_in.label("vanilla_in")
    a_in.emit(b"\x5b")                      # pop ebx
    a_in.emit(SITE_IN_ORIG)
    a_in.rel32(b"\xe9", SITE_IN_RESUME)

    # ---- CODE_OUT: start_out + update + chk_pen helper ----
    a_out = Asm(CODE_OUT)

    a_out.label("start_out")
    a_out.emit(b"\x83\x3d")                 # cmp dword ptr [D_ACTIVE], 0
    a_out.u32(D_ACTIVE)
    a_out.emit(b"\x00")
    a_out.rel8(0x74, "skip_out")
    a_out.emit(SITE_OUT_ORIG)
    a_out.rel32(b"\xe9", SITE_OUT_RESUME)
    a_out.label("skip_out")
    a_out.emit(b"\xc7\x41\x04\x00\x00\x00\x00")  # mov dword ptr [ecx+4], 0
    a_out.emit(b"\xb0\x01\xc2\x04\x00")          # mov al, 1; ret 4

    a_out.label("update")
    a_out.emit(b"\x83\x3d")                 # cmp dword ptr [D_ACTIVE], 0
    a_out.u32(D_ACTIVE)
    a_out.emit(b"\x00")
    a_out.rel8(0x74, "skip_upd")
    a_out.emit(SITE_UPD_ORIG)
    a_out.rel32(b"\xe9", SITE_UPD_RESUME)
    a_out.label("skip_upd")
    a_out.emit(b"\xc2\x04\x00")             # ret 4

    a_out.label("chk_pen")
    # Input: eax = status ptr (non-null), edx = period, ebx = DATA
    a_out.emit(b"\x52")                     # push edx (save period)
    a_out.emit(b"\x8b\x90")                 # mov edx, [eax+OFF_RESTART]
    a_out.u32(OFF_RESTART)
    a_out.emit(b"\x83\xfa\x01")             # cmp edx, 1 (KICK_OFF / post-goal)
    a_out.rel8(0x74, "pen_allow")
    a_out.emit(b"\x83\xfa\x06")             # cmp edx, 6 (PENALTY)
    a_out.rel8(0x74, "pen_allow")
    a_out.emit(b"\x83\xfa\x05")             # cmp edx, 5 (FREE_KICK)
    a_out.rel8(0x75, "pen_skip")
    a_out.emit(b"\x83\xb8")                 # cmp dword ptr [eax+OFF_PEN_FLAG1], 1
    a_out.u32(OFF_PEN_FLAG1)
    a_out.emit(b"\x01")
    a_out.rel8(0x75, "pen_skip")
    a_out.emit(b"\x80\xb8")                 # cmp byte ptr [eax+OFF_PEN_FLAG2], 0
    a_out.u32(OFF_PEN_FLAG2)
    a_out.emit(b"\x00")
    a_out.rel8(0x75, "pen_allow")
    a_out.label("pen_skip")
    a_out.emit(b"\x5a")                     # pop edx
    a_out.rel32(b"\xe9", "skip")
    a_out.label("pen_allow")
    a_out.emit(b"\x5a")                     # pop edx
    a_out.rel32(b"\xe9", "allow")

    code_in = a_in.finish(ext_labels=a_out.labels)
    code_out = a_out.finish(ext_labels=a_in.labels)

    assert len(code_in) <= CODE_IN_MAX, f"CODE_IN overflow: {len(code_in)} > {CODE_IN_MAX}"
    assert len(code_out) <= CODE_OUT_MAX, f"CODE_OUT overflow: {len(code_out)} > {CODE_OUT_MAX}"

    labels = {}
    labels.update(a_in.labels)
    labels.update(a_out.labels)

    def jmp_patch(site, target, total_len):
        rel = target - (site + 5)
        return b"\xe9" + struct.pack("<i", rel) + b"\x90" * (total_len - 5)

    patches = {
        "in": jmp_patch(SITE_IN, labels["start_in"], len(SITE_IN_ORIG)),
        "out": jmp_patch(SITE_OUT, labels["start_out"], len(SITE_OUT_ORIG)),
        "upd": jmp_patch(SITE_UPD, labels["update"], len(SITE_UPD_ORIG)),
    }
    return code_in, code_out, labels, patches


def main():
    from capstone import Cs, CS_ARCH_X86, CS_MODE_32

    code_in, code_out, labels, patches = assemble()
    print(f"DATA:     {DATA:#010x}..{DATA + DATA_SIZE:#010x} ({DATA_SIZE} B RW)")
    print(f"CODE_IN:  {CODE_IN:#010x}..{CODE_IN + len(code_in):#010x} ({len(code_in)} / {CODE_IN_MAX} B RWX)")
    print(f"CODE_OUT: {CODE_OUT:#010x}..{CODE_OUT + len(code_out):#010x} ({len(code_out)} / {CODE_OUT_MAX} B RWX)")
    print("\nPatches:")
    for k, v in patches.items():
        print(f"  {k:4s}: {v.hex()}")
    print("\nCODE_IN_HEX:")
    hx = code_in.hex()
    for i in range(0, len(hx), 64):
        print(f'    "{hx[i:i+64]}"' + (" .." if i + 64 < len(hx) else ""))
    print("\nCODE_OUT_HEX:")
    hx = code_out.hex()
    for i in range(0, len(hx), 64):
        print(f'    "{hx[i:i+64]}"' + (" .." if i + 64 < len(hx) else ""))

    md = Cs(CS_ARCH_X86, CS_MODE_32)
    print("\nDisassembly CODE_IN:")
    for ins in md.disasm(code_in, CODE_IN):
        print(f"  {ins.address:#010x}  {ins.bytes.hex():20s} {ins.mnemonic:6s} {ins.op_str}")
    print("\nDisassembly CODE_OUT:")
    for ins in md.disasm(code_out, CODE_OUT):
        print(f"  {ins.address:#010x}  {ins.bytes.hex():20s} {ins.mnemonic:6s} {ins.op_str}")


if __name__ == "__main__":
    main()
