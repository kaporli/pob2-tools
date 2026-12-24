"""What the opt-in triggered skill model reads, for the coverage map (#329). Kept apart from `combat.triggered`, which holds the rules.

A skill counts only when `scripts/check_triggered_skills.py` scores it on the live client (`VERIFIED`, compared there). Its stats are
`modeled` when the build gives the trigger rate, `modeled_declared` when the event is a declared input, and `partial` when the rate
rests on a number that is not settled or when a stat of a support or modifier also applies to a skill that is refused: a stat several
skills read takes the worst of them. Flags stay missing: those for display, movement, sound and AI, and those that only switch a trigger on or
name its event (`combat.triggered.ON_OFF`, `SWITCHES`, `LINKED`), as in `combat.triggers.FLAGS`. The same script changes each claimed
number in the snapshot and checks that the dps moves.
"""
from __future__ import annotations

from . import event_rules as ev, granted_rules as gr, triggered as trd

VERIFIED = frozenset({
    "AnchorDropPlayer", "BlazingGlarePlayer", "ChaosFrogExplosionPlayer", "CloudOfVipersAttackPlayer", "CloudOfVipersSpellPlayer",
    "ConcussiveRunesPlayer", "DoomBlastPlayer", "DoomBlastPlayerTwo", "ElementalExpressionTriggeredPlayer", "ElementalStormPlayer",
    "EternalScreamsPlayer", "ExplodingPoisonToadPlayer", "GeyserPlayer", "HollowResonancePlayer", "ReleaseDartsPlayer",
    "SandDiskPlayer", "SmashToSmithereensPlayer", "StompingGroundShockwavePlayer", "SupportTriggeredAnnihilationPlayer",
    "TrapConduitBeamPlayer", "TriggeredAcceleratedGrowthOnDrenchPlayer", "TriggeredArmourExplosionPlayer",
    "TriggeredArmourImplosionPlayer", "TriggeredBladePillarOnHitPlayer", "TriggeredBloodNovaFromLifeFlaskPlayer",
    "TriggeredBloodNovaPlayer", "TriggeredBoneShrapnelOnPinPlayer", "TriggeredBoneSpirePlayer", "TriggeredBrambleslamPlayer",
    "TriggeredBuriedBladeFromFrenzyChargePlayer", "TriggeredCatalysingDischargePlayer", "TriggeredCraterFromEnduranceChargePlayer",
    "TriggeredCraterPlayer", "TriggeredDeadlyCurrentPlayer", "TriggeredDeadlyResolvePlayer",
    "TriggeredElementalDischargeOnConsumeIgnitePlayer", "TriggeredElementalDischargePlayer", "TriggeredExplosiveGrowthPlayer",
    "TriggeredExplosiveGrowthPlayerTwo", "TriggeredExplosiveRetreatPlayer", "TriggeredFanTheFlamesPlayer",
    "TriggeredFanTheFlamesPlayerTwo", "TriggeredFistOfKalguurPlayer", "TriggeredFleshChunksOnKillPlayer",
    "TriggeredIceFragmentsOnHitPlayer", "TriggeredImpalingBladeOnStunPlayer", "TriggeredImpalingBladePlayer",
    "TriggeredImpalingBladePlayerThree", "TriggeredImpalingBladePlayerTwo", "TriggeredInfernalEmpowermentExplosionPlayer",
    "TriggeredLightningBurstPlayer", "TriggeredLunarBombardmentPlayer", "TriggeredManaFlareAttackPlayer", "TriggeredManaFlarePlayer",
    "TriggeredMoltenShowerPlayer", "TriggeredMoonbeamFromPowerChargePlayer", "TriggeredMountainsWakePlayer",
    "TriggeredSevirasWrathBeamPlayer", "TriggeredStaticShocksAttackPlayer", "TriggeredStaticShocksPlayer",
    "TriggeredSupportDismemberPlayer", "TriggeredSupportGougePlayer", "TriggeredThunderousImpactPlayer",
    "TriggeredToxicPustuleOnPoisonPlayer", "TriggeredVolcanicEruptionPlayer", "UniqueBreachLightningBoltPlayer",
    "UniqueDuskVigilTriggeredBlazingClusterPlayer", "UniqueEarthboundTriggeredSparkPlayer", "ValakosChargePlayer",
    "VividStampedePlayer", "WeaponmasterTriggeredBladePillarPlayer",
    # heralds, Surges, storms and explosions fed by an amount (`combat.event_rules`)
    "AmazonTriggerElementalSurgePlayer", "ByrnabasTornadoColdPlayer", "ByrnabasTornadoLightningPlayer",
    "ChaosSpearTriggerChaosSurgePlayer", "CorpsewadeCorpseCloudPlayer", "GeminiSurgePlayer", "HeraldOfAshPlayer", "HeraldOfBloodPlayer", "HeraldOfIcePlayer",
    "HeraldOfThunderPlayer", "PlagueBurstPlayer", "ReleaseToxinsPlayer", "TriggeredBattershoutExplosionPlayer",
    "TriggeredBloodMoonCrystalPlayer", "TriggeredFieryDeathPlayer", "TriggeredHaemocrystalsPlayer",
    "TriggeredSplinterExplosionHardyTotems", "UniqueAtziriHeraldPlayer", "UniqueHeraldOfAshPlayer", "UniqueHeraldOfIcePlayer",
    "UniqueHeraldOfThunderPlayer",
    "TriggeredSoulbreakerPlayer", "TriggeredSupportFrozenSpiteIceFragmentPlayer", "TriggeredSupportSplinteringIceIceFragmentSpellPlayer",
    "TriggeredSupportSplinteringIceIceFragmentAttackPlayer",
    # skills another skill releases (`combat.granted_rules`)
    "ApocalypseFirePlayer", "ApocalypseLightningPlayer", "ArcticArmourPlayer", "ArohonguiBloodMoonFragmentsPlayer",
    "BlessingOfLunarisBeamSpellPlayer", "BriarpatchPlayer", "ChargedStaffShockwavePlayer", "FlamewalkerPlayer", "HarbingerOfMadnessPlayer",
    "LivingLightningZapSpell", "LivingLightningZapSpellTwo", "RadiancePlayer", "SerpentBearerNovaPlayer", "ShadowAssaultShadeStabPlayer",
    "ShardOfWinterFragmentsPlayer", "ShatteringPalmExplosionPlayer", "SlicingWindsShockwavePlayer", "SpiritOfNgamahuSpell", "SpiritsOfSoleraiSpell",
    "StaggeringPalmProjectilePlayer", "TriggeredArcticTombPlayer", "TriggeredBladePillarPlayer", "TriggeredBladePillarPlayerHighLimit",
    "TriggeredBurningRunesPlayer", "TriggeredFrostflamePlayer",
    # attacks released by another skill
    "EscapeShotIceFragmentPlayer", "HonourboundBladeShockwavePlayer", "IceTippedArrowsIceFragmentPlayer",
    "TemperWeaponCombustionPlayer", "TriggeredChargedflamePlayer", "TriggeredIntimidateShockwavePlayer",
    "TriggeredViperStrikeNovaPlayer", "TriggeredWindDancerPlayer", "WalkingCalamityMeteorPlayer",
    "WolfLunarBlessingBeamAttackPlayer"})
# Scored, but the delivery model has no radius for the stat set that deals the damage: its geometry stats are not claimed.
NO_GEOMETRY = frozenset({
    "ArcticArmourPlayer", "EscapeShotIceFragmentPlayer", "TriggeredChargedflamePlayer", "LivingLightningZapSpell", "LivingLightningZapSpellTwo", "ShadowAssaultShadeStabPlayer", "TriggeredFrostflamePlayer",
    "AmazonTriggerElementalSurgePlayer", "CloudOfVipersAttackPlayer", "CloudOfVipersSpellPlayer", "CorpsewadeCorpseCloudPlayer",
    "ElementalStormPlayer",
    "EternalScreamsPlayer", "GeminiSurgePlayer", "ReleaseToxinsPlayer", "TriggeredCatalysingDischargePlayer", "ValakosChargePlayer"})
# Scored without the hit path: no layout, so no geometry stat is claimed either.
NO_LAYOUT = frozenset({*ev.ONLY_UNSCALED, "HeraldOfAshPlayer", "UniqueHeraldOfAshPlayer"})
# Geometry stats the layout does not use for a skill (`check_triggered_skills.undelivered` changes each of them and sees no hit gained or lost).
_SECOND, _FIRST = "active_skill_base_secondary_area_of_effect_radius", "active_skill_base_area_of_effect_radius"
NOT_DELIVERED = {
    **{e: (_SECOND,) for e in ("ByrnabasTornadoColdPlayer", "ByrnabasTornadoLightningPlayer", "BlessingOfLunarisBeamSpellPlayer", "WolfLunarBlessingBeamAttackPlayer", "TriggeredAcceleratedGrowthOnDrenchPlayer",
                               "TriggeredDeadlyResolvePlayer", "TriggeredExplosiveGrowthPlayer", "TriggeredExplosiveGrowthPlayerTwo", "TriggeredLunarBombardmentPlayer",
                               "TriggeredMoonbeamFromPowerChargePlayer", "TriggeredSevirasWrathBeamPlayer")},
    **{e: (_FIRST,) for e in ("IceTippedArrowsIceFragmentPlayer", "ArohonguiBloodMoonFragmentsPlayer", "ShardOfWinterFragmentsPlayer", "TriggeredSupportFrozenSpiteIceFragmentPlayer",
                              "TriggeredSupportSplinteringIceIceFragmentSpellPlayer", "TriggeredSupportSplinteringIceIceFragmentAttackPlayer", "TriggeredFleshChunksOnKillPlayer", "TriggeredIceFragmentsOnHitPlayer", "TriggeredMoltenShowerPlayer", "TriggeredSupportDismemberPlayer",
                              "TriggeredSupportGougePlayer", "TriggeredVolcanicEruptionPlayer")},
    "StaggeringPalmProjectilePlayer": ("base_number_of_projectiles",), "ElementalExpressionTriggeredPlayer": (_FIRST, "base_number_of_projectiles"), "TrapConduitBeamPlayer": ("number_of_chains",),
    "TriggeredExplosiveRetreatPlayer": (_FIRST, _SECOND), "UniqueDuskVigilTriggeredBlazingClusterPlayer": (_FIRST, "number_of_chains")}
UNUSED_WHY = "not covered yet: no hit of the declared layout depends on it for this skill"
CHASE_WHY = "not covered yet: the range in which the tornado looks for an enemy to chase (0x1e55600); its movement is not modelled"
ASH_WHY = "only checks the declared mean Overkill: the share of the kills that reach the threshold is declared"
MANA_WHY = "the Mana left at a trigger is declared: what each trigger takes is not paid from the pool"


READER = trd.READER
FLAGS = trd.ON_OFF | frozenset(trd.SWITCHES.values()) | frozenset(trd.LINKED.values())
FLAG_WHY = "rule flag: the triggered skill model recognises the trigger by it and consumes no number"


def verdict(rule, keys=()):
    """(status, reason) of what one rule's rate rests on, and the damage of a skill with the stats `keys`."""
    if rule.event == "surge":
        return "modeled_declared", "the rate of the charges spent or the reloads that fill it is declared"
    amounts = sorted({row[0] for table in (ev.SCALED, ev.UNSCALED) for s, row in table.items() if s in keys} | ({"overkill"} if ev.IGNITES in keys else set()))
    if amounts and rule.event not in trd.DECLARED:
        return "modeled_declared", f"the amount its damage is a share of ({', '.join(amounts)}) is declared"
    if rule.event in trd.DECLARED or rule.other:
        return "modeled_declared", f"the rate of the event ({rule.event}) is declared"
    return "modeled", ""


def _keys(part):
    return {*part["constants"], *part["implicit"], *part["levels"]}


def _rule_stats(snapshot, effect, support=None):
    """The trigger stats of a skill a rule reads: its own, else those of what grants it."""
    entry = snapshot["effects"][effect]
    own = {s for p in entry["parts"] for s in _keys(p) if s in trd.RULES}
    if own:
        return own, set()
    if support is not None:
        return set(), {s for s in _keys(snapshot["supports"][support]) if s in trd.RULES}
    given = {s for g in entry["grants"] for s in g["stats"]} | {trd.LINKED.get(effect)}
    return set(), {s for s in given if s in trd.RULES}


def _numbers(entry, granting):
    """The stats of the stat sets `granting` and of the skill's own that the rate, the hits per trigger and the damage read (choices
    2 to 4). A limit the cooldown keeps out of reach changes nothing and is left out."""
    keys = set().union(*(_keys(p) for p in entry["parts"]))
    out = {s for s in keys if trd._WEAPON_DAMAGE.match(s)} | keys & {
        *trd.POOL_DAMAGE, *trd.TICKS, trd.FINAL_VS_UNIQUE, trd.ALWAYS_HIT, trd.DAMAGE_THRESHOLD, trd.FINAL_PER_ARMOUR,
        *ev.UNSCALED, ev.IGNITES, ev.ALWAYS_IGNITE, ev.ONE_PROJECTILE}
    if keys & set(ev.UNSCALED) and not any(trd._WEAPON_DAMAGE.match(s) for s in keys):
        out.discard(trd.ALWAYS_HIT)  # damage without the hit path: taken to hit in any case
    level = entry["levels"][-1]
    ms, _ = entry["cooldown"].get(str(level), (0, 0))
    lasts = trd.stat_value(entry["parts"], trd.DURATION, level)
    for stat in trd.LIMITS:
        n = trd.stat_value([*entry["parts"], *granting], stat, level)
        if n and lasts and n * ms < lasts:
            out |= {stat, trd.DURATION}
    if any(trd.TICKS[s] == trd.DURATION for s in out & set(trd.TICKS)):
        out.add(trd.DURATION)
    return out


def _granted(snapshot, effect):
    """(the claim of a skill of `granted_rules`, {stat of the skill that releases it: [status, reason]})."""
    from ..catalog.granted_effects import OWNERS
    entry, rule, (status, why) = snapshot["effects"][effect], gr.RULES[effect], gr.verdict(effect)
    keys = set().union(*(_keys(p) for p in entry["parts"]))
    read = {*rule.read, *(s.format(k) for s in gr.SECONDARY for k in ("physical", "fire"))}
    claim = {"status": status, "reason": why, "geometry": effect not in NO_GEOMETRY | NO_LAYOUT and not rule.ignites, "hit": not rule.ignites, "stats": sorted(read & keys), "partial": {},
             "undelivered": {s: UNUSED_WHY for s in NOT_DELIVERED.get(effect, ())}, "flags": [], "granted": True}
    owner = snapshot["owners"].get(OWNERS.get(effect))
    held = set().union(*(_keys(p) for p in owner["parts"])) if owner else set()
    return claim, {s: [status, why] for s in sorted((read & held) - keys)}


def modeled(snapshot):
    """{"skills": {effect: {"status", "reason", "geometry", "stats": own stats read as numbers}}, "supports": {support: {stat: [status,
    reason]}}, "mods": {stat of a modifier or passive: [status, reason]}} for the skills in `VERIFIED`."""
    skills, supports, mods, owners = {}, {}, {}, {}
    order = ("modeled", "modeled_declared", "partial", "missing")

    def add(table, stat, got):  # a stat several skills read takes the worst of them
        got = ("missing", FLAG_WHY) if stat in FLAGS else got
        if stat not in table or order.index(got[0]) > order.index(table[stat][0]):
            table[stat] = list(got)

    for effect in sorted(VERIFIED & set(snapshot["effects"])):
        if effect in gr.RULES:
            from ..catalog.granted_effects import OWNERS
            skills[effect], read = _granted(snapshot, effect)
            for stat, got in read.items():
                add(owners.setdefault(OWNERS[effect], {}), stat, got)
            continue
        entry = snapshot["effects"][effect]
        keys = set().union(*(_keys(p) for p in entry["parts"]))
        verdicts, stats = [], set()
        for support in [g["id"] for g in entry["grants"] if g["kind"] == "support"] or [None]:
            part = (snapshot["supports"][support],) if support else ()
            own, given = _rule_stats(snapshot, effect, support)
            got = verdict(trd.RULES[min(own or given or {ev.PRIMARY_INTERVAL})], keys)
            given |= set(ev.SURGE_SETS.get(effect, ()))  # what fills a Surge
            if any(pool == "Mana" for s, (pool, _) in trd.POOL_DAMAGE.items() if s in keys):
                got = ("partial", MANA_WHY)
            verdicts.append(got)
            numbers = _numbers(entry, part)
            stats |= (own | numbers) & keys
            read = {x for s in given for x in (s, trd.MIN_INTERVAL.get(s), *trd.STAGES.get(s, ())) if x}
            for s in read | (numbers & _keys(part[0]) if part else set()):
                add(supports.setdefault(support, {}) if support else mods, s, got)
        status, why = max(verdicts, key=lambda v: order.index(v[0]))
        for switch in (trd.SWITCHES.get(effect), trd.LINKED.get(effect)):
            if switch:
                add(mods, switch, (status, why))
        skills[effect] = {"status": status, "reason": why, "geometry": effect not in NO_GEOMETRY | NO_LAYOUT, "hit": effect not in NO_LAYOUT, "stats": sorted(stats - FLAGS - {ev.ASH}),
                          "partial": {ev.ASH: ASH_WHY} if ev.ASH in stats else {},
                          "undelivered": {s: CHASE_WHY if ev.CHASE in keys else UNUSED_WHY for s in NOT_DELIVERED.get(effect, ())},
                          "flags": sorted(stats & FLAGS)}
    # A support or modifier that also grants a skill the model refuses: its stats are read for some of their cases only.
    for effect, entry in sorted(snapshot["effects"].items()):
        why = trd.REFUSED.get(effect, trd.NO_HIT if "Hit" not in entry["types"] else "not scored")
        if effect in VERIFIED or why == trd.UNUSED:
            continue
        for g in entry["grants"]:
            table = supports.get(g["id"], {}) if g["kind"] == "support" else mods
            for s in set(table) & (set(table) if g["kind"] == "support" else set(g["stats"])):
                add(table, s, ("partial", f"not read for every skill it triggers: {effect} is refused ({why})"))
    return {"skills": skills, "supports": supports, "mods": mods, "owners": owners}


def skill_stat(claim, stat, hit, delivered):
    """(status, reader, reason) of a stat of a scored skill. hit: {stat: reader} of what the scorer's models read from any skill; only the
    damage, conversion and geometry stats of it are read for a triggered skill. delivered: {stat: (reader, reason)} of what the
    delivery model reads in a case only. A stat the hit path reads is no better known than the rate it is multiplied by."""
    from ..catalog import damage_levels, skill_conversions, skill_geometry
    if stat in claim["stats"]:
        return claim["status"], READER, claim["reason"]
    if stat in claim.get("flags", ()):
        return "missing", "", FLAG_WHY
    if stat in claim.get("partial", ()):
        return "partial", READER, claim["partial"][stat]
    if stat in claim.get("undelivered", ()):
        return "missing", "", claim["undelivered"][stat]
    geometry = stat in skill_geometry.STATS_4 + skill_geometry.FLAGS
    damage = stat in damage_levels._STAT or stat in skill_conversions.STAT_MAP or stat == skill_conversions.AREA_STAT
    if stat in hit and claim.get("hit", True) and (damage or (geometry and claim["geometry"])):
        return claim["status"], f"{READER}: {hit[stat]}", claim["reason"]
    if stat in delivered and claim["geometry"]:
        return "partial", *delivered[stat]
    return "missing", "", "not read by the triggered skill model"
