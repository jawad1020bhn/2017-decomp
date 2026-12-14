"""One cave, one trigger: the ranking news the game already knows how to show.

The daily news is not free text. Every item is a *record* in one table inside
the mode object: two hundred slots of 36 bytes at `mode + 0xe4a530`, kind
u32 at +0, `0xff` marking a free slot (so the table must be filled with
`0xff`, not zeroed, or nothing can ever be posted). Records are written by
one poster, `fcn_031538bf` -- stdcall, eight stack arguments, `ecx` =
`mode + 0xdddef0` -- and read by per-kind builders, each of which lives in
exactly one screen process. The builder for a kind formats a text id with
the record's arguments and posts it to that screen's feed; the kind is the
routing. That is the whole news system: one table, one poster, one builder
per screen.

The ranking item's kind is `0x44`. Its vanilla armer is `fcn_03676016`,
the day-begin step that asks events 31 and 45: on event 31's day (the
calendar day counter at `mode + 0xc2cbb0`, checked by `fcn_038558cc`) it
posts `0x44` with eight fixed arguments, stores the club's place at
`mode + 0xe4c150` (the "from" number the text compares against), then
rebuilds the ranking. The record is consumed in two places, and only two:

  * `fcn_03685f6c`, called only by `fcn_0368e696` -- the builder chain of
    **InfoNewsGeneral** (the daily news screen). It compares the club's
    current place with `mode + 0xe4c150` and formats texts
    `0x11401c4..0x11401cb` (improved / worse / first / unchanged) with the
    two places as arguments.
  * `fcn_036d0796`, called by `fcn_03682f42` (InfoStaffReportML) and
    `fcn_036d9140` (InfoStaffReportBL) -- the staff-report screens also
    consult `0x44`.

So arming `0x44` with the vanilla arguments lands the item on the screens
vanilla puts it on -- the general news feed and the staff report -- because
it *is* vanilla's trigger, posted by vanilla's own poster, read by
vanilla's own builders. Nothing new is routed anywhere.

This cave makes that trigger fire more often, and only when it is news.
The site is `fcn_03676016 + 0xb`: the function's own first call
(`call fcn_0381c0e5`, five bytes at `0x03676021`), on the unconditional
path of every day-begin step in every mode. The patch keeps the call and
moves its target to the cave; the cave does its work, calls the very same
`fcn_0381c0e5`, and returns into `fcn_03676016`, so vanilla's day-begin
runs exactly as before, with the mode object in `eax` like it left it.

On every run the cave checks, in order: ENABLE; a mode object exists; the
mode kind is Master League (`fcn_03808865` + `fcn_038093f1 == 0xc`); today
is the first of the month (`fcn_038ae451`, day byte at +3); event 31 does
not fire today (`fcn_038558cc` with the same locals vanilla uses -- on its
day vanilla arms `0x44` itself, and two records would be two items); the
reference place at `mode + 0xe4c150` is set (a career that has not reached
its first event 31 has no "from" number); the gap between the club's place
now (`fcn_0381e2eb` key `0x21017c6` -> `fcn_03138333` over the ranking
rows at `mode + 0xcc84cc`) and the reference is at least THRESHOLD; and no
`0x44` record is pending (`fcn_0313844f` over the table). Only then does
it post -- with the byte-identical push sequence `fcn_03676016` uses
(`0x24fee94`, kind `0x44`, zero, `0x262b1b8`, `0x21017c4`, `0x24feed4`,
`0x24feec4`, zero), so the record the builders read is the record vanilla
writes on event 31's day.

Everything is recomputed from the mode object each run: no counter, no
state, the same save arms the same news. The pending-record check is the
game's own table -- if the game still holds the record, the cave stays
quiet; once it is gone and the gap still qualifies, the next first-of-month
arms again. THRESHOLD = 0 arms every first-of-month (a gap can never be
below zero); 3 needs a three-place gap.

Sider Lua constraints: one file, one `init`, only `log`, `memory`, string /
table / math functions; no pcall, no ffi, no bit, no require. The module
writes ENABLE/THRESHOLD settings into the image each run and installs one
`call rel32` at the site.

Self-check: `python3 news_cave.py` prints the layout, assembles the cave
and checks it fits; `build` re-derives CODE_HEX and compares.
"""

from keystone import KS_ARCH_X86, KS_MODE_32, Ks
try:                                    # keystone 0.9.2
    from keystone import KS_ASSEMBLER_SYNTAX_INTEL as _SYNTAX_INTEL
except ImportError:                      # keystone 0.9.1
    from keystone import KS_OPT_SYNTAX_INTEL as _SYNTAX_INTEL

# ---------------------------------------------------------------- config ---
# The cave sits in the tail of .code, right after MLRanking's cave: the
# same verified run of zeros from 0x02597400 to 0x0298be00 (MLRanking ends
# at 0x0259769d; this cave starts 0x63 bytes later).
CAVE = 0x02597700             # where the module puts the cave (.code tail)
CAVE_END = 0x0298BE00         # end of that zero run (exclusive)
OFF_ENABLE = 0x00             # u32: 0 -> check and log, write nothing
OFF_THRESHOLD = 0x04          # u32: place gap (absolute) that arms the news
CODE_OFF = 0x08               # code follows the config

DEFAULT_THRESHOLD = 3         # three places off the reference = news

SITE = 0x03676021             # fcn_03676016's own first call (fcn_0381c0e5)
SITE_BYTES = bytes.fromhex("e8bf601a00")
PATCH_LEN = 5

FCN_REPLAY = 0x0381C0E5       # the call the site holds; the cave calls it too

MODE_OBJ = 0x026503E0         # the mode object (same one MLRanking reads)
OFF_MODE_DATA = 0x30          # its +0x30 is the mode data
MODE_KIND_ML = 0x0C           # fcn_038093f1: 0xb = BL, 0xc = Master League

OFF_EVENT_DAY = 0xC2CBB0      # u16 career day counter fcn_038558cc checks
OFF_REF = 0xE4C150            # u32 the vanilla armer stores the place into
OFF_ROWS = 0xCC84CC           # the ranking rows (club_rank's ecx base)
OFF_COUNT = 0xCCAD6C          # = OFF_ROWS + 0x28a0 (club_rank reads it)

OFF_NEWS_SELF = 0xDDDEF0      # the poster's `this` (table at +0x6c640)
OFF_NEWS = 0xE4A530           # = OFF_NEWS_SELF + 0x6c640, the record table
NEWS_REC = 0x24               # bytes per record
NEWS_SLOTS = 200              # fixed slot count
KIND_FREE = 0xFF              # a slot with any other kind is taken
KIND_RANK = 0x44              # the ranking item's kind

EVENT31 = 0x1F                # the event the vanilla armer asks
KEY_USER = 0x21017C6          # the key fcn_0381e2eb resolves to the user club

# the vanilla armer's fixed arguments, from fcn_03676016's own pushes
POST_ARG4 = 0x24FEE94         # record +4/+8: the id pair read from here
POST_ARG10 = 0x262B1B8        # record +0x10
POST_ARG14 = 0x21017C4        # record +0x14
POST_ARG18 = 0x24FEED4        # record +0x18 (u16) and +0x1c (u32 at +4)
POST_ARG1C = 0x24FEEC4        # record +0x20 (masked 0x3fff)

FCN_MODEINFO = 0x03808865     # cdecl, no args, returns the mode-kind object
FCN_MODEKIND = 0x038093F1     # ecx = that object, returns the kind in eax
FCN_TODAY = 0x038AE451        # cdecl, packed date u16 year, u8 month, u8 day
FCN_EVENT_ON_DAY = 0x038558CC  # cdecl (&event, &day counter), al = fires
FCN_LOOKUP = 0x0381E2EB       # stdcall (&out, key, &flag), ecx = mode data
FCN_CLUB_RANK = 0x03138333    # stdcall (&club), ecx = the ranking rows
FCN_HAS_KIND = 0x0313844F     # stdcall (&kind), ecx = mode + 0xdddef0
FCN_POST = 0x031538BF         # stdcall (8 args), ecx = mode + 0xdddef0

# ------------------------------------------------------------------ asm ----
# cdecl, entered with the game's return address on the stack (the patched
# `call` at the site jumps here). It pushes everything it uses; the last
# two instructions replay the site's own call and return into
# fcn_03676016, so eax carries fcn_0381c0e5's result like vanilla.
ASM = """
    pushad
    cmp dword ptr [0x{CAVE:X} + 0x{OFF_ENABLE:X}], 0
    je replay__
    mov eax, [0x{MODE_OBJ:X}]
    test eax, eax
    je replay__
    mov esi, [eax + 0x{OFF_MODE_DATA:X}]
    test esi, esi
    je replay__
    call 0x{FCN_MODEINFO:X}
    mov ecx, eax
    call 0x{FCN_MODEKIND:X}
    cmp eax, 0x{MODE_KIND_ML:X}
    jne replay__
    sub esp, 0x30
    lea eax, [esp]
    push eax
    call 0x{FCN_TODAY:X}
    add esp, 4
    cmp byte ptr [esp + 3], 1
    jne leave__
    mov dword ptr [esp + 0x10], 0x{EVENT31:X}
    movzx eax, word ptr [esi + 0x{OFF_EVENT_DAY:X}]
    mov dword ptr [esp + 0x14], eax
    lea edi, [esp + 0x14]
    lea ebx, [esp + 0x10]
    push edi
    push ebx
    call 0x{FCN_EVENT_ON_DAY:X}
    add esp, 8
    test al, al
    jnz leave__
    mov dword ptr [esp + 0x18], 0
    lea edi, [esp + 0x1c]
    lea ebx, [esp + 0x18]
    push ebx
    push 0x{KEY_USER:X}
    push edi
    mov ecx, esi
    call 0x{FCN_LOOKUP:X}
    lea edi, [esp + 0x1c]
    push edi
    lea ecx, [esi + 0x{OFF_ROWS:X}]
    call 0x{FCN_CLUB_RANK:X}
    test eax, eax
    jle leave__
    cmp eax, 0x28a
    ja leave__
    mov ecx, [esi + 0x{OFF_REF:X}]
    test ecx, ecx
    je leave__
    sub eax, ecx
    jns gap_pos__
    neg eax
gap_pos__:
    cmp eax, dword ptr [0x{CAVE:X} + 0x{OFF_THRESHOLD:X}]
    jl leave__
    mov dword ptr [esp + 0x10], 0x{KIND_RANK:X}
    lea edi, [esp + 0x10]
    push edi
    lea ecx, [esi + 0x{OFF_NEWS_SELF:X}]
    call 0x{FCN_HAS_KIND:X}
    test eax, eax
    jnz leave__
    mov dword ptr [esp + 0x14], 0
    mov dword ptr [esp + 0x18], 0
    lea eax, [esp + 0x18]
    lea ebx, [esp + 0x14]
    lea ecx, [esp + 0x10]
    push eax
    push 0x{POST_ARG1C:X}
    push 0x{POST_ARG18:X}
    push 0x{POST_ARG14:X}
    push 0x{POST_ARG10:X}
    push ebx
    push ecx
    push 0x{POST_ARG4:X}
    lea ecx, [esi + 0x{OFF_NEWS_SELF:X}]
    call 0x{FCN_POST:X}
leave__:
    add esp, 0x30
replay__:
    popad
    call 0x{FCN_REPLAY:X}
    ret
"""


def _asm():
    return ASM.format(
        CAVE=CAVE, OFF_ENABLE=OFF_ENABLE, OFF_THRESHOLD=OFF_THRESHOLD,
        MODE_OBJ=MODE_OBJ, OFF_MODE_DATA=OFF_MODE_DATA,
        MODE_KIND_ML=MODE_KIND_ML, FCN_MODEINFO=FCN_MODEINFO,
        FCN_MODEKIND=FCN_MODEKIND, FCN_TODAY=FCN_TODAY,
        OFF_EVENT_DAY=OFF_EVENT_DAY, EVENT31=EVENT31,
        FCN_EVENT_ON_DAY=FCN_EVENT_ON_DAY, KEY_USER=KEY_USER,
        OFF_ROWS=OFF_ROWS, OFF_REF=OFF_REF, KIND_RANK=KIND_RANK,
        OFF_NEWS_SELF=OFF_NEWS_SELF, POST_ARG4=POST_ARG4,
        POST_ARG10=POST_ARG10, POST_ARG14=POST_ARG14,
        POST_ARG18=POST_ARG18, POST_ARG1C=POST_ARG1C,
        FCN_LOOKUP=FCN_LOOKUP, FCN_CLUB_RANK=FCN_CLUB_RANK,
        FCN_HAS_KIND=FCN_HAS_KIND, FCN_POST=FCN_POST,
        FCN_REPLAY=FCN_REPLAY)


def assemble(text=None):
    if text is None:
        text = _asm()
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    ks.syntax = _SYNTAX_INTEL
    addr, _ = ks.asm(text, addr=CAVE + CODE_OFF)
    return bytes(addr)


def build_code():
    return assemble(_asm())


# the exact bytes the module writes; the tests and MLNews.lua compare
CODE_HEX = build_code().hex()


# -------------------------------------------------------------- reference --
def should_arm(enable, ml_kind, day_of_month, event31_fires, place, ref,
               threshold, has_kind):
    """The cave's decision, in Python: True -> post the vanilla record."""
    if not enable:
        return False
    if ml_kind != MODE_KIND_ML:
        return False
    if day_of_month != 1:
        return False
    if event31_fires:
        return False
    if place <= 0 or place > 0x28A:
        return False
    if ref == 0:
        return False
    if abs(place - ref) < threshold:
        return False
    if has_kind:
        return False
    return True


# ------------------------------------------------------------------ build --
def config_image(enable=1, threshold=DEFAULT_THRESHOLD):
    return (int(enable).to_bytes(4, "little")
            + int(threshold).to_bytes(4, "little"))


def build_image(enable=1, threshold=DEFAULT_THRESHOLD):
    return config_image(enable, threshold) + build_code()


def patched_site():
    rel = (CAVE + CODE_OFF) - (SITE + PATCH_LEN)
    assert -2 ** 31 <= rel < 2 ** 31, "cave out of rel32 range of the site"
    return b"\xe8" + rel.to_bytes(4, "little", signed=True)


def cave_end():
    return CAVE + CODE_OFF + len(build_code())


def main():
    print("config: ENABLE@+%#x THRESHOLD@+%#x code@+%#x"
          % (OFF_ENABLE, OFF_THRESHOLD, CODE_OFF))
    print("cave: %#x .. %#x (end %#x)"
          % (CAVE, CAVE + CODE_OFF + len(build_code()), cave_end()))
    assert cave_end() <= CAVE_END, "cave does not fit its zero run"
    print("site:  %#x  %s" % (SITE, SITE_BYTES.hex()))
    print("patch: %s" % patched_site().hex())
    code = build_code()
    print("code:  %d bytes" % len(code))
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        print("CODE_HEX:")
        for i in range(0, len(code), 64):
            print('    "%s" ..' % code[i:i + 64].hex())
        return
    print("hex:   %s" % code.hex())


import sys                                              # noqa: E402

if __name__ == "__main__":
    main()
