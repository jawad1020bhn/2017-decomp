# PES2017.exe 1.05 ("v5") decompiled

Static decompilation of the exe in `PES2017v5.zip.001`-`.003` (110,141,440 bytes,
sha256 `910993c9…6344`, 32-bit Windows). The version string in the file is `1.05.00`,
so "v5" is game version **1.05**; the stock exe of `pes.7z.001`-`.005` is **1.04**
(sha256 `44b0caaa…954f`, [../pes database/exe/README.md](<../pes database/exe/README.md>)).

The two builds are the same protected exe with a handful of changed bytes (below), so
this run used the same pipeline, tools and addresses as the 1.04 work: every address,
function start and working name there points at the same place here.

## Extract the exe

```
pip install py7zz    # once
python3 -c 'import py7zz, os; py7zz.SevenZipFile("PES2017v5.zip.001").extractall(os.path.expanduser("~/pes-work/v5"))'
```

## Look something up

`find.py` reads `PES_EXE_OUTPUT` instead of `../output` (from the repository root):

```
PES_EXE_OUTPUT="new pes 2017 v5 exe/output" python3 "pes database/exe/tools/find.py" show 0x035f445b
PES_EXE_OUTPUT="new pes 2017 v5 exe/output" python3 "pes database/exe/tools/find.py" string editSaveData
PES_EXE_OUTPUT="new pes 2017 v5 exe/output" python3 "pes database/exe/tools/find.py" grep '0.39375'
```

Working names (`pes database/exe/names.tsv`) work with `show <name>` — the addresses
are the same in both builds.

## What is in `output/`

The same files as the 1.04 output, produced by the same tools:

| file | content |
|---|---|
| `c/02a.c.xz` … `c/047.c.xz` | the C of every function, one file per 1 MB of code; 105,232 functions, 4,970,477 lines |
| `functions.tsv.xz` | 200,750 code starts: address, shape, size, blocks, call sites, data pointers, callees, lines of C, status, hint |
| `calls.tsv.xz` | 329,559 caller → callee pairs (direct calls) |
| `string_refs.tsv.xz`, `import_refs.tsv.xz` | 43,510 function → string, 10,426 function → import references |
| `strings.tsv.xz` | 151,820 strings of `.xtls` and `.code` |
| `sections.tsv`, `imports.tsv`, `exports.tsv` | 14 sections, 682 imports, 41 exports |
| `evidence.tsv` | the REA Evidence ids: 3 inventory commands, 111 decompile batches + the second look |
| `classes.tsv.xz` | 9,814 function tables of 6,932 classes (`tools/rtti.py`) |
| `edit_fields.tsv` | the 149 fields of a player, team and manager record (`tools/fields.py`) |

Result of the run: 110,579 starts of shape `function` — 105,232 with C (the 1.04 run:
105,225; the 7 more are functions the decompiler answered here and timed out on there),
3,905 inside another function, 909 not analysed, 517 not decompiled, 16 skipped over
45 s or the memory ceiling. The self-check (`tools/check.py`) passed all five checks.

## How 1.05 differs from 1.04

Byte-for-byte, the files differ only in:

| section | bytes changed | what |
|---|---|---|
| `.trace` (live code) | 9 of 31,130,112 | immediate operands in 2 functions: year constants `2024/2025` (`0x7e8/0x7e9`) → `2016/2017` (`0x7e0/0x7e1`) |
| `.xtls` (read-only data) | 16 of 6,039,040 | version string `1.04.00` → `1.05.00`, and four tuning constants: double `0.4` → `0.39375`, double `1.1` → `1.3`, float `32` → `28`, float `2.56` → `5.3e-10` (at `0x01f339c0`, no reader in the C) |
| `.code` (writable data) | 2 of 5,389,312 | one u32 `3` → `0x9da0` at `0x024aea10` |
| `.edata` (exports, resources) | 339,956 of 380,416, file 38,400 bytes shorter | rewritten; not code, not read by this pipeline |

Everything else — `.srdata`, `.sdata`, `.text`, `.idata`, `.xcode`, `.data1`, `.reloc`,
`.link`, `.xtext`, `.data` — is identical, and so is the set of 200,750 function starts.

The C of 347 functions differs from the 1.04 output:

- **140 differ because of the new constants**: 114 read the `0.4 → 0.39375` double,
  31 the `1.1 → 1.3` double, 2 the `32 → 28` float, 2 the year constants
  (`fcn_035f445b`, `fcn_036651d4` — the only functions whose code bytes changed).
- **207 differ only because Rizin's analysis varies between runs.** Their bytes are
  identical in both files; re-decompiling them from the 1.04 exe again in a fresh
  session produces different text a third time (e.g. `fcn_02b93f89`), so the difference
  is the tool, not the exe. 138 of the 207 sit in one region, `0x02b90000`-`0x02bc0000`.

No function lost its C.

## Rebuild

```
bash rea-setup.sh      # repository root, once per session (REA, game files, Rizin)
PES_EXE_EXE="$HOME/pes-work/v5/PES2017.exe" \
PES_EXE_WORK="$HOME/pes-work/out-v5" \
PES_EXE_OUTPUT="$PWD/new pes 2017 v5 exe/output" \
  bash "pes database/exe/tools/run.sh"     # about 40 minutes on 2 cores
```

`run.sh` takes the exe, the work folder and the output folder from the environment
(defaults: the 1.04 exe, `~/pes-work/out`, `../output`). Each exe needs its own work
folder: finished batches of one build are not valid for another. The raw answers of
Rizin stay in `~/pes-work/out-v5` (outside the repository).

## Not done

Same limits as the 1.04 work: virtual calls are not resolved, the encrypted `.data`
section and anything the game unpacks at run time are not read, and most functions have
no working name. The sider modules of `pes database/exe/sider/` were tested against
1.05 — all 12 still install, MLYear refuses safely (stock year 2024 → 2016), and
test_money's June model mismatches 0.39375; see `COMPATIBILITY.md` next to this file
for the full study, fix list and improvement list.
