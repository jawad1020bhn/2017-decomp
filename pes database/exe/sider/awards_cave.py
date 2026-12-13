"""What SeasonAwards.lua puts into PES2017.exe, and the same arithmetic as Python.

    python3 awards_cave.py            print the layout and the code bytes
    python3 awards_cave.py build      assemble the code again (needs: pip install keystone-engine)
                                      and compare it with the bytes kept in this file

SeasonAwards.lua makes the season awards (World/UEFA/CONMEBOL/AFC player of the
year) follow real performance: the cave widens the candidate list at
fcn_03669c92 with the user club's own squad, scores every added candidate the
way the game scores its nominees (mean per-match rating from the season match
table), re-sorts with the game's own sorter and then lets vanilla stage the
top three unchanged.

The vanilla decision (all read from the decompiled source):

  Day-end events 41/43/44 (fcn_0362eb70 / fcn_036696e1) run the
  SpecialTitleSet* slot1 steps - World fcn_0366a602, UEFA+CONMEBOL
  fcn_0366d213, AFC fcn_0366c735 - on event days (day-of-season gates via
  fcn_038558cc; the dispatcher only runs them in modes 0xc/0xd):

    1. Nomination (e.g. World fcn_03667882): leaders of the competitions in
       the table at 0x02100f24 land in the process object's eight 12-byte
       slots at this+0x68 {i16 season, i32 player, i32 threshold}.
    2. Step fcn_0366a602: keeps candidates whose threshold <= config 0x2b
       (via fcn_038278b0), dedups them, then scans the season match table at
       mode+0x6f154c (stride 0x24c, up to 9000 entries). A match counts when
       bit30 of +4 is set, fcn_038a4af9(+4 word) == 0, the kind byte at +0x0a
       is 8..12 and the packed date at +8 is within 365 days of fcn_038ae451()
       (packed compare + fcn_03135cea < 0x16d). For every candidate present
       in the match (fcn_0329d8e5 / fcn_0329d810, thiscall ecx = match,
       key {i16 season, i32 player}) it adds the per-match rating field at
       slot+0xc bits 7..13 (rating x10, clamped to 100 - the same field
       fcn_03704b6f writes from round(+0x1034 * 10)) into rating_sum and
       counts appearances; it also counts apps and team matches for the
       participation gate (apps * 100 >= team_matches * 60).
    3. Score = ROUND(mean rating * factor), factor = 1.0 or the float at
       0x024febbc when config 0xc < 4 (a global multiplier - it does not
       change the ranking). Candidates whose fcn_0385400e(player) > 5 are
       scored directly; user-club candidates take the mode 0xd/0xc path.
    4. fcn_03667182 (in-place descending sort by score, tie-break
       fcn_03855998) orders the vector, then fcn_03669c92 pops up to three
       elements from the END into the award record's staged slots
       +0x38/+0x48/+0x58, with checksums (fcn_0366666d) and marker bytes
       (vtable +0x14 / +0x18, both called as (place, element), ret 8).
       If fewer than three candidates exist, fcn_03668535 refills from the
       club arrays (mode+0x481be0, stride 0x520; second array at
       mode+0x5fe320) with ordinal scores.
    5. fcn_036664b4 promotes the staged slots to the live holder fields
       (+0x8/+0xc ...), and the news readers fcn_0366e1bf/fcn_0366e23f
       compare the live holder against the globals 0x024fedbc/0x024fedc0.

The gap this module closes: the award is decided among a handful of
competition leaders, not among the players who actually performed. The cave
runs at the single choke point fcn_03669c92 (all five call sites - World
step, World slot2, World slot3, AFC, UEFA/CONMEBOL - go through it), before
vanilla reads the vector:

  * only the four player-award classes are touched (vtable 0x02101130 World,
    0x02101088 UEFA, 0x021010c0 CONMEBOL, 0x021010f8 AFC; the Coach set
    0x02101168 passes through untouched);
  * the user club record is resolved with the game's own
    fcn_03822835(*(mode+0xe4a528), *(mode+0xe4a52c)) - ecx = mode, ret 8,
    the same call fcn_03669c92 itself makes - and its squad is read from
    club+0xf8 ({i32 season, i32 id} pairs) with count (club+0x328 >> 9) & 0x7f,
    gated by club+0xb4 bit31 (the same flag vanilla checks);
  * each squad member not already a candidate is scored over the same match
    table with the same gates and the same rating field, gated by
    count >= MIN_MATCHES (vanilla's participation gate needs the match
    team keys and is not replicated for added candidates);
  * the merged vector is re-sorted with the game's own fcn_03667182 and
    vanilla fcn_03669c92 stages the top three exactly as it would have.

Calling conventions are the ones the call sites use: fcn_0381c0e5 cdecl no
args (returns an object whose +0x30 is the mode), fcn_03822835 / fcn_038278b0
ret 8 with ecx = mode, fcn_0329d8e5 / fcn_0329d810 ret 4 with ecx = match,
fcn_042f7303 ret 4 with ecx = vector (reallocates when full), fcn_03667182
ret 4, fcn_038a4af9 / fcn_03135cea / fcn_038ae451 cdecl.

Memory cave (verified zeroed in PES2017.exe, in the .trace run of zeros
between MatchRatings.lua's cave, which ends at 0x03fc9774, and the function
that starts at 0x03fc9da0):

  - CAVE  0x03fc9780 .. (data 0x58 bytes, then the code)
"""
import struct
import sys

CAVE = 0x03FC9780
DATA_SIZE = 0x58
CODE_OFF = 0x58

# fcn_03669c92 starts with: push ebp; mov ebp, esp; sub esp, 0x1c (55 89 E5 83 EC 1C).
# The module rewrites the first five bytes to `jmp cave` (e9 rel32); the cave
# replays those five bytes and jumps to 0x03669c98 (push esi), so vanilla runs
# with the original stack frame and the original two arguments
# ([esp+4] = std::vector*, [esp+8] = flag; this in ecx).
SITE = 0x03669C92
SITE_BYTES = bytes.fromhex("5589e583ec1c")
CALL_TARGET = 0x03669C98          # first instruction after the patched bytes
FCN_STAGER = 0x03669C92           # vanilla top-3 writer (ret 8, ecx = process)

# The award classes whose candidates the cave may widen (the vtable pointer
# stored at this+0 of the process object).
CLASS_WORLD = 0x02101130
CLASS_UEFA = 0x02101088
CLASS_CONMEBOL = 0x021010C0
CLASS_AFC = 0x021010F8

# Game functions the cave calls (see the module docstring for conventions).
FCN_MODE = 0x0381C0E5            # cdecl, returns object with +0x30 = mode
FCN_RESOLVE = 0x03822835         # ret 8, ecx = mode: (season, id) -> record
FCN_TODAY = 0x038AE451           # cdecl, fills the packed date at arg0
FCN_CONFIG = 0x038278B0          # ret 8, ecx = mode: (group, &key)
FCN_COMPETITION = 0x038A4AF9     # cdecl, match competition id -> 0 ok
FCN_DAYDIFF = 0x03135CEA         # cdecl, (a, b) -> days a - b
FCN_IN_MATCH = 0x0329D8E5        # ret 4, ecx = match: key -> did play
FCN_SLOT = 0x0329D810            # ret 4, ecx = match: key -> slot record
FCN_GROW = 0x042F7303            # ret 4, ecx = vector: grow to capacity
FCN_SORT = 0x03667182            # ret 4: descending sort by score

GLOBAL_FACTOR = 0x024FBBC        # float used when config 0xc < 4

# Offsets the code relies on (all verified against the exe).
MODE_CLUB_SEASON = 0xE4A528      # user club key: i16 season (low half of a dword)
MODE_CLUB_ID = 0xE4A52C          # user club key: i32 id
MODE_MATCHES = 0x6F154C          # season match table, stride 0x24c, 9000 entries
MATCH_STRIDE = 0x24C
MATCH_FLAGS = 0x4                # bit30 = entry in use
MATCH_DATE = 0x8                 # packed (u16, kind byte, byte): date + kind
KIND_BYTE = 0x0A                 # bits 16..23 of the date dword = competition kind
KIND_MIN, KIND_MAX = 8, 12       # league/cup kinds the step counts
SLOT_RATING = 0xC                # bits 7..13 = rating x10 (0..100)
CLUB_FLAG = 0xB4                 # bit31 marks the user club record
CLUB_SQUAD_N = 0x328             # >>9 & 0x7f = squad count
CLUB_SQUAD = 0xF8                # {i32 season, i32 id} pairs, stride 8
MAX_CANDIDATES = 0x40            # sanity bound of the incoming vector
MAX_ADDS = 0x1F                  # at most 31 squad members are added

# The settings, in the order they sit in the cave (CAVE + OFF_ENABLED upward).
SETTINGS = ("AWARDS", "MIN_MATCHES")
DEFAULTS = (True, 5)

# Data block, at CAVE + 0x00. The cave writes the scratch dwords itself;
# SeasonAwards.lua writes AWARDS and MIN_MATCHES before the site is patched.
OFF_VEC, OFF_THIS, OFF_MODE, OFF_CLUB, OFF_N = 0x00, 0x04, 0x08, 0x0C, 0x10
OFF_TODAY, OFF_KEY, OFF_PSEAS, OFF_PID, OFF_SUM = 0x14, 0x18, 0x1C, 0x20, 0x24
OFF_CNT, OFF_SCORE, OFF_FACT, OFF_HALF = 0x28, 0x2C, 0x30, 0x34
OFF_RDATE, OFF_ADDS, OFF_SIDX, OFF_MIDX, OFF_REC = 0x38, 0x3C, 0x40, 0x44, 0x48
OFF_ENABLED, OFF_MIN = 0x4C, 0x50

ASM = r"""
    cmp     dword [C_ENABLED], 0
    je      replay
    mov     eax, dword [esp + 4]
    mov     dword [C_VEC], eax
    mov     dword [C_THIS], ecx
    pushad
    pushfd
    ; --- the vector must look like the step built it ---
    mov     esi, dword [C_VEC]
    mov     eax, dword [esi]
    mov     edx, dword [esi + 4]
    cmp     edx, eax
    jb      restore
    sub     edx, eax
    test    edx, 0xf
    jne     restore
    shr     edx, 4
    cmp     edx, MAX_CANDIDATES
    ja      restore
    ; --- mode ---
    call    FCN_MODE
    mov     ebx, dword [eax + 0x30]
    mov     dword [C_MODE], ebx
    ; --- only the four player-award classes ---
    mov     eax, dword [C_THIS]
    mov     eax, dword [eax]
    cmp     eax, CLASS_WORLD
    je      class_ok
    cmp     eax, CLASS_UEFA
    je      class_ok
    cmp     eax, CLASS_CONMEBOL
    je      class_ok
    cmp     eax, CLASS_AFC
    je      class_ok
    jmp     restore
class_ok:
    ; --- user club record: fcn_03822835(season, id), ret 8, ecx = mode ---
    mov     eax, dword [ebx + MODE_CLUB_ID]
    push    eax
    push    dword [ebx + MODE_CLUB_SEASON]
    mov     ecx, ebx
    call    FCN_RESOLVE
    test    eax, eax
    je      restore
    mov     dword [C_CLUB], eax
    test    dword [eax + CLUB_FLAG], 0x80000000
    je      restore
    mov     edx, dword [eax + CLUB_SQUAD_N]
    shr     edx, 9
    and     edx, 0x7f
    test    edx, edx
    je      restore
    mov     dword [C_N], edx
    ; --- today ---
    lea     eax, [C_TODAY]
    push    eax
    call    FCN_TODAY
    add     esp, 4
    ; --- factor: config 0xc < 4 -> the global float, else 1.0 ---
    mov     dword [C_KEY], 0xc
    lea     eax, [C_KEY]
    push    eax
    push    0
    mov     ecx, ebx
    call    FCN_CONFIG
    mov     dword [C_FACT], 0x3f800000
    cmp     dword [C_KEY], 4
    jae     member0
    mov     eax, dword [GLOBAL_FACTOR]
    mov     dword [C_FACT], eax
member0:
    mov     dword [C_SIDX], 0
member:
    mov     eax, dword [C_SIDX]
    cmp     eax, dword [C_N]
    jae     finish
    cmp     dword [C_ADDS], MAX_ADDS
    jae     finish
    imul    eax, eax, 8
    add     eax, dword [C_CLUB]
    add     eax, CLUB_SQUAD
    mov     ecx, dword [eax]
    mov     edx, dword [eax + 4]
    test    edx, edx
    je      next_member
    mov     dword [C_PSEAS], ecx
    mov     dword [C_PSEAS + 4], edx
    mov     dword [C_PID], edx
    ; --- not already a candidate? ---
    mov     esi, dword [C_VEC]
    mov     esi, dword [esi]
    mov     ebx, dword [C_VEC]
    mov     ebx, dword [ebx + 4]
dedup:
    cmp     esi, ebx
    jae     scan0
    mov     eax, dword [C_PSEAS]
    cmp     word [esi], ax
    jne     dedup_next
    mov     eax, dword [C_PID]
    cmp     dword [esi + 4], eax
    je      next_member
dedup_next:
    add     esi, 16
    jmp     dedup
scan0:
    mov     dword [C_SUM], 0
    mov     dword [C_CNT], 0
    mov     dword [C_MIDX], 0
match:
    mov     eax, dword [C_MIDX]
    cmp     eax, 9000
    jae     score0
    imul    eax, eax, MATCH_STRIDE
    add     eax, dword [C_MODE]
    add     eax, MODE_MATCHES
    mov     dword [C_REC], eax
    test    dword [eax + MATCH_FLAGS], 0x40000000
    je      next_match
    movzx   ecx, word [eax + MATCH_FLAGS]
    push    ecx
    call    FCN_COMPETITION
    add     esp, 4
    test    eax, eax
    jne     next_match
    mov     eax, dword [C_REC]
    movzx   ecx, byte [eax + KIND_BYTE]
    cmp     ecx, KIND_MIN
    jb      next_match
    cmp     ecx, KIND_MAX
    ja      next_match
    ; --- packed date: today >= rec, (u16, u8, u8) lexicographic ---
    mov     edx, dword [eax + MATCH_DATE]
    mov     eax, dword [C_TODAY]
    mov     ecx, eax
    and     ecx, 0xffff
    mov     ebx, edx
    and     ebx, 0xffff
    cmp     cx, bx
    ja      date_ok
    jb      next_match
    mov     ecx, eax
    shr     ecx, 16
    mov     ebx, edx
    shr     ebx, 16
    cmp     cl, bl
    ja      date_ok
    jb      next_match
    cmp     ch, bh
    ja      date_ok
    jb      next_match
date_ok:
    mov     eax, dword [C_REC]
    mov     eax, dword [eax + MATCH_DATE]
    mov     dword [C_RDATE], eax
    lea     eax, [C_RDATE]
    push    eax
    lea     ecx, [C_TODAY]
    push    ecx
    call    FCN_DAYDIFF
    add     esp, 8
    cmp     eax, 0x16d
    jae     next_match
    ; --- did the member play? ---
    lea     eax, [C_PSEAS]
    push    eax
    mov     ecx, dword [C_REC]
    call    FCN_IN_MATCH
    test    al, al
    je      next_match
    lea     eax, [C_PSEAS]
    push    eax
    mov     ecx, dword [C_REC]
    call    FCN_SLOT
    test    eax, eax
    je      next_match
    mov     eax, dword [eax + SLOT_RATING]
    shr     eax, 7
    and     eax, 0x7f
    add     dword [C_SUM], eax
    inc     dword [C_CNT]
next_match:
    inc     dword [C_MIDX]
    jmp     match
score0:
    mov     eax, dword [C_CNT]
    cmp     eax, dword [C_MIN]
    jb      next_member
    ; --- score = ROUND(mean rating * factor), the vanilla formula ---
    cvtsi2ss xmm0, dword [C_SUM]
    cvtsi2ss xmm1, dword [C_CNT]
    divss   xmm0, xmm1
    addss   xmm0, dword [C_HALF]
    cvttss2si ecx, xmm0
    cvtsi2ss xmm0, ecx
    mulss   xmm0, dword [C_FACT]
    addss   xmm0, dword [C_HALF]
    cvttss2si eax, xmm0
    mov     dword [C_SCORE], eax
    ; --- append {season, player, score, -1} ---
    mov     esi, dword [C_VEC]
    mov     eax, dword [esi + 4]
    cmp     eax, dword [esi + 8]
    jb      write_elem
    mov     ecx, dword [esi]
    sub     eax, ecx
    sar     eax, 4
    inc     eax
    push    eax
    mov     ecx, esi
    call    FCN_GROW
    mov     esi, dword [C_VEC]
    mov     eax, dword [esi + 4]
write_elem:
    mov     ecx, dword [C_PSEAS]
    mov     dword [eax], ecx
    mov     edx, dword [C_PID]
    mov     dword [eax + 4], edx
    mov     edx, dword [C_SCORE]
    mov     dword [eax + 8], edx
    mov     dword [eax + 0xc], -1
    add     dword [esi + 4], 16
    inc     dword [C_ADDS]
next_member:
    inc     dword [C_SIDX]
    jmp     member
finish:
    cmp     dword [C_ADDS], 0
    je      restore
    push    dword [C_VEC]
    call    FCN_SORT
restore:
    popfd
    popad
replay:
    push    ebp
    mov     ebp, esp
    sub     esp, 0x1c
    jmp     CALL_TARGET
"""

# The assembled code, filled in by `awards_cave.py build` (do not edit by hand;
# SeasonAwards.lua ships the same bytes and test_awards.py compares all three).
CODE_HEX = (
    "833dcc97fc03000f847d0300008b442404a38097fc03890d8497fc03609c8b358097fc038b068b560439c20f825703000029c2f7c20f0000000f8549030000c1ea0483fa400f873d030000e8bd2885ff8b5830891d8897fc03a18497fc038b003d30111002741a3d8810100274133dc0101002740c3df81010027405e9070300008b832ca5e40050ffb328a5e40089d9e8c88f85ff85c00f84eb020000a38c97fc03f780b4000000000000800f84d60200008b9028030000c1ea0983e27f85d20f84c202000089159097fc038d059497fc0350e8a14b8eff83c404c7059897fc030c0000008d059897fc03506a0089d9e8e3df85ffc705b097fc030000803f833d9897fc0304730aa1bcfb2400a3b097fc03c705c097fc0300000000a1c097fc033b059097fc030f8347020000833dbc97fc031f0f833a0200006bc00803058c97fc0305f80000008b088b500485d20f8414020000890d9c97fc038915a097fc038915a097fc038b358097fc038b368b1d8097fc038b5b0439de731da19c97fc03663906750ea1a097fc033946040f84d501000083c610ebdfc705a497fc0300000000c705a897fc0300000000c705c497fc0300000000a1c497fc033d282300000f830201000069c04c02000003058897fc03054c156f00a3c897fc03f74004000000400f84d40000000fb7480451e82db18dff83c40485c00f85bf000000a1c897fc030fb6480a83f9080f82ad00000083f90c0f87a40000008b5008a19497fc0389c181e1ffff000089d381e3ffff00006639d9771c0f828100000089c1c1e91089d3c1eb1038d97708727138fd7702726ba1c897fc038b4008a3b897fc038d05b897fc03508d0d9497fc0351e89fc216ff83c4083d6d01000073418d059c97fc03508b0dc897fc03e87e3e2dff84c0742b8d059c97fc03508b0dc897fc03e8933d2dff85c074158b400cc1e80783e07f0105a497fc03ff05a897fc03ff05c497fc03e9eefeffffa1a897fc033b05d097fc030f828f000000f30f2a05a497fc03f30f2a0da897fc03f30f5ec1f30f5805b497fc03f30f2cc8f30f2ac1f30f5905b097fc03f30f5805b497fc03f30f2cc0a3ac97fc038b358097fc038b46043b460872198b0e29c8c1f804405089f1e8f6d732008b358097fc038b46048b0d9c97fc0389088b15a097fc038950048b15ac97fc03895008c7400cffffffff83460410ff05bc97fc03ff05c097fc03e9a8fdffff833dbc97fc0300740bff358097fc03e822d669ff9d615589e583ec1ce92b016aff"
)


def _labels():
    return {
        "C_VEC": CAVE + OFF_VEC,
        "C_THIS": CAVE + OFF_THIS,
        "C_MODE": CAVE + OFF_MODE,
        "C_CLUB": CAVE + OFF_CLUB,
        "C_N": CAVE + OFF_N,
        "C_TODAY": CAVE + OFF_TODAY,
        "C_KEY": CAVE + OFF_KEY,
        "C_PSEAS": CAVE + OFF_PSEAS,
        "C_PID": CAVE + OFF_PID,
        "C_SUM": CAVE + OFF_SUM,
        "C_CNT": CAVE + OFF_CNT,
        "C_SCORE": CAVE + OFF_SCORE,
        "C_FACT": CAVE + OFF_FACT,
        "C_HALF": CAVE + OFF_HALF,
        "C_RDATE": CAVE + OFF_RDATE,
        "C_ADDS": CAVE + OFF_ADDS,
        "C_SIDX": CAVE + OFF_SIDX,
        "C_MIDX": CAVE + OFF_MIDX,
        "C_REC": CAVE + OFF_REC,
        "C_ENABLED": CAVE + OFF_ENABLED,
        "C_MIN": CAVE + OFF_MIN,
        "FCN_MODE": FCN_MODE,
        "FCN_RESOLVE": FCN_RESOLVE,
        "FCN_TODAY": FCN_TODAY,
        "FCN_CONFIG": FCN_CONFIG,
        "FCN_COMPETITION": FCN_COMPETITION,
        "FCN_DAYDIFF": FCN_DAYDIFF,
        "FCN_IN_MATCH": FCN_IN_MATCH,
        "FCN_SLOT": FCN_SLOT,
        "FCN_GROW": FCN_GROW,
        "FCN_SORT": FCN_SORT,
        "CALL_TARGET": CALL_TARGET,
        "GLOBAL_FACTOR": GLOBAL_FACTOR,
        "CLASS_WORLD": CLASS_WORLD,
        "CLASS_UEFA": CLASS_UEFA,
        "CLASS_CONMEBOL": CLASS_CONMEBOL,
        "CLASS_AFC": CLASS_AFC,
        "MODE_CLUB_SEASON": MODE_CLUB_SEASON,
        "MODE_CLUB_ID": MODE_CLUB_ID,
        "MODE_MATCHES": MODE_MATCHES,
        "MATCH_STRIDE": MATCH_STRIDE,
        "MATCH_FLAGS": MATCH_FLAGS,
        "MATCH_DATE": MATCH_DATE,
        "KIND_BYTE": KIND_BYTE,
        "KIND_MIN": KIND_MIN,
        "KIND_MAX": KIND_MAX,
        "SLOT_RATING": SLOT_RATING,
        "CLUB_FLAG": CLUB_FLAG,
        "CLUB_SQUAD_N": CLUB_SQUAD_N,
        "CLUB_SQUAD": CLUB_SQUAD,
        "MAX_CANDIDATES": MAX_CANDIDATES,
        "MAX_ADDS": MAX_ADDS,
    }


def code_size():
    return len(bytes.fromhex(CODE_HEX)) if CODE_HEX else 0


def cave_end():
    return CAVE + DATA_SIZE + code_size()


def assemble():
    """The cave code as bytes, from ASM."""
    import re
    from keystone import Ks, KS_ARCH_X86, KS_MODE_32
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    labels = _labels()
    src = "\n".join(line.split(";")[0] for line in ASM.splitlines())
    # longer names first so MAX_ADDS does not swallow MAX_ADD-suffix prefixes
    for name in sorted(labels, key=len, reverse=True):
        src = src.replace(name, hex(labels[name]))
    src = re.sub(r"\b(dword|word|byte)\s+\[", r"\1 ptr [", src)
    code, _ = ks.asm(src, addr=CAVE + CODE_OFF)
    if code is None:
        raise SystemExit("keystone could not assemble the cave:\n" + src)
    return bytes(code)


def config_image(cfg=None):
    """The 0x58-byte data block: scratch dwords the cave fills in, then the settings."""
    cfg = DEFAULTS if cfg is None else tuple(cfg)
    if len(cfg) != len(SETTINGS):
        raise SystemExit("config needs %d values" % len(SETTINGS))
    block = bytearray(DATA_SIZE)
    struct.pack_into("<f", block, OFF_HALF, 0.5)
    awards, min_matches = cfg
    struct.pack_into("<I", block, OFF_ENABLED, 1 if awards else 0)
    struct.pack_into("<I", block, OFF_MIN, int(min_matches))
    return bytes(block)


def build_image(cfg=None):
    return config_image(cfg) + bytes.fromhex(CODE_HEX)


def patched_site(site=SITE, site_bytes=SITE_BYTES):
    """The five bytes the module writes at fcn_03669c92: jmp cave."""
    rel = (CAVE + CODE_OFF) - (site + 5)
    return b"\xe9" + struct.pack("<i", rel)


def reference_score(rating_sum, count, factor=1.0):
    """The cave's score for one candidate, in Python (the test compares against it)."""
    ratio = int(rating_sum / count + 0.5)
    return int(ratio * factor + 0.5)


def reference_passes(count, min_matches):
    """True when an added candidate has enough appearances (the cave's gate)."""
    return count >= min_matches


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "info"
    if cmd == "info":
        print("CAVE      0x%08x  data 0x%x + code %d bytes -> 0x%08x"
              % (CAVE, DATA_SIZE, code_size(), cave_end()))
        print("SITE      0x%08x  %s" % (SITE, SITE_BYTES.hex()))
        print("patched   %s" % patched_site().hex())
        print("CODE_HEX  %s" % (CODE_HEX[:64] + ("..." if len(CODE_HEX) > 64 else "")))
        return 0
    if cmd == "build":
        got = assemble().hex()
        if not CODE_HEX:
            print(got)
            return 0
        if got == CODE_HEX:
            print("ok: %d bytes of cave code match CODE_HEX" % (len(got) // 2))
            return 0
        print("MISMATCH")
        print("got  %s" % got)
        print("want %s" % CODE_HEX)
        return 1
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
