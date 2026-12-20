"""`flicker_sustained_v1` on the client engine (#89 item 3). Development tool.

Runs a scored Flicker Strike build through the engine's timed replay: one target that never dies, the benchmark enemy of
`benchmarks/p09-flicker-v1/scenarios.json` (level 82 preset: armour 8063, evasion 1175, fire, cold and lightning resistance 50,
chaos 0), the same uses back to back from t = 0, damage counted in the sustained window [0, 120) s and the burst window [0, 5) s.

Model choices (stated in every result): charges are the caller's `ChargeMethod` on every use; the rotation is Flicker Strike
alone (Whirling Assault and Charged Staff time and the Charged Staff buff are not modelled, so this is not the D07 rotation);
mana is unlimited (the mana report is refused with a charge method); a use deals all its strikes at the time its action
ends, so a use straddling a window edge falls wholly on one side.
"""
from dataclasses import replace
from fractions import Fraction

from pob2opt.combat.damage_replay import HitRequest
from pob2opt.combat.encounter import Actor, Target
from pob2opt.combat.mitigation import Enemy
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs

US = 1_000_000
SUSTAINED_S, BURST_S = 120, 5
ENEMY = {"source": "benchmarks/p09-flicker-v1/scenarios.json target_entities.defenses (PoB Pinnacle preset, level 82)",
         "level": 82, "armour": 8063, "evasion": 1175, "resist": {"fire": 50, "cold": 50, "lightning": 50, "chaos": 0}}
MODEL = ("Flicker Strike alone, back to back from t=0 under the assumed charges; Whirling Assault, Charged Staff time and buff "
         "not modelled (not the D07 rotation); unlimited mana; one target that does not die; uses land at action end")


def enemy():
    return Enemy(ENEMY["armour"], tuple(ENEMY["resist"].items()), ENEMY["evasion"])


def run(scorer, build, profile):
    """Result dict. `profile` supplies only the (unused) enemy hit; the target is the benchmark enemy."""
    if build.charges is None:
        raise ValueError("the benchmark needs a charge method")
    bench = replace(profile, enemy=enemy())
    score = scorer.score(build, bench)
    if score.status != "scored":
        return {"status": "refused", "reasons": list(score.reasons)}
    key = (build.skill, build.skill_level)
    req = HitRequest(0, build.skill, build.skill_level, "target", drain_during_action=scorer._drain.get(key, False),
                     supports=tuple(build.supports), enemy=bench.enemy, part=build.part, character=(build.class_name, build.level),
                     nodes=tuple(build.nodes), items=tuple(build.items), conditions=build.conditions,
                     counts={**dict(build.counts), "per Power Charge": build.charges.charges}, rewards=build.rewards,
                     jewels=tuple(build.jewels), choices=tuple(build.choices), enemy_states=tuple(build.enemy_states),
                     ascendancy=build.ascendancy, charges=build.charges,
                     distance=build.distance)
    period = int(US / score.rate)  # the use's action time (no cooldown on Flicker Strike), so each use starts when the last ends
    uses = SUSTAINED_S * US // period + 2
    reqs = [replace(req, at_us=i * period) for i in range(uses)]
    res = scorer.replay.run(Actor(cs.MANA), [Target("target", 10 ** 15)], reqs, (SUSTAINED_S + 30) * US)
    if not res.result:
        return {"status": "refused", "reasons": list(res.gaps)}
    impacts = [r for r in res.result.trace if r.effective]
    window = lambda s: sum(r.effective for r in impacts if r.time_us < s * US)
    n = lambda s: sum(1 for r in impacts if r.time_us < s * US)
    sus, bur = window(SUSTAINED_S), window(BURST_S)
    out = {"status": "ok", "model": MODEL, "enemy": ENEMY, "charges": {k: str(v) if isinstance(v, Fraction) else v for k, v in score.charges.items()},
           "use_period_us": period, "first_impacts_us": [r.time_us for r in impacts[:3]], "uses_in_sustained": n(SUSTAINED_S), "uses_in_burst": n(BURST_S),
           "sustained_damage": sus, "sustained_dps": sus / SUSTAINED_S, "burst_damage": bur, "burst_dps": bur / BURST_S,
           "score_dps_steady_state": float(score.dps), "score_damage_per_use": float(score.damage), "score_rate_per_s": float(score.rate),
           "coverage": float(score.coverage), "ranked": score.ranked, "reasons": list(score.reasons),
           "score_digest": score.digest, "rule": score.rule}
    out["result_hash"] = content_hash({k: v for k, v in out.items() if k != "model"})
    return out
