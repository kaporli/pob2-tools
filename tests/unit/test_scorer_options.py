"""`client_score.from_client` run offline: every capture answers with a synthetic snapshot, so the pins and the joins between the snapshots are
the real ones. And the live check of the options (`scripts/check_scorer_options.py`) names every option (#316)."""
import inspect
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
import check_scorer_options as live  # noqa: E402
import client_constants_fixture as cc  # noqa: E402
import test_armour_bases as tab  # noqa: E402
import test_client_score as tcs  # noqa: E402
from test_defence_taken import SNAP3  # noqa: E402

from pob2opt.catalog import (action_profiles, armour_bases, class_base, client_constants, gear, monster_stats, no_damage, passives,  # noqa: E402
                             skill_conversions, skill_costs, skill_timing, typed_v3)
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402


def typed_args():
    return tcs.sets(attack=True, mut=lambda d: d.update(schema="catalog.typed_damage/3", supports_catalog="v3", supports=[], crit=[
        {"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0, "crit_raw": None}]) or d["weapons"].append(
        {**tcs.BOW, "base_id": "bow2", "weapon_row": 1, "base_row": 4}))


@pytest.fixture
def client(monkeypatch):
    """The captures of a client whose class base holds its own /1 copy of the constants, as `class_base.capture` reads it. Returns the hashes
    for a constants snapshot."""
    cost, cost_hash, timing, timing_hash, prof, prof_hash, damage, damage_hash = typed_args()
    pas, gears, (conv, conv_hash) = tcs.passive_snapshot(*tcs.NODES), tcs.gear2(), tcs.conversions2()
    classes, classes_hash = tcs.class_with(tcs.camp.SNAPSHOT)
    armour, (mons, mons_hash) = tab.snapshot(), tcs.monsters(100)
    armour = armour[0] if isinstance(armour, tuple) else armour
    for module, snap in ((skill_costs, cost), (skill_timing, timing), (action_profiles, prof), (typed_v3, damage), (passives, pas), (gear, gears),
                         (skill_conversions, conv), (class_base, classes), (armour_bases, armour), (monster_stats, mons)):
        monkeypatch.setattr(module, "capture", lambda *a, _snap=snap, **kw: _snap)
    monkeypatch.setattr(no_damage, "capture", lambda *a: {"schema": no_damage.SCHEMA, "sources": damage["sources"], "sets": {}})
    monkeypatch.setattr(client_constants, "capture", lambda i, t, recovery=False, defence=False: SNAP3 if defence else cc.SNAPSHOT)
    assert classes["client_constants"]["schema"] == client_constants.SCHEMA != SNAP3["schema"]
    return lambda constants: {"cost": cost_hash, "timing": timing_hash, "profile": prof_hash, "damage": damage_hash, "passives": content_hash(pas),
                              "gear": content_hash(gears), "conversions": conv_hash, "constants": content_hash(constants),
                              "class_base": classes_hash, "armour": content_hash(armour), "monsters": mons_hash}


def test_from_client_builds_the_default_and_the_defence_stats_scorer(client):
    plain = cs.from_client(None, None, client(cc.SNAPSHOT), round3=True)
    opted = cs.from_client(None, None, client(SNAP3), round3=True, defence_stats=True)
    assert plain.rules.recoup_seconds is None and opted.rules.recoup_seconds == 8 and opted.rules.block_max_base == 50
    got = opted.score(tcs.build(), tcs.profile())
    assert got.status == "scored" and got.rule.endswith("+defence") and got.survival["mitigation"]["block_chance"] == 0
    assert got.dps == plain.score(tcs.build(), tcs.profile()).dps


def test_the_default_scorer_keeps_the_class_base_constants(client):
    assert cs.from_client(None, None, client(cc.SNAPSHOT)).rules == cc.RULES


def test_constants_of_another_client_are_still_refused():
    args, pas, gears = typed_args(), tcs.passive_snapshot(*tcs.NODES), tcs.gear2()

    def replay(constants):
        return DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)), conversions=tcs.conversions2(),
                            class_base=tcs.class_with(tcs.camp.SNAPSHOT), constants=(constants, content_hash(constants)))
    replay(SNAP3)
    other = {**SNAP3, "max_level": 99}
    with pytest.raises(ValueError, match="differ from the class base"):
        replay(other)


def test_the_live_check_turns_on_every_option_of_from_client():
    """A new option of `from_client` has to be added to scripts/check_scorer_options.py."""
    source = inspect.getsource(cs.from_client)
    names = set(re.findall(r'"(\w+)" (?:not )?in hashes', source))
    assert names and names == set(live.SNAPSHOTS)
    used = {k for _, hashes, _ in live.OPTIONS.values() for k in hashes}
    alone = {k for name, (_, hashes, _) in live.OPTIONS.items() if name != "all" for k in hashes}
    assert used == alone == names
    keywords = set(inspect.signature(cs.from_client).parameters) - {"install", "tools", "hashes", "threshold", "read"}
    assert keywords == {k for name, (kw, _, _) in live.OPTIONS.items() if name != "all" for k in kw}


def test_a_memoized_capture_keeps_its_name(monkeypatch):
    """`catalog.kept.Reader` names a kept capture after its function: without the name every capture of a run shares one file."""
    from pob2opt.catalog import enemy_states

    monkeypatch.setattr(live, "catalog", lambda name: enemy_states)
    monkeypatch.setattr(enemy_states, "capture", enemy_states.capture)  # put back after the test
    before = enemy_states.capture
    live.memoize()
    assert enemy_states.capture is not before
    assert (enemy_states.capture.__module__, enemy_states.capture.__name__) == (enemy_states.__name__, "capture")
