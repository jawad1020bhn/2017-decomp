#!/usr/bin/env python3
"""Self-check & round-trip verification suite for RealGameplay.cpk & pes17_gameplay_tool.py."""

import math
import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
BASE_CPK = os.path.join(REPO, "pes database", "Realistic Gameplay Update.cpk")
BUILT_CPK = os.path.join(HERE, "RealGameplay.cpk")

sys.path.insert(0, HERE)
import pes17_gameplay_tool as tool  # noqa: E402


def test_built_cpk_integrity():
    assert os.path.isfile(BUILT_CPK), f"Missing {BUILT_CPK}"
    rep = tool.verify_cpk(BUILT_CPK)
    assert rep["errors"] == [], f"Verification errors: {rep['errors']}"
    assert rep["junk"] == [], f"Junk entries left in CPK: {rep['junk']}"
    assert rep["sorted"] == 1
    assert rep["align"] == 512
    assert rep["json_fail"] == 0
    assert rep["json_ok"] == 35, f"Expected 35 valid JSON files, got {rep['json_ok']}"
    assert rep["wesys_ok"] >= 3
    assert rep["files"] == 425, f"Expected 425 files (427 minus 2 junk), got {rep['files']}"

    hdr, entries = tool.read_cpk(BUILT_CPK)
    assert hdr["CpkMode"] == 1
    assert hdr["ContentOffset"] == 2048
    assert hdr["TocOffset"] % 512 == 0
    keys = [(e.dir_name.encode("ascii", "replace"), e.file_name.encode("ascii", "replace")) for e in entries]
    assert keys == sorted(keys), "TOC not strictly ASCII sorted!"
    print("[PASS] test_built_cpk_integrity")


def test_ball_and_centering_sync_and_active_keys():
    _, entries = tool.read_cpk(BUILT_CPK)
    emap = {e.path: e for e in entries}

    # ball.json active keys (including frictionBoundRate — not the commented-out line!)
    ball_json = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ball/ball.json"]).decode("utf-8"))
    for k, expected in tool.PRESETS["fl27"]["ball_json"].items():
        assert abs(ball_json[k] - expected) < 1e-4, f"ball.json[{k}]={ball_json[k]} != {expected}"

    # centering.json synced with constant_player.bin::centering.o
    cent_json = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ai/player/offence/centering.json"]).decode("utf-8"))
    _, cp_dec = tool.unpack_wesys(emap["common/match/constant/constant_player.bin"].raw_bytes)
    cp_secs = tool.parse_const_sections(cp_dec)
    doff, _ = cp_secs["centering.o"]
    for idx, k in enumerate(("centeringCurveBase", "centeringCurveAdjustMax", "centeringMaxSpeedHigh", "centeringMaxSpeedLow")):
        bin_val = struct.unpack_from("<f", cp_dec, doff + 0x28 + idx * 4)[0]
        assert abs(cent_json[k] - bin_val) < 1e-4, f"Mismatch {k}: json={cent_json[k]} bin={bin_val}"

    # cpuLevel.json
    cpu = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ai/cpuLevel.json"]).decode("utf-8"))
    assert cpu["is_cheat"] == 0
    assert cpu["dfPassCourseCut"] == [0, 0, 1, 1, 1, 1]
    assert cpu["bpDribbleMatchUp"] == [0, 0, 1, 1, 1, 1]
    assert cpu["dfSlidingTackle"] == [0, 1, 1, 1, 1, 1]

    # Repaired community JSONs
    press = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ai/player/defence/press.json"]).decode("utf-8"))
    assert press["delayType"] == 0
    foul = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ai/player/offence/foul.json"]).decode("utf-8"))
    assert isinstance(foul["foulRate"], (int, float))
    print("[PASS] test_ball_and_centering_sync_and_active_keys")


def test_constant_bin_pointers_and_finiteness():
    _, base_entries = tool.read_cpk(BASE_CPK)
    _, new_entries = tool.read_cpk(BUILT_CPK)
    bmap = {e.path: e for e in base_entries}
    nmap = {e.path: e for e in new_entries}

    # ball.o pointer table must remain byte-for-byte identical
    ball_ptrs = (0x014, 0x018, 0x028, 0x038, 0x040, 0x080, 0x084, 0x088, 0x08C, 0x0A4, 0x0D8)
    _, bm_dec = tool.unpack_wesys(bmap["common/match/constant/constant_match.bin"].raw_bytes)
    _, nm_dec = tool.unpack_wesys(nmap["common/match/constant/constant_match.bin"].raw_bytes)
    bsecs = tool.parse_const_sections(bm_dec)
    nsecs = tool.parse_const_sections(nm_dec)
    assert set(bsecs) == set(nsecs)
    bo, blen = bsecs["ball.o"]
    no, nlen = nsecs["ball.o"]
    assert blen == nlen
    for po in ball_ptrs:
        assert bm_dec[bo + po : bo + po + 4] == nm_dec[no + po : no + po + 4], f"ball.o ptr +{po:#x} corrupted!"

    # Verify all edited float32 slots are finite and match preset
    for off, expected in tool.PRESETS["fl27"]["const_match_ball"].items():
        got = struct.unpack_from("<f", nm_dec, no + off)[0]
        assert math.isfinite(got) and abs(got - expected) < 1e-4, f"ball.o+{off:#x}: {got} != {expected}"

    # Verify constant_player.bin & constant_team.bin section tables intact
    for p in ("common/match/constant/constant_player.bin", "common/match/constant/constant_team.bin"):
        _, bdec = tool.unpack_wesys(bmap[p].raw_bytes)
        _, ndec = tool.unpack_wesys(nmap[p].raw_bytes)
        assert len(bdec) == len(ndec)
        assert tool.parse_const_sections(bdec) == tool.parse_const_sections(ndec)
    print("[PASS] test_constant_bin_pointers_and_finiteness")


def test_all_presets_and_livecpk_export():
    with tempfile.TemporaryDirectory() as tmp:
        for preset in sorted(tool.PRESETS):
            out_cpk = os.path.join(tmp, f"RealGameplay_{preset}.cpk")
            live_dir = os.path.join(tmp, f"live_{preset}")
            rc = tool.main(["build", "--base", BASE_CPK, "--out", out_cpk, "--preset", preset, "--livecpk", live_dir])
            assert rc == 0
            rep = tool.verify_cpk(out_cpk)
            assert rep["errors"] == [] and rep["junk"] == [] and rep["json_fail"] == 0
            assert os.path.isfile(os.path.join(live_dir, "common", "match", "ball", "ball.json"))
            assert os.path.isfile(os.path.join(live_dir, "common", "match", "constant", "constant_player.bin"))
            diffs = tool.diff_cpks(BASE_CPK, out_cpk)
            assert len(diffs) > 20
    print("[PASS] test_all_presets_and_livecpk_export")


def test_v2_behavior_trees_and_team_ai():
    _, entries = tool.read_cpk(BUILT_CPK)
    emap = {e.path: e for e in entries}

    # selector_match.bin::CoachAttackLevelChange.o Shape8 DEFENSIVE -> BALANCE
    _, sm_dec = tool.unpack_wesys(tool.entry_uncompressed_bytes(emap["common/match/selector/selector_match.bin"]))
    co, _ = tool.parse_const_sections(sm_dec)["CoachAttackLevelChange.o"]
    assert struct.unpack_from("<I", sm_dec, co + 0x0CC)[0] == 0x49A
    cal_xml = tool.entry_uncompressed_bytes(emap["common/match/ai/team/CoachAttackLevelChange.xml"]).decode("utf-8")
    assert 'ConfigId="DEFENSIVE"' not in cal_xml

    # selector_sub.bin::IsCounter.o & IsChanceCounter.o CheckAttackTimer 5s -> 9s
    _, ss_dec = tool.unpack_wesys(tool.entry_uncompressed_bytes(emap["common/match/selector/selector_sub.bin"]))
    ss_secs = tool.parse_const_sections(ss_dec)
    for sec in ("IsCounter.o", "IsChanceCounter.o"):
        o, l = ss_secs[sec]
        blob = ss_dec[o : o + l]
        pos = blob.find(b"CheckAttackTimer\x00")
        assert blob[pos : pos + 20].find(b"\x009\x00") != -1, f"{sec} CheckAttackTimer not patched to 9"

    # combination.json — 11 valid zones each side, no kind=14
    comb = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ai/team/offence/combination.json"]).decode("utf-8"))
    assert len(comb["combs"]) == 2
    for side in comb["combs"]:
        kinds = [a["kind"] for a in side["area"]]
        assert len(kinds) == 11 and all(0 <= k <= 13 for k in kinds)

    # rating.json — positive pass/save/cut, negative ownGoal/foul/offside
    rat = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ai/rating.json"]).decode("utf-8"))
    assert float(rat["passRate"]) > 0
    assert float(rat["shootSaveRate"]) > 0
    assert float(rat["cutRate"]) > 0
    assert float(rat["ownGoalRate"]) < 0
    assert float(rat["foulRate"]) < 0
    assert float(rat["offsideRate"]) < 0

    # Key v2.0 JSON files match fl27 preset
    checks = [
        ("common/match/ai/team/basePosition.json", "base_position"),
        ("common/match/ai/team/offence/lineBreak.json", "line_break"),
        ("common/match/ai/team/offence/passSupport.json", "pass_support"),
        ("common/match/ai/team/offence/spaceRun.json", "space_run"),
        ("common/match/ai/team/defence/defenceCover.json", "defence_cover"),
        ("common/match/ai/team/defence/defenceMark.json", "defence_mark"),
        ("common/match/ai/player/offence/ballplayerShoot.json", "bp_shoot"),
        ("common/match/ai/player/offence/ballplayerClear.json", "bp_clear"),
        ("common/match/ai/player/offence/ballplayerPass.json", "bp_pass"),
        ("common/match/ai/cursor/cursor.json", "cursor"),
    ]
    for path, pkey in checks:
        j = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap[path]).decode("utf-8", errors="replace"))
        for k, expected in tool.PRESETS["fl27"][pkey].items():
            assert abs(j[k] - expected) < 1e-4, f"{path}[{k}]={j[k]} != {expected}"

    # constant_team.bin exact unique-match slots
    _, ct_dec = tool.unpack_wesys(emap["common/match/constant/constant_team.bin"].raw_bytes)
    ct_secs = tool.parse_const_sections(ct_dec)
    for sec, overrides in tool.PRESETS["fl27"]["const_team_set"].items():
        doff, _ = ct_secs[sec]
        for off, expected in overrides.items():
            got = struct.unpack_from("<f", ct_dec, doff + off)[0]
            assert math.isfinite(got) and abs(got - expected) < 1e-4, f"{sec}+{off:#x}: {got} != {expected}"
    print("[PASS] test_v2_behavior_trees_and_team_ai")


def test_v3_structural_overhaul():
    _, base_entries = tool.read_cpk(BASE_CPK)
    _, entries = tool.read_cpk(BUILT_CPK)
    bmap = {e.path: e for e in base_entries}
    emap = {e.path: e for e in entries}

    # selector_player.bin::offenceGk.o CheckKeepTime 5s -> 8s + offenceGk.xml sync
    _, sp_dec = tool.unpack_wesys(tool.entry_uncompressed_bytes(emap["common/match/selector/selector_player.bin"]))
    o, l = tool.parse_const_sections(sp_dec)["offenceGk.o"]
    pos = sp_dec[o : o + l].find(b"CheckKeepTime\x00")
    assert sp_dec[o + pos : o + pos + 20].find(b"\x008\x00") != -1
    ogk_xml = tool.entry_uncompressed_bytes(emap["common/match/ai/player/offence/offenceGk.xml"]).decode("utf-8")
    assert 'Value="8"' in ogk_xml

    # selector_sub.bin::IsCheckedTight.o CompareDistPlayer 5m -> 6m
    _, ss_dec = tool.unpack_wesys(tool.entry_uncompressed_bytes(emap["common/match/selector/selector_sub.bin"]))
    o, l = tool.parse_const_sections(ss_dec)["IsCheckedTight.o"]
    pos = ss_dec[o : o + l].find(b"CompareDistPlayer\x00")
    assert ss_dec[o + pos : o + pos + 32].find(b"\x006\x00") != -1

    # team_action/team_id_*.bin live coordinate scripts — exact decompressed size preserved, SupportDist & runs updated
    changed_playbooks = 0
    for p, ne in emap.items():
        if not (p.startswith("common/match/team_action/team_id_") and p.endswith(".bin")):
            continue
        _, bdec = tool.unpack_wesys(tool.entry_uncompressed_bytes(bmap[p]))
        _, ndec = tool.unpack_wesys(tool.entry_uncompressed_bytes(ne))
        assert len(bdec) == len(ndec), f"{p}: decompressed size changed!"
        assert tool.parse_const_sections(bdec) == tool.parse_const_sections(ndec)
        if bdec != ndec:
            changed_playbooks += 1
    assert changed_playbooks >= 12, f"Expected >=12 overhauled playbooks, got {changed_playbooks}"
    # Verify Barcelona (01080) SupportDist(12.0) -> SupportDist(10.0)
    _, barca = tool.unpack_wesys(tool.entry_uncompressed_bytes(emap["common/match/team_action/team_id_01080.bin"]))
    assert b"SupportDist(10.0)" in barca

    # ballplayerFeint.json — all 6 skill-move engines opened
    bf = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ai/player/offence/ballplayerFeint.json"]).decode("utf-8", errors="replace"))
    for k, expected in tool.PRESETS["fl27"]["feint_overrides"].items():
        assert abs(bf[k] - expected) < 1e-4, f"feint[{k}]={bf[k]} != {expected}"
    assert bf["countBpSafetyCountRoulette"] == 3
    assert bf["checkEnemyGoalAngleDoubletouch"] == 68.0

    # ballplayerDribble.json — 3 AI dribble brains
    bd = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ai/player/offence/ballplayerDribble.json"]).decode("utf-8", errors="replace"))
    for sec, kv in tool.PRESETS["fl27"]["bp_dribble"].items():
        for k, expected in kv.items():
            assert abs(bd[sec][k] - expected) < 1e-4, f"dribble[{sec}][{k}]={bd[sec][k]} != {expected}"

    # avoid.json, ballplayerShoot.json nested, defence.json matchUp
    av = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ai/player/offence/avoid.json"]).decode("utf-8", errors="replace"))
    for k, expected in tool.PRESETS["fl27"]["avoid"].items():
        assert abs(av[k] - expected) < 1e-4
    bs = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ai/player/offence/ballplayerShoot.json"]).decode("utf-8", errors="replace"))
    for sec, kv in tool.PRESETS["fl27"]["bp_shoot_nested"].items():
        for k, expected in kv.items():
            assert abs(bs[sec][k] - expected) < 1e-4
    dj = tool.parse_konami_json(tool.entry_uncompressed_bytes(emap["common/match/ai/team/defence/defence.json"]).decode("utf-8", errors="replace"))
    for k, expected in tool.PRESETS["fl27"]["defence_matchup"].items():
        assert abs(dj[k] - expected) < 1e-4
    print(f"[PASS] test_v3_structural_overhaul ({changed_playbooks} team playbooks overhauled)")


if __name__ == "__main__":
    test_built_cpk_integrity()
    test_ball_and_centering_sync_and_active_keys()
    test_constant_bin_pointers_and_finiteness()
    test_v2_behavior_trees_and_team_ai()
    test_v3_structural_overhaul()
    test_all_presets_and_livecpk_export()
    print("ALL TESTS PASSED!")
