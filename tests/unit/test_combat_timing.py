import copy
import pytest

from pob2opt.combat.timing import resolve

BASE = {
    "cast_us": 800000,
    "attack_time_raw": 0,
    "attack_speed_multiplier_raw": 0,
    "cooldown_us": 0,
    "stored_uses": 0,
    "cooldown_paused_while_active": False,
    "cooldown_group_raw": 66,
    "cooldown_bypass_raw": 5,
}


def row(**kw):
    r = copy.deepcopy(BASE)
    r.update(kw)
    return r


def atk(**kw):
    return row(cast_us=0, **kw)


@pytest.mark.parametrize("speed,expected", [(100, 800000), (125, 640000), (130, 615385)])
def test_cast_duration(speed, expected):
    # 130: 80000000/130 = 615384.6 -> 615385
    assert resolve(row(), "cast", speed_pct=speed) == (expected, 0, 1)


@pytest.mark.parametrize("kw,expected", [
    (dict(attack_time_raw=600), 600000),
    (dict(attack_time_raw=600, attack_speed_multiplier_raw=20), 500000),
    (dict(attack_time_raw=600, attack_speed_multiplier_raw=-50), 1200000),
    (dict(attack_time_raw=600, attack_speed_multiplier_raw=20, speed_pct=150), 333334),
    (dict(attack_time_raw=600, weapon_us=705000), 600000),
    (dict(weapon_us=705000), 705000),
    (dict(weapon_us=705000, speed_pct=110), 640910),
])
def test_attack_duration(kw, expected):
    # 3rd: 6e9/5000; 4th: 6e9/18000 = 333333.3; 7th: 70500000/110 = 640909.09
    r = atk(attack_time_raw=kw.get("attack_time_raw", 0),
            attack_speed_multiplier_raw=kw.get("attack_speed_multiplier_raw", 0))
    out = resolve(r, "attack", weapon_us=kw.get("weapon_us", 0), speed_pct=kw.get("speed_pct", 100))
    assert out == (expected, 0, 1)


@pytest.mark.parametrize("uses,cd,rec,expected", [
    (1, 1000000, 100, 1023000),  # 30.3 -> 31 * 33000
    (1, 990000, 100, 990000),    # exactly 30 * 33000
    (1, 33000, 100, 33000),
    (1, 1, 100, 33000),
    (1, 1000000, 125, 825000),   # 800000 -> 24.2 -> 25 * 33000
    (1, 1000000, 200, 528000),   # 500000 -> 15.15 -> 16 * 33000
    (3, 1000000, 100, 1000000),  # multi: no 33000 rounding
    (3, 1000000, 125, 800000),
    (3, 1000000, 300, 333334),   # 333333.3 -> 333334
])
def test_cooldown(uses, cd, rec, expected):
    r = row(cooldown_us=cd, stored_uses=uses)
    assert resolve(r, "cast", recovery_pct=rec) == (800000, expected, uses)
    assert resolve(atk(attack_time_raw=600, cooldown_us=cd, stored_uses=uses),
                   "attack", recovery_pct=rec) == (600000, expected, uses)


def test_no_cooldown_returns_one_use():
    assert resolve(row(cooldown_us=0, stored_uses=0), "cast")[1:] == (0, 1)


@pytest.mark.parametrize("kw", [
    dict(cooldown_us=1000000, stored_uses=0),
    dict(cooldown_us=1000000, stored_uses=-1),
    dict(cooldown_us=0, stored_uses=2),
    dict(cooldown_us=-1),
    dict(cast_us=0),
    dict(cast_us=-1),
    dict(attack_time_raw=600),
    dict(attack_speed_multiplier_raw=10),
    dict(attack_speed_multiplier_raw=-10),
    dict(cooldown_paused_while_active=True),
    dict(cooldown_paused_while_active=0),
    dict(cooldown_paused_while_active=None),
    dict(cooldown_group_raw=65),
    dict(cooldown_bypass_raw=4),
    dict(cast_us=800000.0),
    dict(cast_us=True),
    dict(cast_us="800000"),
    dict(cooldown_us=1.0),
    dict(stored_uses=True),
    dict(cooldown_group_raw=66.0),
    dict(attack_speed_multiplier_raw=0.0),
])
def test_cast_rejects_bad_row(kw):
    with pytest.raises(ValueError):
        resolve(row(**kw), "cast")


@pytest.mark.parametrize("kw,call", [
    (dict(), dict(weapon_us=0)),                                   # zero base
    (dict(attack_time_raw=-1), dict(weapon_us=1000)),
    (dict(), dict(weapon_us=-1)),
    (dict(), dict(weapon_us=1.5)),
    (dict(), dict(weapon_us=True)),
    (dict(attack_time_raw=600, attack_speed_multiplier_raw=-100), {}),
    (dict(attack_time_raw=600, attack_speed_multiplier_raw=-101), {}),
    (dict(attack_time_raw=600, attack_speed_multiplier_raw=True), {}),
    (dict(attack_time_raw=600.0), {}),
])
def test_attack_rejects(kw, call):
    with pytest.raises(ValueError):
        resolve(atk(**kw), "attack", **call)


@pytest.mark.parametrize("call", [
    dict(weapon_us=1000), dict(speed_pct=0), dict(speed_pct=-100),
    dict(speed_pct=100.0), dict(speed_pct=True), dict(speed_pct="100"),
])
def test_cast_rejects_args(call):
    with pytest.raises(ValueError):
        resolve(row(), "cast", **call)


@pytest.mark.parametrize("rec", [0, -5, 100.0, True])
def test_recovery_rejected(rec):
    with pytest.raises(ValueError):
        resolve(row(cooldown_us=1000000, stored_uses=2), "cast", recovery_pct=rec)


@pytest.mark.parametrize("field", list(BASE))
def test_missing_field(field):
    r = row()
    del r[field]
    for kind in ("cast", "attack"):
        with pytest.raises(ValueError):
            resolve(r, kind, weapon_us=0 if kind == "cast" else 705000)


@pytest.mark.parametrize("kind", ["spell", "", "CAST", None, 1])
def test_unknown_kind(kind):
    with pytest.raises(ValueError):
        resolve(row(), kind)


def test_row_must_be_mapping():
    with pytest.raises(ValueError):
        resolve(None, "cast")
