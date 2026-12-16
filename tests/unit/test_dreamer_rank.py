"""Offline regression for the level-31 benchmark, using only scalar observations."""
import pytest

from pob2opt.combat.dreamer_rank import compare, evaluate


def candidate(name, hit, damage, mana, regen, life):
    return dict(route="decay", items={"Amulet": name}, changes={}, blind=False, unmet=[],
                stats=dict(Life=life, ManaUnreserved=mana, ManaRegen=regen, ManaCost=27,
                           Speed=1.2109959671244, HitChance=hit),
                trigger=dict(Time=0.39098397281871, ManaCost=0),
                decay_per_hit=43.79, chaos_per_decay=damage)


def test_burst_and_sustain_rank_different_amulets():
    rows = [candidate("burst", 91, 2.2531088, 216, 13.5, 508),
            candidate("sustain", 90, 2.193466, 283, 14.5, 519)]
    assert compare(rows, seconds=5)[0]["index"] == 0
    assert compare(rows, seconds=120)[0]["index"] == 1
    assert compare(rows, budget=0) == []
    assert compare(rows, blind=True) == []
    assert len(compare(rows, life_floor=510)) == 1


def test_unresolved_rows_never_score():
    row = candidate("helmet", 91, 2, 200, 15, 450)
    for invalid in [dict(row, changes=None), dict(row, unmet=["Str"])]:
        assert not compare([invalid])
        with pytest.raises(ValueError):
            evaluate(invalid, 1, 5, 2)


def test_trace_recovers_winning_damage():
    row = candidate("amulet", 92, 2.14084, 302, 15.5, 607)
    best = compare([row])[0]
    assert best["damage"] == pytest.approx(6813.559840048004)
    replay = evaluate(row, 1, 120, best["attacks_per_pop"], trace=True)
    assert sum(e["damage"] for e in replay["trace"] if e["event"] == "pop") == pytest.approx(best["damage"])
    with pytest.raises(ValueError):
        compare([row], use_flask=True)


def test_damage_first_across_profiles_and_explicit_life_floor():
    safe = candidate("rare", 100, 6.76, 268, 20.7, 486)
    high = candidate("unique", 97.5, 7.9, 268, 20.7, 347)
    high.update(profile="damage", route="apostle")
    high["stats"]["SpiritUnreserved"] = 0
    rows = [safe, high, dict(high, inactive_supports=["Decay"]),
            dict(high, stats={**high["stats"], "SpiritUnreserved": -1})]
    ranked = compare(rows)
    assert [r["index"] for r in ranked] == [1, 0]
    assert ranked[0]["profile"] == "damage"
    assert [r["index"] for r in compare(rows, life_floor=400)] == [0]
    for row in rows[2:]:
        with pytest.raises(ValueError):
            evaluate(row, 1, 5, 2)
