"""MLRanking cave: rank-linked points on top of the vanilla ranking.

Why: the hidden pecking order of 499 clubs (place, points, level) drives the
game's AI, negotiation boldness and money, but after career setup the points
never move again on their own - the game only adds fixed per-competition
credits at two events a season. This cave adds a small movement on top of the
same number, so a season's actual results change the pecking order, while
every vanilla writer stays untouched (the "vanilla-first delta").

The vanilla facts (decompiled, see MASTER_LEAGUE.md section 16):

* The table sits in the mode object at +0xcc84cc, count u32 at +0xccad6c,
  rows of 16 bytes: club id +0, place +4, base points +8, points2 +0xa (the
  number everything else reads), the event add +0xc, level +0xe.
* Career setup builds it (fcn_03675042): points = points2 = a per-club
  base from the club's league standing.
* Event 31 (28 Jun / 29 Dec) runs fcn_03676016 -> fcn_03675b95, which zeroes
  +0xc on every row, gives listed clubs points2 = base + a fixed credit from
  a static table (cup champion50, runner-up40, league places20-50) and then
  re-sorts the whole table by points2 with fcn_03673ef9, rewriting the place.
* Fixtures: the mode object's match table at +0x6f154c, stride0x24c, up to
  9,000 records; +0x00 own number (0xffff = free), +0x04 competition id,
  +0x06 bit14 = "has been played", +0x0c/+0x10 teams, +0x14/+0x17 goals
  (bytes +0x15/+0x16 are not the score for every match: a few records carry
  extra time or penalties there, so only +0x14/+0x17 are read).

The cave (written at CAVE, reached from a patched call at SITE):

* SITE - the call to the vanilla sorter at the end of fcn_03675b95 (its
  other call, fcn_03674dbf in the builder, is left alone). The patch turns
  that call into "call cave"; the cave does its work and then runs the very
  same fcn_03673ef9, so the vanilla sorting and place rewriting is what
  finally runs either way.
* Every played fixture credits both clubs that are in the table: raw =
  result * 50 + goal difference * 10 (result 3/1/0, goal difference clamped
  to -3..3), weight = 600 - opponent place clamped to 100..600 (the higher
  the opponent, the bigger the reward). A club with no opponent in the
  table (or no opponent at all) is weighted as a mid-table side (place300).
* Each row's points2 = (vanilla event add already applied ? points2 : base)
  + sum / SCALE. The branch keeps the number identical to vanilla when the
  cave adds nothing, and re-derives from base when there is no add yet, so
  running the cave twice in a row cannot compound. SCALE is a config dword
  at CAVE+0 (default50,000: one strong season moves a top club about20
  points, a mid-table club about5;0 leaves points2 alone and the cave only
  runs the vanilla sort). The result is clamped to 0..32767 so
  the signed high word the sorter reads stays positive.
* No date, no counter, no game call: points2 = base + f(all results so far).
  The game's own event credits keep stacking on top, so the two systems add
  up exactly once each. State lives only in the table itself, so saving and
  reloading changes nothing.

Emulator: the cave reads the global mode object at0x026503e0 (+0x30 =
mode_data), the same cell MLMoney uses. test_ranking.py runs this code and
the vanilla sorter behind it on a synthetic table.

    python3 ranking_cave.py            prints the layout and the code hex
    python3 ranking_cave.py build      reassembles and checks CODE_HEX
"""
import struct
import sys

try:
    from keystone import Ks, KS_ARCH_X86, KS_MODE_32
except ImportError:                                        # noqa: N818
    Ks = None

SITE = 0x03675FB3                 # call fcn_03673ef9 in fcn_03675b95
SITE_BYTES = b"\xe8\x41\xdf\xff\xff"
FCN_SORT = 0x03673EF9
CAVE = 0x03FC9B70                 # after SeasonAwards (0x03fc9780-0x03fc9b6c)
CAVE_END = 0x03FC9DA0             # the next function in the run
CODE_OFF = 0x4                    # config: u32 SCALE at CAVE+0..3
CONFIG = CAVE                     # the SCALE dword the cave reads
MODE_OBJ = 0x026503E0             # global mode object (MLMoney get_mode_data)
MODE_OFF = 0x30                   # -> mode_data
OFF_COUNT = 0xCCAD6C
OFF_ROWS = 0xCC84CC
ROW = 0x10
OFF_MATCHES = 0x6F154C
MATCH = 0x24C
MATCHES = 9000
MAX_ROWS = 0x28A                  # the builder's own row cap (650)
DEFAULT_SCALE = 50000
FLAGS_PLAYED = 0x4000             # bit14 of the fixture's word at +6

ASM = """
    pushad
    mov eax, dword ptr [{mode_obj}]
    test eax, eax
    je out__
    mov ebx, dword ptr [eax + {mode_off}]
    test ebx, ebx
    je out__
    mov ebp, dword ptr [ebx + {count}]
    test ebp, ebp
    je out__
    cmp ebp, {max_rows}
    jbe cnt__
    mov ebp, {max_rows}
cnt__:
    mov ecx, ebp
    shl ecx, 2
    sub esp, ecx
    mov ebp, esp
    mov edi, esp
    shr ecx, 2
    xor eax, eax
    rep stosd
    lea esi, [ebx + {matches}]
    lea edi, [esi + {match_span}]
mloop__:
    cmp esi, edi
    jae rows__
    test word ptr [esi + 6], {played}
    jz mnext__
    movzx eax, byte ptr [esi + 0x14]
    movzx ecx, byte ptr [esi + 0x17]
    call raw__
    push eax
    movzx eax, byte ptr [esi + 0x17]
    movzx ecx, byte ptr [esi + 0x14]
    call raw__
    push eax
    mov eax, dword ptr [esi + 0x0c]
    call row__
    push eax
    mov eax, dword ptr [esi + 0x10]
    call row__
    push eax
    test dword ptr [esp + 4], -1
    js s2__
    mov eax, [esp]
    call place__
    call weight__
    imul eax, dword ptr [esp + 12]
    imul ecx, dword ptr [esp + 4], 4
    add dword ptr [ebp + ecx], eax
s2__:
    test dword ptr [esp], -1
    js clean__
    mov eax, [esp + 4]
    call place__
    call weight__
    imul eax, dword ptr [esp + 8]
    imul ecx, dword ptr [esp], 4
    add dword ptr [ebp + ecx], eax
clean__:
    add esp, 16
mnext__:
    add esi, {match}
    jmp mloop__
rows__:
    call count__
    test eax, eax
    je restore__
    mov edi, dword ptr [{config}]
    test edi, edi
    jz restore__
    xor edx, edx
rloop__:
    call count__
    cmp edx, eax
    jae restore__
    mov eax, dword ptr [ebp + edx * 4]
    push edx
    cdq
    idiv edi
    pop edx
    imul esi, edx, {row}
    lea esi, [ebx + esi + {rows_off}]
    movzx ecx, word ptr [esi + 0xc]
    test ecx, ecx
    jnz acc__
    movzx ecx, word ptr [esi + 8]
    jmp add__
acc__:
    movzx ecx, word ptr [esi + 0xa]
add__:
    add ecx, eax
    test ecx, ecx
    jns cl1__
    xor ecx, ecx
cl1__:
    cmp ecx, 32767
    jle cl2__
    mov ecx, 32767
cl2__:
    mov word ptr [esi + 0xa], cx
    inc edx
    jmp rloop__
restore__:
    call count__
    shl eax, 2
    add esp, eax
    popad
    call {sort}
    ret
out__:
    popad
    ret
raw__:
    xor edx, edx
    cmp eax, ecx
    ja win__
    je drw__
    jmp gd__
win__:
    mov edx, 150
    jmp gd__
drw__:
    mov edx, 50
gd__:
    sub eax, ecx
    cmp eax, 3
    jle gl__
    mov eax, 3
gl__:
    cmp eax, -3
    jge gg__
    mov eax, -3
gg__:
    imul eax, 10
    add eax, edx
    ret
weight__:
    mov edx, 600
    sub edx, eax
    cmp edx, 100
    jge wl__
    mov edx, 100
wl__:
    cmp edx, 600
    jle wh__
    mov edx, 600
wh__:
    mov eax, edx
    ret
row__:
    push eax
    call count__
    mov edx, eax
    pop eax
    push esi
    lea esi, [ebx + {rows_off}]
    xor ecx, ecx
fs__:
    cmp ecx, edx
    jae fm__
    cmp dword ptr [esi], eax
    je fh__
    add esi, {row}
    inc ecx
    jmp fs__
fh__:
    mov eax, ecx
    pop esi
    ret
fm__:
    or eax, -1
    pop esi
    ret
count__:
    mov eax, dword ptr [ebx + {count}]
    cmp eax, {max_rows}
    jbe cnt2__
    mov eax, {max_rows}
cnt2__:
    ret
place__:
    push eax
    call count__
    mov edx, eax
    pop eax
    push esi
    cmp eax, 0
    jl pm__
    cmp eax, edx
    jae pm__
    lea esi, [ebx + {rows_off}]
    imul eax, {row}
    movzx eax, word ptr [esi + eax + 4]
    pop esi
    ret
pm__:
    mov eax, 300
    pop esi
    ret
"""


def assemble():
    """The cave's machine code, assembled at CAVE + CODE_OFF."""
    if Ks is None:
        raise SystemExit("pip install keystone-engine")
    text = ASM.format(
        mode_obj=hex(MODE_OBJ), mode_off=hex(MODE_OFF), count=hex(OFF_COUNT),
        max_rows=hex(MAX_ROWS), rows_off=hex(OFF_ROWS), row=hex(ROW),
        matches=hex(OFF_MATCHES), match=hex(MATCH),
        match_span=hex(MATCH * MATCHES), played=hex(FLAGS_PLAYED),
        config=hex(CONFIG), sort=hex(FCN_SORT))
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    code, _ = ks.asm(text, CAVE + CODE_OFF)
    return bytes(code)


def update(count, rows, matches, scale=DEFAULT_SCALE):
    """The reference model: what one cave run must write into `rows`.

    rows: bytearray of count*16 table bytes, matches: bytes of the match
    table. Returns the new rows; the cave's asm is the same function.
    """
    count = min(count, MAX_ROWS)
    acc = [0] * count
    for m in range(MATCHES):
        rec = matches[m * MATCH:(m + 1) * MATCH]
        if not struct.unpack_from("<H", rec, 6)[0] & FLAGS_PLAYED:
            continue
        t1, t2 = struct.unpack_from("<II", rec, 0x0c)
        g1, g2 = rec[0x14], rec[0x17]
        i = _row(rows, count, t1)
        j = _row(rows, count, t2)
        if i >= 0:
            acc[i] += _raw(g1, g2) * _weight(_place(rows, count, j))
        if j >= 0:
            acc[j] += _raw(g2, g1) * _weight(_place(rows, count, i))
    if not scale:
        return rows
    for i in range(count):
        off = i * ROW
        delta = _trunc(acc[i], scale)
        last = struct.unpack_from("<H", rows, off + 0xc)[0]
        cur = struct.unpack_from("<H", rows, off + (0xa if last else 8))[0]
        new = max(0, min(32767, cur + delta))
        struct.pack_into("<H", rows, off + 0xa, new)
    return rows


def _row(rows, count, team):
    for i in range(count):
        if struct.unpack_from("<I", rows, i * ROW)[0] == team:
            return i
    return -1


def _place(rows, count, i):
    if i < 0 or i >= count:
        return 300
    return struct.unpack_from("<H", rows, i * ROW + 4)[0]


def _raw(gf, ga):
    res = 3 if gf > ga else 1 if gf == ga else 0
    gd = max(-3, min(3, gf - ga))
    return res * 50 + gd * 10


def _weight(place):
    return max(100, min(600, 600 - place))


def _trunc(value, scale):
    q = abs(value) // scale
    return -q if value < 0 else q


def config_image(scale=DEFAULT_SCALE):
    image = bytearray(CODE_OFF)
    struct.pack_into("<I", image, 0, scale)
    return bytes(image)


def build_image(scale=DEFAULT_SCALE):
    return config_image(scale) + assemble()


CODE_HEX = (
    "60a1e003650285c00f84490100008b583085db0f843e0100008bab6cadcc0085ed0f8430010000"
    "81fd8a0200007605bd8a02000089e9c1e10229cc89e589e7c1e90231c0f3ab8db34c156f008dbe"
    "e0bf500039fe0f838d00000066f746060040747a0fb646140fb64e17e8ea000000500fb646170f"
    "b64e14e8dc000000508b460ce826010000508b4610e81d01000050f7442404ffffffff781b8b04"
    "24e846010000e8e40000000faf44240c6b4c24040401440d00f70424ffffffff781b8b442404e8"
    "21010000e8bf0000000faf4424086b0c240401440d0083c41081c64c020000e96bffffffe8e900"
    "000085c074568b3d709bfc0385ff744c31d2e8d400000039c273418b4495005299f7ff5a6bf210"
    "8db433cc84cc000fb74e0c85c975060fb74e08eb040fb74e0a01c185c9790231c981f9ff7f0000"
    "7e05b9ff7f000066894e0a42ebb6e88a000000c1e00201c461e82fa26affc361c331d239c87704"
    "7409eb0cba96000000eb05ba3200000029c883f8037e05b80300000083f8fd7d05b8fdffffff6b"
    "c00a01d0c3ba5802000029c283fa647d05ba6400000081fa580200007e05ba5802000089d0c350"
    "e82300000089c258568db3cc84cc0031c939d1730e3906740683c61041ebf289c85ec383c8ff5e"
    "c38b836cadcc003d8a0200007605b88a020000c350e8e7ffffff89c2585683f8007c1439d07310"
    "8db3cc84cc006bc0100fb74406045ec3b82c0100005ec3"
)


def patched_site():
    rel = (CAVE + CODE_OFF) - (SITE + 5)
    return b"\xe8" + struct.pack("<i", rel)


def cave_end():
    return CAVE + CODE_OFF + len(assemble())


def main():
    code = assemble()
    print("config  %08x  SCALE u32 (default %d)" % (CONFIG, DEFAULT_SCALE))
    print("code    %08x-%08x  %d bytes, ends %08x (run ends %08x)"
          % (CAVE + CODE_OFF, cave_end() - 1, len(code), cave_end(), CAVE_END))
    assert cave_end() <= CAVE_END, "the cave overruns the zero run"
    print("site    %08x  %s -> %s"
          % (SITE, SITE_BYTES.hex(), patched_site().hex()))
    print("code hex (%d bytes):" % len(code))
    hexs = code.hex()
    for i in range(0, len(hexs), 78):
        print('"' + hexs[i:i + 78] + '"')
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        assert CODE_HEX, "CODE_HEX is empty"
        assert hexs == CODE_HEX, "assemble() != CODE_HEX"
        print("build: CODE_HEX matches (%d bytes)" % len(code))
    return 0


if __name__ == "__main__":
    sys.exit(main())
