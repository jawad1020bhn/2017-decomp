"""One cave, two things: the ranking table the game already sorts, and the
levels the game already bands.

The game rebuilds a two-hundred-club table at event 31 -- once per day step,
inside `fcn_03675b95`. It credits each side with the weight of the OTHER
side's old place, so a big win over a big club moves a club further up. It
keeps `+0x08` untouched (the builder's own credit from `fcn_03674dbf`, one
per game played), writes `+0x0a` (the sort key, which is the sort key's
clone), zeroes `+0x0c`, and bands `+0x0e`. Its hook site, `0x03675fb3`, is a
plain `call fcn_03673ef9` (five bytes, so the patched `call` fits). The cave
runs after the hook returns: the table is already new, the sort has not
happened yet -- the cave leaves that ordering alone and lets the game's own
sorter follow.

The cave runs at event 31 on days when matches are played (the flag
`bit14 of word +0x06` is set), so the table never grows: it re-credits the
same fixtures each time, and a played match counts once per run. One run =
one scoring day, exactly like the builder's own pass.

FORM (a flag next to SCALE): the same fixtures age. A match from the last
two seasons keeps its full weight; every year after that it loses half. The
age comes from the fixture's own date -- `+0x08` holds the packed date
(u16 year, u8 month, u8 day; compared byte-wise to `fcn_038ae451`'s
result, C line 33806 and 66911) -- and today's date comes from the game
(`fcn_038ae451`), read once into scratch next to SCALE. So the fade is
stateless: no counter anywhere, the same save recomputes the same numbers.
The contribution is `(points * weight) SAR shift` with
`shift = clamp(completed years - 1, 0, 16)`; Python's `>>` on a negative
number floors, exactly like `sar`.

LEVELS: the cave's epilogue calls `fcn_036720d7` -- the game's own band
pass -- right after the game's sorter has reordered the table, in the same
order the career-setup builder uses (it calls the sorter, then the band
pass). So after the cave moves a club's points, its level band follows its
new place in the very same event-31 step: AI transfers, negotiations and
money see the level the club's place deserves. It is `cdecl`, no arguments,
plain `ret` (its epilogue is `pop esi; pop edi; pop ebx; mov esp,ebp;
pop ebp; ret`), so the cave may call it with no stack adjustment.

Two game functions are called: `fcn_038ae451` (today's date into a packed
u32, only when FORM is on) and `fcn_03673ef9` (the game's sorter), then
`fcn_036720d7` (the band pass). Their rel32s are absolute inside the cave,
so they travel with it.

Where the cave lives: a run of zeros at the tail of `.xcode`
(`[0x047d3a43, 0x047d3e00)`, section RWX, verified zero in the file).
The `.trace` tail after SeasonAwards is too small for the form arithmetic,
and `.xcode` is the section the game itself executes from.

The cave is an image of bytes the module writes before the hook call. It
carries its config inside: SCALE at `+0x00` (u32, 50000), FORM at `+0x04`
(u32, 1 = age the fixtures), TODAY scratch at `+0x08` (u32; the cave
fills it from `fcn_038ae451` on every run when FORM is on). The code starts
at `CAVE + CODE_OFF`. The cave reads SCALE to divide, FORM to decide
whether to age fixtures and to call today, and the table's count, which the
builder's own `fcn_03673ef9` comparator trusts to be right.

The reference `update()` mirrors the cave exactly -- same truncation, same
clamps, same order -- and the tests run the cave against it in the
emulator with the sorter and the band pass stubbed, so the table the cave
writes is the table the reference computes. The level call itself is
asserted by the tests (a recorder stub), not modelled: bands are the
game's own function.

Sider Lua constraints: one file, one `init`, only `log`, `memory`, string /
table / math functions; no pcall, no ffi, no bit, no require. The module
writes SCALE/FORM settings into the image each run and installs one
`call rel32` at the site.

Self-check: `python3 ranking_cave.py` prints the layout, assembles the
cave and checks it fits; `build` re-derives CODE_HEX and compares.
"""

import struct
from keystone import KS_ARCH_X86, KS_MODE_32, Ks
try:                                    # keystone 0.9.2
    from keystone import KS_ASSEMBLER_SYNTAX_INTEL as _SYNTAX_INTEL
except ImportError:                      # keystone 0.9.1
    from keystone import KS_OPT_SYNTAX_INTEL as _SYNTAX_INTEL

# ---------------------------------------------------------------- config ---
# The cave sits in the tail of .code at 0x02603000 (moved past
# 0x02597400..0x02599fff where some exe builds hold non-zero data/code;
# MLNews v4 lives at 0x02600000, MatchRatings v4 at 0x02602000).
CAVE = 0x03FC7DF0             # 60-byte config block (.trace RWX hole A, after NoFoulReplay)
CODE_ADDR = 0x03FC9440        # 827-byte code (.trace RWX hole B, after MLMoney)
CAVE_END = 0x03FC9780         # right before SeasonAwards.lua (0x03fc9780)
OFF_SCALE = 0x00              # u32: 0 -> no movement (vanilla)
OFF_FORM = 0x04               # u32: non-zero -> age the fixtures
OFF_TODAY = 0x08              # u32: packed date the cave fills (FORM only)
OFF_FULL_YEARS = 0x0C         # u32: seasons kept at full weight (0..10, default 2)
OFF_WIN_PTS = 0x10            # i32: base points for a win (default 150)
OFF_DRAW_PTS = 0x14           # i32: base points for a draw (default 50)
OFF_LOSS_PTS = 0x18           # i32: base points for a loss (signed, default -20)
OFF_GD_MULT = 0x1C            # u32: points per goal difference (default 12)
OFF_GD_CAP = 0x20             # u32: max |goal difference| counted (default 4)
OFF_AWAY_BONUS = 0x24         # u32: extra % for positive away results (default 15)
OFF_KO_R16 = 0x28             # u32: round 0x32 multiplier % (default 125)
OFF_KO_QF = 0x2C              # u32: round 0x33 multiplier % (default 140)
OFF_KO_SF = 0x30              # u32: round 0x34 multiplier % (default 160)
OFF_KO_FINAL = 0x34           # u32: round 0x35 multiplier % (default 200)
OFF_MAX_DELTA = 0x38          # u32: clamp |delta| per club per run (default 120)
CODE_OFF = 0x3C               # code follows the 60-byte config block

DEFAULT_SCALE = 50000         # realistic default divisor
DEFAULT_FULL_YEARS = 2
DEFAULT_WIN_PTS = 150
DEFAULT_DRAW_PTS = 50
DEFAULT_LOSS_PTS = -20
DEFAULT_GD_MULT = 12
DEFAULT_GD_CAP = 4
DEFAULT_AWAY_BONUS = 15
DEFAULT_KO_R16 = 125
DEFAULT_KO_QF = 140
DEFAULT_KO_SF = 160
DEFAULT_KO_FINAL = 200
DEFAULT_MAX_DELTA = 120

SITE = 0x03675FB3             # the game's own `call fcn_03673ef9`
SITE_BYTES = bytes.fromhex("e841dfffff")
CAVE_CALL_OFF = 0x5E          # patched `call` to `CAVE + CODE_OFF`

FCN_SORT = 0x03673EF9         # the game's table sorter
FCN_LEVELS = 0x036720D7       # the game's level-band pass (after the sort)
FCN_TODAY = 0x038AE451        # cdecl, packed date u16 year, u8 month, u8 day

# ----------------------------------------------------------------- table ---
MODE_OBJ = 0x026503E0         # the mode object (same one the builder reads)
OFF_MODE_DATA = 0x30          # its `+0x30` is the mode data
OFF_COUNT = 0xCCAD6C          # the table's row count (mode + ...)
OFF_ROWS = 0xCC84CC           # the rows themselves (mode + ...)
ROW = 16                      # bytes per row: id, place, base, points2, ...

OFF_MATCHES = 0x6F154C        # the fixture table (mode + ...)
MATCH = 0x24C                 # bytes per fixture
MATCHES = 9000                # the fixture table's fixed size

FLAGS_PLAYED = 0x4000         # bit14 of word +0x06: this match has a result

# fixture record, from the decompiled source (036.c: match number u16 +0x00
# (0xffff = free), competition id u16 +0x04 with bit30 of the dword = the
# "has a result" gate, round = bits0-11 of word +0x06, packed date at +0x08,
# home club id u32 +0x0c, away club id u32 +0x10, home goals u8 +0x14, away
# goals u8 +0x17; stride +0x24c, count 9000). The club ids at +0x0c/+0x10
# are the same ids the ranking rows carry at +0x00 (a scan of a real save
# finds those ids at exactly those two offsets).

MAX_ROWS = 0x28A              # 650: 499/500/510 leagues plus headroom

# ------------------------------------------------------------------ asm ----
# cdecl, entered with the game's return address on the stack (the cave sits
# where `call fcn_03673ef9` would run). It pushes everything it uses.
# Stack at the fixture loop: [esp]=j, [esp+4]=i, [esp+8]=raw2, [esp+12]=raw1,
# [esp+16]=shift, top pushed last -- five slots, `add esp,20` cleans up.
ASM = """
    pushad
    mov eax, [0x{MODE_OBJ:X}]
    test eax, eax
    jz out__
    mov ebx, [eax + 0x{OFF_MODE_DATA:X}]
    test ebx, ebx
    jz out__
    mov ebp, [ebx + 0x{OFF_COUNT:X}]
    test ebp, ebp
    jz out__
    cmp ebp, 0x{MAX_ROWS:X}
    jbe count_ok__
    mov ebp, 0x{MAX_ROWS:X}
count_ok__:
    cmp dword ptr [0x{CAVE:X} + 0x{OFF_FORM:X}], 0
    je today_done__
    lea eax, [0x{CAVE:X} + 0x{OFF_TODAY:X}]
    push eax
    call 0x{FCN_TODAY:X}
    add esp, 4
today_done__:
    mov ecx, ebp
    shl ecx, 2
    sub esp, ecx
    mov edi, esp
    mov eax, esp
zero__:
    mov dword ptr [edi], 0
    add edi, 4
    sub ecx, 4
    jnz zero__
    mov ebp, esp
    lea esi, [ebx + 0x{OFF_MATCHES:X}]
    lea edi, [esi + 0x{MATCH:X} * 0x{MATCHES:X}]
mloop__:
    cmp esi, edi
    jae rows__
    test word ptr [esi + 6], 0x{FLAGS_PLAYED:X}
    jz mnext__
    cmp dword ptr [0x{CAVE:X} + 0x{OFF_FORM:X}], 0
    jne date__
    xor eax, eax
    jmp shift_push__
date__:
    movzx edx, word ptr [esi + 8]
    test edx, edx
    jz shift_zero__
    movzx eax, word ptr [0x{CAVE:X} + 0x{OFF_TODAY:X}]
    test eax, eax
    jz shift_zero__
    sub eax, edx
    movzx edx, byte ptr [esi + 0x0a]
    cmp byte ptr [0x{TODAY_M:X}], dl
    jb not_anniv__
    ja anniv_ok__
    movzx edx, byte ptr [esi + 0x0b]
    cmp byte ptr [0x{TODAY_D:X}], dl
    jae anniv_ok__
not_anniv__:
    dec eax
anniv_ok__:
    mov edx, dword ptr [0x{CAVE:X} + 0x{OFF_FULL_YEARS:X}]
    test edx, edx
    jz sh_chk__
    dec edx
    sub eax, edx
sh_chk__:
    test eax, eax
    jge sh_pos__
    xor eax, eax
    jmp shift_push__
sh_pos__:
    cmp eax, 0x10
    jle shift_push__
    mov eax, 0x10
    jmp shift_push__
shift_zero__:
    xor eax, eax
shift_push__:
    push eax
    # Compute home raw points with KO round multiplier
    movzx eax, byte ptr [esi + 0x14]
    movzx ecx, byte ptr [esi + 0x17]
    call raw__
    call apply_ko__
    push eax
    # Compute away raw points with away bonus (if positive) + KO multiplier
    movzx eax, byte ptr [esi + 0x17]
    movzx ecx, byte ptr [esi + 0x14]
    call raw__
    call apply_away__
    call apply_ko__
    push eax
    mov eax, [esi + 0x0c]
    call row__
    push eax
    mov eax, [esi + 0x10]
    call row__
    push eax
    test dword ptr [esp + 4], -1
    js side2__
    mov eax, [esp]
    call place__
    call weight__
    imul eax, dword ptr [esp + 0x0c]
    mov ecx, dword ptr [esp + 0x10]
    sar eax, cl
    imul ecx, dword ptr [esp + 4], 4
    add dword ptr [ebp + ecx], eax
side2__:
    test dword ptr [esp], -1
    js clean__
    mov eax, [esp + 4]
    call place__
    call weight__
    imul eax, dword ptr [esp + 8]
    mov ecx, dword ptr [esp + 0x10]
    sar eax, cl
    imul ecx, dword ptr [esp], 4
    add dword ptr [ebp + ecx], eax
clean__:
    add esp, 0x14
mnext__:
    add esi, 0x{MATCH:X}
    jmp mloop__
rows__:
    mov eax, dword ptr [0x{CAVE:X} + 0x{OFF_SCALE:X}]
    test eax, eax
    jz rdone__
    xor edx, edx
rloop__:
    call count__
    cmp edx, eax
    jae rdone__
    push edx
    imul esi, edx, 4
    imul edi, edx, 0x10
    lea eax, [ebx + 0x{OFF_ROWS:X}]
    add edi, eax
    mov eax, dword ptr [ebp + esi]
    cdq
    idiv dword ptr [0x{CAVE:X} + 0x{OFF_SCALE:X}]
    mov ecx, dword ptr [0x{CAVE:X} + 0x{OFF_MAX_DELTA:X}]
    test ecx, ecx
    jz no_dclamp__
    cmp eax, ecx
    jle dlo__
    mov eax, ecx
    jmp no_dclamp__
dlo__:
    neg ecx
    cmp eax, ecx
    jge no_dclamp__
    mov eax, ecx
no_dclamp__:
    movzx ecx, word ptr [edi + 0x0a]
    cmp word ptr [edi + 0x0c], 0
    jne cur_ok__
    movzx ecx, word ptr [edi + 0x08]
cur_ok__:
    add ecx, eax
    test ecx, ecx
    jns clamp_hi__
    xor ecx, ecx
    jmp clamp__
clamp_hi__:
    cmp ecx, 0x7fff
    jle clamp__
    mov ecx, 0x7fff
clamp__:
    mov word ptr [edi + 0x0a], cx
    pop edx
    add edx, 1
    jmp rloop__
rdone__:
    call count__
    shl eax, 2
    add esp, eax
    popad
    call 0x{FCN_SORT:X}
    call 0x{FCN_LEVELS:X}
    ret
out__:
    popad
    ret

raw__:
    cmp eax, ecx
    jg rw__
    jl rawl__
    mov edx, dword ptr [0x{CAVE:X} + 0x{OFF_DRAW_PTS:X}]
    jmp rg__
rw__:
    mov edx, dword ptr [0x{CAVE:X} + 0x{OFF_WIN_PTS:X}]
    jmp rg__
rawl__:
    mov edx, dword ptr [0x{CAVE:X} + 0x{OFF_LOSS_PTS:X}]
rg__:
    sub eax, ecx
    mov ecx, dword ptr [0x{CAVE:X} + 0x{OFF_GD_CAP:X}]
    cmp eax, ecx
    jle rg1__
    mov eax, ecx
rg1__:
    neg ecx
    cmp eax, ecx
    jge rg2__
    mov eax, ecx
rg2__:
    imul eax, dword ptr [0x{CAVE:X} + 0x{OFF_GD_MULT:X}]
    add eax, edx
    ret

apply_away__:
    test eax, eax
    jle aa_ret__
    mov ecx, dword ptr [0x{CAVE:X} + 0x{OFF_AWAY_BONUS:X}]
    test ecx, ecx
    jz aa_ret__
    add ecx, 0x64
    imul eax, ecx
    cdq
    mov ecx, 0x64
    idiv ecx
aa_ret__:
    ret

apply_ko__:
    movzx ecx, word ptr [esi + 6]
    and ecx, 0xfff
    cmp ecx, 0x35
    je ak_fin__
    cmp ecx, 0x34
    je ak_sf__
    cmp ecx, 0x33
    je ak_qf__
    cmp ecx, 0x32
    je ak_r16__
    ret
ak_fin__:
    mov ecx, dword ptr [0x{CAVE:X} + 0x{OFF_KO_FINAL:X}]
    jmp ak_mul__
ak_sf__:
    mov ecx, dword ptr [0x{CAVE:X} + 0x{OFF_KO_SF:X}]
    jmp ak_mul__
ak_qf__:
    mov ecx, dword ptr [0x{CAVE:X} + 0x{OFF_KO_QF:X}]
    jmp ak_mul__
ak_r16__:
    mov ecx, dword ptr [0x{CAVE:X} + 0x{OFF_KO_R16:X}]
ak_mul__:
    cmp ecx, 0x64
    je ak_ret__
    imul eax, ecx
    cdq
    mov ecx, 0x64
    idiv ecx
ak_ret__:
    ret

weight__:
    mov ecx, 0x258
    sub ecx, eax
    cmp ecx, 0x64
    jge w1__
    mov ecx, 0x64
w1__:
    cmp ecx, 0x258
    jle w2__
    mov ecx, 0x258
w2__:
    mov eax, ecx
    ret

place__:
    mov edx, eax
    test edx, edx
    js pmiss__
    push edx
    call count__
    pop edx
    cmp edx, eax
    jae pmiss__
    imul eax, edx, 0x10
    mov eax, [0x{OFF_ROWS:X} + ebx + eax + 4]
    ret
pmiss__:
    mov eax, 0x12c
    ret

row__:
    xor ecx, ecx
rl__:
    push eax
    call count__
    cmp ecx, eax
    jae rl_miss__
    imul edx, ecx, 0x10
    pop eax
    cmp dword ptr [0x{OFF_ROWS:X} + ebx + edx], eax
    je rfound__
    add ecx, 1
    jmp rl__
rl_miss__:
    pop eax
rmiss__:
    or eax, -1
    ret
rfound__:
    mov eax, ecx
    ret

count__:
    mov eax, [ebx + 0x{OFF_COUNT:X}]
    cmp eax, 0x{MAX_ROWS:X}
    jbe cnt__
    mov eax, 0x{MAX_ROWS:X}
cnt__:
    ret
"""


def _asm():
    today_m = CAVE + OFF_TODAY + 2
    today_d = CAVE + OFF_TODAY + 3
    text = ASM.format(
        MODE_OBJ=MODE_OBJ, OFF_MODE_DATA=OFF_MODE_DATA, OFF_COUNT=OFF_COUNT,
        MAX_ROWS=MAX_ROWS, CAVE=CAVE, OFF_FORM=OFF_FORM, OFF_TODAY=OFF_TODAY,
        OFF_SCALE=OFF_SCALE, OFF_FULL_YEARS=OFF_FULL_YEARS,
        OFF_WIN_PTS=OFF_WIN_PTS, OFF_DRAW_PTS=OFF_DRAW_PTS,
        OFF_LOSS_PTS=OFF_LOSS_PTS, OFF_GD_MULT=OFF_GD_MULT,
        OFF_GD_CAP=OFF_GD_CAP, OFF_AWAY_BONUS=OFF_AWAY_BONUS,
        OFF_KO_R16=OFF_KO_R16, OFF_KO_QF=OFF_KO_QF,
        OFF_KO_SF=OFF_KO_SF, OFF_KO_FINAL=OFF_KO_FINAL,
        OFF_MAX_DELTA=OFF_MAX_DELTA,
        FCN_TODAY=FCN_TODAY, FCN_SORT=FCN_SORT,
        FCN_LEVELS=FCN_LEVELS, OFF_MATCHES=OFF_MATCHES, MATCH=MATCH,
        MATCHES=MATCHES, FLAGS_PLAYED=FLAGS_PLAYED, OFF_ROWS=OFF_ROWS,
        ROW=ROW, TODAY_M=today_m, TODAY_D=today_d)
    return text


def assemble(text=None):
    if text is None:
        text = _asm()
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    ks.syntax = _SYNTAX_INTEL
    addr, _ = ks.asm(text, addr=CODE_ADDR)
    return bytes(addr)


def build_code():
    return assemble(_asm())


# the exact bytes the module writes; the tests and MLRanking.lua compare
CODE_HEX = build_code().hex()

# the mode object's +0x30 (name the tests use)
MODE_OFF = OFF_MODE_DATA


# -------------------------------------------------------------- reference --
def _u32(b, o):
    return int.from_bytes(b[o:o + 4], "little")


def _u16(b, o):
    return int.from_bytes(b[o:o + 2], "little")


def _c_div(a, b):
    return int(a / b)


def _raw(gf, ga, win_pts=DEFAULT_WIN_PTS, draw_pts=DEFAULT_DRAW_PTS,
         loss_pts=DEFAULT_LOSS_PTS, gd_mult=DEFAULT_GD_MULT, gd_cap=DEFAULT_GD_CAP):
    if gf > ga:
        base = win_pts
    elif gf == ga:
        base = draw_pts
    else:
        base = loss_pts
    gd = max(-gd_cap, min(gd_cap, gf - ga))
    return base + gd * gd_mult


def _ko_pct(rnd, ko_r16=DEFAULT_KO_R16, ko_qf=DEFAULT_KO_QF,
            ko_sf=DEFAULT_KO_SF, ko_final=DEFAULT_KO_FINAL):
    r = rnd & 0xFFF
    if r == 0x35:
        return ko_final
    if r == 0x34:
        return ko_sf
    if r == 0x33:
        return ko_qf
    if r == 0x32:
        return ko_r16
    return 100


def _weight(place):
    return min(max(600 - place, 100), 600)


def update(count, rows, matches, scale=DEFAULT_SCALE, today=None,
           form=True, full_years=DEFAULT_FULL_YEARS,
           win_pts=DEFAULT_WIN_PTS, draw_pts=DEFAULT_DRAW_PTS,
           loss_pts=DEFAULT_LOSS_PTS, gd_mult=DEFAULT_GD_MULT,
           gd_cap=DEFAULT_GD_CAP, away_bonus=DEFAULT_AWAY_BONUS,
           ko_r16=DEFAULT_KO_R16, ko_qf=DEFAULT_KO_QF,
           ko_sf=DEFAULT_KO_SF, ko_final=DEFAULT_KO_FINAL,
           max_delta=DEFAULT_MAX_DELTA):
    """Exact Python mirror of MLRanking v2 cave arithmetic."""
    count = min(count, MAX_ROWS)
    if not scale:
        return rows                 # SCALE = 0: the cave writes nothing
    out = bytearray(rows)
    acc = [0] * count
    for m in range(MATCHES):
        off = m * MATCH
        rword = _u16(matches, off + 6)
        if rword & FLAGS_PLAYED == 0:
            continue
        shift = 0
        if form and today is not None:
            fy = _u16(matches, off + 8)
            fm, fd = matches[off + 0x0A], matches[off + 0x0B]
            ty, tm, td = today
            if fy and ty:
                age = ty - fy
                if (tm, td) < (fm, fd):
                    age -= 1
                shift = age - (full_years - 1 if full_years > 0 else 0)
                if shift < 0:
                    shift = 0
                elif shift > 16:
                    shift = 16
        kp = _ko_pct(rword, ko_r16, ko_qf, ko_sf, ko_final)
        a = _row(out, count, _u32(matches, off + 0x0C))
        b = _row(out, count, _u32(matches, off + 0x10))
        g1, g2 = matches[off + 0x14], matches[off + 0x17]
        rh = _raw(g1, g2, win_pts, draw_pts, loss_pts, gd_mult, gd_cap)
        if kp != 100:
            rh = _c_div(rh * kp, 100)
        ra = _raw(g2, g1, win_pts, draw_pts, loss_pts, gd_mult, gd_cap)
        if ra > 0 and away_bonus:
            ra = _c_div(ra * (100 + away_bonus), 100)
        if kp != 100:
            ra = _c_div(ra * kp, 100)
        if a >= 0:
            acc[a] += (rh * _weight(_place(out, b))) >> shift
        if b >= 0:
            acc[b] += (ra * _weight(_place(out, a))) >> shift
    for i in range(count):
        delta = _c_div(acc[i], scale)
        if max_delta:
            delta = max(-max_delta, min(max_delta, delta))
        p2 = _u16(out, i * ROW + 0x0A)
        base = _u16(out, i * ROW + 8)
        last = _u16(out, i * ROW + 0x0C)
        points = p2 if last else base
        _pack16(out, i * ROW + 0x0A,
                min(max(points + delta, 0), 32767))
    return out


def _row(rows, count, club):
    for i in range(count):
        if _u32(rows, i * ROW) == club:
            return i
    return -1


def _place(rows, i):
    """The place field of row i; 300 when the opponent is not ranked."""
    if i < 0 or i >= len(rows) // ROW:
        return 300
    return _u16(rows, i * ROW + 4)


def _pack16(buf, off, value):
    buf[off:off + 2] = int(value).to_bytes(2, "little")


# ------------------------------------------------------------------ build --
def config_image(scale=DEFAULT_SCALE, form=1, full_years=DEFAULT_FULL_YEARS,
                 win_pts=DEFAULT_WIN_PTS, draw_pts=DEFAULT_DRAW_PTS,
                 loss_pts=DEFAULT_LOSS_PTS, gd_mult=DEFAULT_GD_MULT,
                 gd_cap=DEFAULT_GD_CAP, away_bonus=DEFAULT_AWAY_BONUS,
                 ko_r16=DEFAULT_KO_R16, ko_qf=DEFAULT_KO_QF,
                 ko_sf=DEFAULT_KO_SF, ko_final=DEFAULT_KO_FINAL,
                 max_delta=DEFAULT_MAX_DELTA):
    block = bytearray(CODE_OFF)
    struct.pack_into("<III", block, OFF_SCALE, int(scale), int(form), 0)
    struct.pack_into("<I", block, OFF_FULL_YEARS, int(full_years))
    struct.pack_into("<iii", block, OFF_WIN_PTS, int(win_pts), int(draw_pts), int(loss_pts))
    struct.pack_into("<II", block, OFF_GD_MULT, int(gd_mult), int(gd_cap))
    struct.pack_into("<I", block, OFF_AWAY_BONUS, int(away_bonus))
    struct.pack_into("<IIII", block, OFF_KO_R16, int(ko_r16), int(ko_qf), int(ko_sf), int(ko_final))
    struct.pack_into("<I", block, OFF_MAX_DELTA, int(max_delta))
    return bytes(block)


def build_image(scale=DEFAULT_SCALE, form=1, **kw):
    return config_image(scale, form, **kw) + build_code()


def patched_site():
    rel = CODE_ADDR - (SITE + 5)
    assert -2 ** 31 <= rel < 2 ** 31, "cave out of rel32 range of the site"
    return b"\xe8" + rel.to_bytes(4, "little", signed=True)


def cave_end():
    return CODE_ADDR + len(build_code())


def main():
    print("config: SCALE@+%#x FORM@+%#x TODAY@+%#x code@%#x"
          % (OFF_SCALE, OFF_FORM, OFF_TODAY, CODE_ADDR))
    print("cave: cfg %#x..%#x, code %#x..%#x (end %#x)"
          % (CAVE, CAVE + CODE_OFF, CODE_ADDR, CODE_ADDR + len(build_code()), cave_end()))
    assert cave_end() <= CAVE_END, "cave does not fit its zero run"
    print("site:  %#x  %s" % (SITE, SITE_BYTES.hex()))
    print("patch: %s" % patched_site().hex())
    code = build_code()
    print("code:  %d bytes" % len(code))
    print("hex:   %s" % code.hex())


if __name__ == "__main__":
    main()
