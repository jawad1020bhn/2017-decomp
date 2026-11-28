"""Focused checks for the deterministic, history-free transfer-step fit rule.

Run from this directory with Keystone and Unicorn installed:
    python3 test_move_fit.py
"""
import re
import struct
from pathlib import Path

from unicorn import Uc, UC_ARCH_X86, UC_MODE_32
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EFLAGS, UC_X86_REG_ESP)

import money_cave as mc

STACK = 0x00100000
FRAME = STACK + 0x8000
PLAYER = STACK + 0x10000
RETURN = STACK + 0x200


def run_fit(move_fit, seller_xi, buyer_xi, age, prestige, need, draw_key):
    """Run the assembled routine with the same frame slots as CEILING_SOURCE."""
    mu = Uc(UC_ARCH_X86, UC_MODE_32)
    mu.mem_map(0x00100000, 0x20000)
    mu.mem_map(0x03fc8000, 0x3000)
    mu.mem_write(mc.MOVE_FIT_CODE, mc.MOVE_FIT_BYTES)
    mu.mem_write(RETURN, b"\xf4")
    mu.mem_write(mc.MOVE_FIT_MAX_AT, struct.pack('<I', move_fit))
    mu.mem_write(PLAYER + 0x1c, struct.pack('<I', age << 7))
    for offset, value in ((0x58, seller_xi), (0x34, buyer_xi), (0x64, prestige),
                          (0x18, 0x3fff), (0x48, int(need)), (0x2c, draw_key), (0x4c, 0)):
        mu.mem_write(FRAME - offset, struct.pack('<I', value))
    mu.mem_write(FRAME - 0x4c, struct.pack('<I', 0))
    # The helper mixes the player/buyer key with the buyer/date/position key.
    mu.reg_write(UC_X86_REG_EBP, FRAME)
    mu.reg_write(UC_X86_REG_EBX, PLAYER)
    mu.reg_write(UC_X86_REG_ESP, FRAME + 0x100)
    mu.mem_write(FRAME + 0x100, struct.pack('<I', RETURN))
    mu.emu_start(mc.MOVE_FIT_CODE, RETURN, count=1000)
    return bool(mu.reg_read(UC_X86_REG_EFLAGS) & 1)


def run_pressure_fit(move_fit, seller_xi, buyer_xi, age, prestige, need, draw_key, fit_installed=True,
                     keeps=0, seller_draw=99):
    """Exercise the actual seller-permits branch into the fit routine."""
    mu = Uc(UC_ARCH_X86, UC_MODE_32)
    mu.mem_map(0x00100000, 0x20000)
    mu.mem_map(0x03fc8000, 0x3000)
    mu.mem_map(0x047d6000, 0x3000)
    if fit_installed:
        mu.mem_write(mc.MOVE_FIT_CODE, mc.MOVE_FIT_BYTES)
    mu.mem_write(mc.PRESSURE_CODE, mc.PRESSURE_BYTES)
    mu.mem_write(RETURN, b"\xf4")
    mu.mem_write(mc.MOVE_FIT_MAX_AT, struct.pack('<I', move_fit))
    mu.mem_write(mc.MOVE_FIT_ON_AT, bytes([1 if move_fit else 0]))
    mu.mem_write(PLAYER + 0x1c, struct.pack('<I', age << 7))
    for offset, value in ((0x58, seller_xi), (0x34, buyer_xi), (0x64, prestige),
                          (0x18, 0x3fff), (0x48, int(need)), (0x2c, draw_key), (0x4c, 0)):
        mu.mem_write(FRAME - offset, struct.pack('<I', value))
    mu.reg_write(UC_X86_REG_EBP, FRAME)
    mu.reg_write(UC_X86_REG_EBX, PLAYER)
    mu.reg_write(UC_X86_REG_ESP, FRAME + 0x100)
    mu.reg_write(UC_X86_REG_EAX, keeps)
    mu.reg_write(UC_X86_REG_ECX, seller_draw)
    mu.mem_write(FRAME + 0x100, struct.pack('<I', RETURN))
    mu.emu_start(mc.PRESSURE_CODE, RETURN, count=2000)
    return bool(mu.reg_read(UC_X86_REG_EFLAGS) & 1)


def main():
    generated = mc.build()
    assert generated['PRESSURE_BYTES'] == mc.PRESSURE_BYTES
    assert generated['MOVE_FIT_BYTES'] == mc.MOVE_FIT_BYTES
    lua = Path('MLTransfers.lua').read_text()
    for name, offset, routine in (('PRESSURE_ROUTINE', 0x18, mc.PRESSURE_BYTES),
                                  ('MOVE_FIT_ROUTINE', 0x100, mc.MOVE_FIT_BYTES)):
        block = re.search(r'local ' + name + r' = \{\s*(0x[0-9a-fA-F]+), (.*?)\}', lua, re.S)
        assert block and int(block.group(1), 16) == offset
        assert bytes.fromhex(''.join(re.findall(r'"([0-9a-f]+)"', block.group(2)))) == routine, name

    model = type('Settings', (), {'move_fit': 20})()
    assert mc.move_fit_penalty(model, 74, 70, 24, 4) == 0
    assert mc.move_fit_penalty(model, 80, 70, 4, 4) == 20
    assert mc.move_fit_penalty(model, 80, 70, 30, 4) == 10
    assert mc.move_fit_penalty(model, 80, 70, 24, 10) == 5
    assert mc.move_fit_penalty(model, 80, 70, 24, 4, need=True) == 0
    model.move_fit = 0
    assert mc.move_fit_penalty(model, 99, 40, 18, 0) == 0

    model.move_fit = 20
    rejecting_key = next(k for k in range(1_000) if not mc.move_fit_accept(model, 80, 70, 24, 4, False, k))
    passing_key = next(k for k in range(1_000) if mc.move_fit_accept(model, 80, 70, 24, 4, False, k))
    cases = [
        (80, 70, 24, 4, False, rejecting_key),  # ordinary young-player step down
        (80, 70, 30, 4, False, rejecting_key),  # same result after half penalty
        (80, 70, 24, 4, True, rejecting_key),   # urgent squad bypass
        (74, 70, 24, 4, False, rejecting_key),  # plausible step
        (80, 70, 24, 4, False, passing_key),   # stable draw can still permit it
        (80, 70, 10, 4, False, rejecting_key),  # youth does not receive the age relief
    ]
    for seller, buyer, age, prestige, need, key in cases:
        expected_reject = not mc.move_fit_accept(model, seller, buyer, age, prestige, need, key)
        assert run_fit(20, seller, buyer, age, prestige, need, key) == expected_reject, (seller, buyer, age, prestige, need, key)
        assert run_pressure_fit(20, seller, buyer, age, prestige, need, key) == expected_reject, (
            'seller permits', seller, buyer, age, prestige, need, key)
    assert not run_fit(0, 80, 70, 24, 4, False, rejecting_key)
    assert not run_pressure_fit(0, 80, 70, 24, 4, False, rejecting_key, fit_installed=False)
    assert run_pressure_fit(20, 80, 70, 24, 4, False, rejecting_key, keeps=100, seller_draw=0)

    settings = type('Settings', (), {'mood': None, 'has_persona': True, 'move_fit': 20})()
    image = mc.image_6(settings)
    mood_image = mc.image_6(type('Settings', (), {'mood': (8, [-12, -3, 5, 12]),
                                                  'has_persona': True, 'move_fit': 20})())
    assert struct.unpack_from('<I', mood_image, mc.MOOD_ON_AT - mc.CAVE_6)[0] == 1
    assert struct.unpack_from('<I', mood_image, mc.MOVE_FIT_MAX_AT - mc.CAVE_6)[0] == 20
    assert mood_image[mc.MOVE_FIT_CODE - mc.CAVE_6:mc.MOVE_FIT_CODE - mc.CAVE_6 + len(mc.MOVE_FIT_BYTES)] == mc.MOVE_FIT_BYTES
    pressure = mc.image_5(type('Settings', (), {'pressure_drop': 0, 'pressure_limits': [0] * 4,
                                                'move_fit': 20, 'has_persona': True})())
    assert pressure[mc.MOVE_FIT_ON_AT - mc.CAVE_5] == 20
    disabled_pressure = mc.image_5(type('Settings', (), {'pressure_drop': 0, 'pressure_limits': [0] * 4,
                                                          'move_fit': 20, 'has_persona': False})())
    assert disabled_pressure[mc.MOVE_FIT_ON_AT - mc.CAVE_5] == 0
    assert struct.unpack_from('<I', image, mc.MOVE_FIT_MAX_AT - mc.CAVE_6)[0] == 20
    assert image[mc.MOVE_FIT_CODE - mc.CAVE_6:mc.MOVE_FIT_CODE - mc.CAVE_6 + len(mc.MOVE_FIT_BYTES)] == mc.MOVE_FIT_BYTES
    assert mc.image_6(type('Settings', (), {'mood': None, 'has_persona': False, 'move_fit': 20})()) == b'\0' * mc.CAVE_6_SIZE
    print('ok: assembled move-fit routine matches the model for need, age, prestige, gap and stable draws; memory image is bounded')


if __name__ == '__main__':
    main()
