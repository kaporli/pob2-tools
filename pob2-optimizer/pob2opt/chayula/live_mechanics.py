"""Private diagnostics on a disposable PoB session. No changes to the runtime files."""
from fractions import Fraction
from math import ceil, floor
import xml.etree.ElementTree as ET

from .inputs import parse_xml
from .live import replay, direct
from .live_groups import _active_skills
from .live_pool import owned_pool
from .live_ownership import reconcile
from .live_stats import tree_grants, effect_stats
from .live_projectiles import projectile_cases
from .live_weapon import weapon
from .live_defense import exposure

HERALD = "HeraldOfChayulaPlayer"
SACRIFICE = "BloodSacrificePlayer"
DOUBLE = "dagger_skills_%_chance_to_fire_doubled_amount_of_projectiles"
DUAL = "active_skill_projectile_count_+%_final_while_dual_wielding"
DECAY = "skill_grants_apply_X_decay_on_hit_with_non_herald_attacks"

# Match primary effects by socket group identity. Ignore linked triggers and subskills.
CAPTURE = """
local env=build.calcsTab.calcsEnv
local effects, grants={}, {}
for i,g in ipairs(build.skillsTab.socketGroupList) do
  for _,a in ipairs(env.player.activeSkillList) do
    local e=a.activeEffect
    if a.socketGroup==g and g.gemList[1] and g.gemList[1].skillId==e.grantedEffect.id then
      local q=0
      for _,stat in ipairs(e.grantedEffect.qualityStats or {}) do
        if stat[1]=="base_number_of_projectiles" then q=stat[2] end
      end
      table.insert(effects,{group=i,skill=e.grantedEffect.id,level=e.level,
        source=g.source or "",active=true,quality=g.gemList[1].quality or 0,perQuality=q})
    end
  end
end
for _,g in ipairs(env.grantedSkills) do
  if g.sourceItem then
    table.insert(grants,{skill=g.skillId,source=g.source:match("^Item:%d+"),level=g.level})
  end
end
local p=env.player
local o=build.calcsTab.mainOutput
return {effects=effects,items=grants,avoid=o.MeleeEvadeChance,regen=o.LifeRegenRecovery,
        onHit=o.LifeOnHit or 0,onKill=o.LifeOnKill or 0,
        dual=p.weaponData1.type=="Dagger" and p.weaponData2.type=="Dagger"}
"""


def ownership(capture, tree):
    grants = tree + list(capture["items"])
    wanted = {g["skill"] for g in grants} | {HERALD, SACRIFICE}
    effects = [e for e in capture["effects"] if e["skill"] in wanted]
    result = reconcile(effects, grants)
    if result["rejected"]:
        raise ValueError("invalid effect or grant identity")
    return result["skills"]


def double_chance(tables, allocated):
    values = []
    for node in tables["PassiveSkills"]:
        if node["PassiveSkillGraphId"] not in allocated:
            continue
        for i, index in enumerate(node["Stats"], 1):
            if type(index) is not int or not 0 <= index < len(tables["Stats"]):
                raise ValueError("invalid passive stat")
            if tables["Stats"][index]["Id"] == DOUBLE:
                values.append(node[f"Stat{i}Value"])
    if len(values) > 1:
        raise ValueError("multiple doubling sources")
    return values[0] if values else 0


def volley(stats, effect, dual, chance, chain, targets):
    """Standard volley only. Bound rounding before and after the dual multiplier."""
    base = stats["base_number_of_projectiles"]
    extra = effect["quality"] * Fraction(str(effect["perQuality"]))
    mult = 1 + Fraction(stats.get(DUAL, 0), 100) if dual else 1
    low, high = floor((base + floor(extra)) * mult), ceil((base + ceil(extra)) * mult)
    if not 1 <= low <= high <= 1000:
        raise ValueError("unsupported projectile count")
    return dict(base=base, quality_bonus=extra, multiplier=mult, double_pct=chance,
                cases={n: projectile_cases(n, chance, targets, chain)
                       for n in range(low, high + 1)})


def probe(session, xml, tables, targets=1):
    """Use once, then discard the session. Requires a direct attack selection."""
    save = parse_xml(xml)
    root = ET.fromstring(xml)
    pool = owned_pool(root)
    if pool["errors"]:
        raise ValueError("invalid equipment")
    baseline, budget = replay(session, xml, pool["pool"])
    if not baseline["accepted"] or not direct(baseline):
        raise ValueError("select a feasible direct attack")
    capture = session.engine.eval_lua(CAPTURE)
    if not capture["dual"] or budget["weaponSet1PointsUsed"] or budget["weaponSet2PointsUsed"]:
        raise ValueError("requires two daggers and a shared tree")
    if any("Swap" in item["slot"] for item in pool["pool"]):
        raise ValueError("alternate weapon sets unsupported")
    tree = tree_grants(tables, save["allocations"])
    before = ownership(capture, tree)
    chance = double_chance(tables, save["allocations"])
    weapons = {}
    for item in pool["pool"]:
        if item["slot"] in ("Weapon 1", "Weapon 2"):
            text = root.find(f"Items/Item[@id='{item['id']}']").text
            weapons[item["slot"]] = weapon(text.splitlines(), tables)
    chain = any(w.get("chain") for w in weapons.values())
    volleys = {}
    for e in capture["effects"]:
        if e["skill"] in ("EtherealKnivesPlayer", "WhirlingBladesPlayer"):
            stats = effect_stats(tables, e["skill"], e["level"])
            volleys[e["group"]] = volley(stats, e, capture["dual"], chance, chain, targets)
    result = dict(diagnostic_only=True, original=before, tree=tree, items=capture["items"],
                  weapons=weapons, volleys=volleys, dual_daggers=capture["dual"],
                  attack=baseline, budget=budget, avoidance=capture["avoid"], regen=capture["regen"],
                  exposure=exposure(baseline, capture["avoid"], capture["regen"]))
    per_attack = Fraction(str(capture["onHit"])) * Fraction(str(baseline["accuracy"])) / 100
    result.update(mean_life_on_attack=per_attack, life_on_kill=capture["onKill"],
                  with_recovery=exposure(baseline, capture["avoid"], capture["regen"],
                                         on_attack=per_attack, on_kill=capture["onKill"]))
    trial = {}
    # The flags only enable the engine's existing legacy-group matching logic.
    for skill, flag in ((HERALD, "fromTree"), (SACRIFICE, "fromItem")):
        record = before.get(skill)
        if not record or len(record["bindings"]) != 2 or len(record["verified_sources"]) != 1:
            continue
        bound = [b for b in record["bindings"] if b["bound"]]
        free = [b for b in record["bindings"] if not b["source"]]
        if len(bound) != 1 or len(free) != 1:
            continue
        groups = _active_skills(root)
        gem, grant = [groups[b["group"]-1].findall("Gem") for b in (free[0], bound[0])]
        if (len(grant) != 1 or not gem or not gem[0].get("gemId")
                or gem[0].get("gemId") != grant[0].get("gemId")
                or gem[0].get("skillId") != skill or grant[0].get("skillId") != skill):
            continue
        if not (gem[0].get("level") or "").isdigit():
            continue
        if skill == HERALD:
            if not any(g["skill"] == skill and g["gem_id"] == gem[0].get("gemId")
                       and not g["craftable"] for g in tree):
                continue
        elif not any(g["skill"] == skill and g["level"] == int(gem[0].get("level"))
                     for g in capture["items"]):
            continue
        trial[skill] = [(x.get("skillId"), x.get("enabled", "true") == "true") for x in gem[1:]]
        # Both strings are constants above, never interpolated from the export.
        session.engine.eval_lua(f"data.skills.{skill}.{flag}=true; return true")
    session.load_exact_build(xml.decode("utf-8-sig"))
    after = ownership(session.engine.eval_lua(CAPTURE), tree)
    result["grant_flag_trial"] = after
    result["support_ids"] = {}
    state = session.legality_state()
    result["flags_tested"] = sorted(trial)
    for skill, supports in trial.items():
        record = after.get(skill)
        if (not record or record["unresolved"] or len(record["bindings"]) != 1
                or not record["bindings"][0]["bound"]):
            continue
        index = record["active_groups"][0]
        group = state["socketGroups"][index-1]
        if (group["index"] != index or group["gems"][0]["skillId"] != skill
                or [(g["skillId"], g["enabled"]) for g in group["gems"][1:]] != supports):
            raise ValueError("grant trial changed linked skills")
        result["support_ids"][skill] = [sid for sid, _ in supports]
        if skill == HERALD:
            result["base_decay_per_eligible_hit"] = effect_stats(tables, skill, record["levels"][0])[DECAY]
    return result
