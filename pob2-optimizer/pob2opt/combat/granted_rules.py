"""Rules of the skills another skill of the build releases (#329): companions of an active gem, skills the client does not type as
Triggered, and skills whose damage is stored first. `catalog.granted_effects` reads them, `evaluation.granted_score` applies the rules.

Client facts: the stats and their values, the client's texts and the functions named by RVA (build 27491293). **Model choices** (spec:
docs/specs/granted-skills.md):

1. What the build does not state is a named input. An event or an amount has to be declared. A share of the time (a buff the player keeps up)
   has a default, `HALF`, or the share its duration and cooldown give; the result names it in both cases.
2. The time the player spends on the skill that gives the buff is not taken off the source.
3. One of several projectiles, beams, fragments or swords of a release hits the scored target.
4. A release with a cooldown waits for the cooldown and then the mean time to the next event (Poisson): how the uses fall against the
   cooldown is not known, and a fixed pace would make a faster build lose releases at some speeds.
5. Where the client does not say how fast a released creature acts, its spell's cast time is the pace.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from .warcries import CAP, PER_X

HALF = Fraction(1, 2)
POWER = {"normal": 1, "magic": 2, "rare": 5, "unique": 20}  # KeywordPopups Power (docs/specs/resources.md)
VOLATILE_US = 500000  # Volatile Ice hits every half second until the Ignite ends (frostflame_nova.csd)
STRIKES = 3  # Shadow Assault: every third strike is the Final Strike (its description)


@dataclass(frozen=True)
class Grant:
    """event: of `triggered.DERIVED` or a declared one. needs: client types the source must have. source: the source has to be one of these
    skills. bars: it must not be one of these. other: a support grants it, and the supported skill need not be the source. rarity: the enemies
    it works on. share: the name of a share of the time (`TriggeredScenario.state_uptime`) and its default (None: worked out). chance: a fixed chance per event. parts: ((stat set, hits per trigger), ...). amount: the declared amount its
    damage or its rate rests on. once: at most one release per use of the source. count: the stat that says how many attacks a use of the owner Empowers: the default share is
    that count over the uses the source makes until the owner is back. weapons: the main hand the source must have. ignites: it deals no hit but an Ignite of that hit. read: the stats the rate and the damage read.
    assumes: the assumptions the number rests on. gaps: what the skill also does."""

    event: str
    needs: tuple = ()
    source: tuple = ()
    other: bool = False
    bars: tuple = ()
    rarity: tuple = ()
    share: tuple = ()
    chance: Fraction = Fraction(1)
    parts: tuple = ((1, 1),)
    amount: str = ""
    once: bool = False
    count: str = ""
    weapons: tuple = ()
    ignites: bool = False
    read: tuple = ()
    assumes: tuple = ()
    gaps: tuple = ()


INTERVAL, FREQUENCY = "unleash_the_elements_base_trigger_frequency_ms", "unleash_the_elements_trigger_frequency_+%"  # 0x27c1420
PULSES = "unleash_static_field_number_of_pluses"
METEOR, LARGE = "walking_calamity_spawn_meteor_every_ms", "walking_calamity_large_meteor_every"
DURATION = "base_skill_effect_duration"
PER_RAGE = "skill_lunar_blessing_extend_buff_by_X_ms_per_rage"
THRESHOLD = "shattering_palm_debuff_damage_threshold"
SOLERAI = "base_number_of_spirits_of_solerai_allowed"
BOLTS, ATTACKS = "base_number_of_living_lightning_allowed", "living_lightning_maximum_number_of_attacks"
ARMOUR_STAGE, ARMOUR_STAGES = "base_active_skill_buff_stack_gain_frequency_ms", "maximum_number_of_arctic_armour_stationary_stacks"
TOMB_STAGE, TOMB_STAGES = "arctic_tomb_stages_gained_every_x_ms", "arctic_tomb_maximum_number_of_stages"
TOMB_LOW, TOMB_HIGH = "arctic_tomb_minimum_added_cold_damage_per_stage", "arctic_tomb_maximum_added_cold_damage_per_stage"
SECONDARY = ("secondary_minimum_base_{}_damage", "secondary_maximum_base_{}_damage")
PER_POWER = "harbinger_of_madness_damage_+%_final_per_power_of_source_enemy"
VENOM_CAP = "serpent_bearer_maximum_stored_poison_damage"
PATCH_EVERY, STORED_CAP = "briarpatch_ground_creation_delay_ms", "briarpatch_maximum_stored_physical_damage"
WIND_STAGE, WIND_STAGES = "wind_dancer_stages_gained_every_x_ms", "wind_dancer_maximum_number_of_stages"
WIND_DAMAGE = "wind_dancer_damage_+%_final_per_stage"
ARROWS = "shearing_bolts_number_of_empowered_attacks"
OF_MANA = "support_burning_runes_base_fire_damage_equal_to_%_maximum_mana"

_ONE_OF = "each trigger picks one of the three elemental skills with equal chance (inferred)"
_STANDS = "the target stays where it lands"
_BUFF_TIME = "the time to use the skill that gives the buff"
_BYPASS = "the charge that gives it another use before its cooldown ends"
_FIRST_HIT = "the first hit comes 0.5 s after the Ignite starts (inferred)"
_FRAGMENTS = ("one of the fragments fired together damages an enemy (client keyword Fragment)", _STANDS)
_PACE = "how fast it casts is not in the client data: one cast per cast time of its spell (inferred)"
_FRAGMENT = dict(event="cold_infusion_consumed", needs=(), assumes=_FRAGMENTS)
_ON_USE = dict(event="use", assumes=_FRAGMENTS)
_PILLAR = dict(event="use", assumes=("one blade of a use hits the target as it erupts",), gaps=("the lightning its charged blades fire (stat set 2)",))

RULES = {
    "ApocalypseFirePlayer": Grant("interval", share=("apocalypse", HALF), chance=Fraction(1, 3), read=(INTERVAL,), assumes=(_ONE_OF, _STANDS), gaps=(_BUFF_TIME,)),
    "ApocalypseLightningPlayer": Grant("interval", share=("apocalypse", HALF), chance=Fraction(1, 3), parts=((1, PULSES), (2, 1)), read=(INTERVAL, PULSES),  # 0x1e3a430
                                       assumes=(_ONE_OF, _STANDS), gaps=(_BUFF_TIME,)),
    "WalkingCalamityMeteorPlayer": Grant("interval", needs=("Bear",), share=("walking_calamity", HALF), parts=((2, 1),), read=(METEOR, LARGE),
                                         assumes=("the large meteors fall on the target (inferred)",), gaps=("the small meteors, whose place is not in the client data", _BUFF_TIME)),
    "BlessingOfLunarisBeamSpellPlayer": Grant("hit", needs=("Cold", "Spell"), share=("blessing_of_lunaris", None), read=(DURATION,),
                                              assumes=("one of the beams strikes the target",), gaps=(_BUFF_TIME,)),
    "WolfLunarBlessingBeamAttackPlayer": Grant("hit", needs=("Melee", "Attack", "Wolf"), share=("lunar_blessing", None), read=(DURATION, PER_RAGE),
                                               assumes=("one of the beams strikes the target",), gaps=(_BUFF_TIME,)),
    "ShatteringPalmExplosionPlayer": Grant("ice_coating", read=(THRESHOLD,), assumes=("the source deals the damage that shatters the ice",)),
    "ChargedStaffShockwavePlayer": Grant("use", needs=("Attack",), bars=("ChargedStaffPlayer",), share=("charged_staff", HALF), assumes=("the target is in the shockwave",), gaps=(_BUFF_TIME,)),
    "SlicingWindsShockwavePlayer": Grant("use", needs=("Attack",), bars=("SlicingWindsPlayer",), share=("slicing_winds", HALF), assumes=("the target is in the shockwave",),
                                         gaps=("the Wind Blades it applies", _BUFF_TIME)),
    "StaggeringPalmProjectilePlayer": Grant("hit", needs=("Attack",), bars=("StaggeringPalmPlayer",), share=("staggering_palm", HALF), assumes=("the projectile hits the target",), gaps=(_BUFF_TIME,)),
    "ShadowAssaultShadeStabPlayer": Grant("use", source=("ShadowAssaultPlayer",), chance=Fraction(1, STRIKES), amount="shades"),
    "ArohonguiBloodMoonFragmentsPlayer": Grant(**{**_FRAGMENT, "source": ("ArohonguiBloodMoonPlayer",)}),
    "ShardOfWinterFragmentsPlayer": Grant(**{**_FRAGMENT, "source": ("ShardOfWinterPlayer",)}),
    "TriggeredBladePillarPlayer": Grant(**_PILLAR, source=("EarthrendPlayer", "BladePlungePlayer")),
    "TriggeredBladePillarPlayerHighLimit": Grant(**_PILLAR, source=("RainOfSteelPlayer",)),
    "TriggeredFrostflamePlayer": Grant("ignited", assumes=(_FIRST_HIT,)),
    "TriggeredChargedflamePlayer": Grant("ignited", assumes=(_FIRST_HIT,)),
    "EscapeShotIceFragmentPlayer": Grant(**_ON_USE, source=("EscapeShotPlayer",)),
    "IceTippedArrowsIceFragmentPlayer": Grant("hit", needs=("Attack", "Projectile"), weapons=("Bow", "Spear"), once=True, count=ARROWS, share=("ice_tipped_arrows", None), read=(ARROWS,), assumes=_FRAGMENTS,
                                              gaps=("the conversion to Cold Damage of the Empowered attack", _BYPASS, _BUFF_TIME)),
    "TriggeredViperStrikeNovaPlayer": Grant("hit", needs=("Attack", "Melee"), once=True, share=("virulent_burst", HALF), assumes=("the target is in the burst",),
                                            gaps=("how often an Ambush or a dash gives its few Empowered attacks",)),
    "TriggeredIntimidateShockwavePlayer": Grant("hit", needs=("Attack", "Melee"), once=True, count=PER_X, share=("intimidate", None), read=(PER_X, CAP),
                                                assumes=("the target is in the shockwave",), gaps=(_BYPASS, _BUFF_TIME)),
    "TemperWeaponCombustionPlayer": Grant("hit", needs=("Attack",), once=True, share=("temper_weapon", HALF), assumes=("the target is in the explosion", "an attack combusts at most once (inferred)"),
                                          gaps=("the time to channel its strikes, each of which Empowers a few attacks up to a limit",)),
    "HonourboundBladeShockwavePlayer": Grant("use", needs=("Attack", "Strike"), share=("honourbound", HALF), assumes=("the target is in the wave",),
                                             gaps=("the Valour each Empowered attack spends, and how fast the build gains it",)),
    "TriggeredWindDancerPlayer": Grant("hit_taken", read=(WIND_STAGE, WIND_STAGES, WIND_DAMAGE), assumes=("the target is within the burst", "the stages come at a steady pace"),
                                       gaps=("the Evasion its stages give, which lets fewer hits land",)),
    "ArcticArmourPlayer": Grant("hit_taken", share=("melee_hits_taken", HALF), read=(ARMOUR_STAGE, ARMOUR_STAGES), assumes=("the target is the enemy that hits",)),
    "TriggeredArcticTombPlayer": Grant("hit_taken", read=(TOMB_STAGE, TOMB_STAGES, TOMB_LOW, TOMB_HIGH), assumes=("the target is within the burst", "the stages come at a steady pace")),  # 0x27cd890, 0x26703b0
    "HarbingerOfMadnessPlayer": Grant("hit", needs=("Melee", "Attack"), rarity=("rare", "unique"), read=(PER_POWER,), assumes=("the apparition reaches the target",),
                                      gaps=("the apparitions of enemies you kill, and the share of their Life they deal",)),
    "SerpentBearerNovaPlayer": Grant("sprint_end", amount="venom", read=(VENOM_CAP,), gaps=("the Necrotic Poison it applies",)),
    "BriarpatchPlayer": Grant("spell_use", amount="briarpatch_stored", read=(PATCH_EVERY, STORED_CAP),
                              gaps=("the hits on an enemy that moves over the ground", "the Thorns modifiers that apply to it")),  # 0x26bf9c0
    "SpiritsOfSoleraiSpell": Grant("spirits", needs=("Fire", "Spell"), read=(SOLERAI, DURATION), assumes=(_PACE, "the spirits reach the target")),
    "SpiritOfNgamahuSpell": Grant("spirits", needs=("Fire", "Spell"), share=("ancestral_boost", HALF), read=(DURATION,), assumes=(_PACE, "the spirits reach the target", "one spirit at a time: the client data states no limit for it (inferred)")),
    **{name: Grant("bolts", needs=("Lightning",), read=(BOLTS, ATTACKS), assumes=(_PACE, "every bolt passes through the target"))
       for name in ("LivingLightningZapSpell", "LivingLightningZapSpellTwo")},
    "FlamewalkerPlayer": Grant("contact", share=("on_ignited_ground", HALF), ignites=True),
    "RadiancePlayer": Grant("contact", share=("in_radiance", HALF), ignites=True),
    "TriggeredBurningRunesPlayer": Grant("runic_inscription", other=True, ignites=True, read=(OF_MANA,), gaps=("the time the ground stays, during which it Ignites again",)),
}
# Client types Triggered and Herald allow a released use; these have neither.
UNTYPED = frozenset({"ArcticArmourPlayer", "BriarpatchPlayer", "ChargedStaffShockwavePlayer", "FlamewalkerPlayer", "HarbingerOfMadnessPlayer", "LivingLightningZapSpell",
                     "LivingLightningZapSpellTwo", "RadiancePlayer", "ShadowAssaultShadeStabPlayer", "SlicingWindsShockwavePlayer", "SpiritOfNgamahuSpell",
                     "SpiritsOfSoleraiSpell", "StaggeringPalmProjectilePlayer", "TriggeredSoulbreakerPlayer"})
DECLARED = ("cold_infusion_consumed", "ice_coating", "sprint_end", "spell_use", "runic_inscription")  # events the caller names
USED = "the player uses it: its use takes time off the source, which this score does not share out"
MISSING = {  # skills of no snapshot here, and why
    "ApocalypseColdPlayer": "not covered yet: its chunks fall at random points of its area (0x1e39150), and how many hit one target is not modeled",
    "BitterDeadPlayer": f"{USED}. Its damage over time: list it in the dot_skills of score_dot",
    "ChayulaCloneBodySwapPlayer": USED, "ChayulasGraspPlayer": USED, "SeismicCryPlayer": USED, "WolfArcticHowlPlayer": USED,
    "FreezingWordPlayer": "no gem of the client holds it",
    "FulminationPlayer": "not covered yet: it hits the other Shocked enemies near the target, whose states no layout declares",
    "HeartOfIcePlayer": "it deals no damage of its own", "HydraPlayer": "it deals no damage of its own",
    "IronWardNovaPlayer": f"{USED}. Its damage is what the buff stored",
    "PlagueBearerNovaPlayer": f"{USED}. Its damage is what the buff stored",
    "PlaytestSpell": "a playtest gem",
    "RunicTemperingPlayer": "not covered yet: it deals Thorns damage, and when a plate answers a hit is not read",
    "SoulforgedArrowsReservationPlayer": "not covered yet: a reservation that stores arrows for Bow skills, without a buff rule",
    **{name: "not covered yet: the skill that releases it spends Runic Ward, a cost the score does not read"
       for name in ("AscendancyFragmentsOfThePastFragmentPlayer", "FragmentsOfThePastFragmentPlayer")},
    "AncestralCryProjectilePlayer": "not covered yet: its projectiles land around the struck enemy, and whether one reaches it is not modeled",
    "AncestralCryShockwavePlayer": "not covered yet: its trigger is a step while travelling, and the distance per step is not read",
    "ArcaneParryExplosionPlayer": "not covered yet: its trigger is a Parry with a full charge, without a rule for how fast it charges",
    "ArchonOfChayulaTornadoPlayer": "not covered yet: a tornado that chases enemies, without a rule for how long it is on one",
    "BloodhoundsMarkExplosionPlayer": "not covered yet: its damage grows with the Heavy Stun buildup the Mark took from Blood Loss, without a rule",
    "BloodstalkerProjectilePlayer": "not covered yet: its trigger is the death of the chosen Prey, and it then hits the other marked enemies",
    "BrinerotArcingLightningPlayer": "not covered yet: its trigger is an attack through the thrown weapon, without a rule for the weapon that is away",
    "CulturalBannerKaruiStonePlayer": "not covered yet: its trigger is a Warcry near the stones of a placed Banner, without a rule",
    "CulturalBannerMarakethWhirlwindPlayer": "not covered yet: its trigger is walking into the whirlwind of a placed Banner, without a rule",
    "ExplodeShadowIllusionPlayer": "not covered yet: its trigger is an enemy that destroys the Shade of a dodge roll, without a rule",
    "ExplodeShadowIllusionSprintingPlayer": "not covered yet: its trigger is a hit taken while Sprinting, without a rule",
    "ExplodeVoidIllusionPlayer": "not covered yet: its trigger is an enemy that destroys the Shade of a dodge roll, without a rule",
    "FortifyingCryShockwavePlayer": "not covered yet: it hits with the Armour of the shield, which the score of a triggered skill does not read",
    "InfernalCryCorpseExplosionPlayer": "not covered yet: it explodes the corpse of an enemy near the target, and its damage per Power of that enemy has no rule",
    "MagmaSprayPlayer": "not covered yet: it hits with the Armour and Evasion of the shield, which the score of a triggered skill does not read",
    "MutewindTempestSnowballPlayer": "not covered yet: its trigger is an attack through the thrown weapon, without a rule for the weapon that is away",
    "RedbladeForgeEruptionPlayer": "not covered yet: its trigger is a Slam on the thrown weapon, without a rule for the weapon that is away",
    "RedbladeForgeFlarePlayer": "not covered yet: its trigger is a Strike near the thrown weapon, without a rule for the weapon that is away",
    "TriggeredTrailOfCaltropsPlayer": "not covered yet: its trigger is a dodge roll or a Travel Skill, without a rule for how many caltrops an enemy steps on",
    "TriggeredLightningDetonateDeadPlayer": "not covered yet: the percent of the corpse's Life it deals is not in the client's data",
}
# The skill of the same gem that reserves Spirit, where it is not the released one.
HOLDERS = {"SpiritsOfSoleraiSpell": "SpiritsOfSoleraiPlayer", "TriggeredWindDancerPlayer": "WindDancerPlayer", "TriggeredFrostflamePlayer": "FrostflameReservationPlayer",
           "TriggeredChargedflamePlayer": "ChargedflameReservationPlayer"}
SHARES = tuple(sorted({g.share[0] for g in RULES.values() if g.share}))
AMOUNTS = {"shades": 1}  # the default of an amount that has one; the others are declared


def verdict(effect):
    """(status, reason) of the number of a skill, for the coverage map."""
    rule = RULES[effect]
    open_ = [*(x for x in rule.assumes if x.endswith("(inferred)")), *rule.gaps]
    if open_:
        return "partial", "not covered yet: " + "; ".join(open_)
    inputs = [*([f"the share of time {rule.share[0]!r}"] if rule.share else ()), *([f"the amount {rule.amount!r}"] if rule.amount else ()),
              *([f"the rate of {rule.event!r}"] if rule.event in DECLARED else ())]
    return ("modeled_declared", " and ".join(inputs) + " is declared or a named default") if inputs else ("modeled", "")


CONTACT = Fraction(1)  # Ignites a second of a place the target stands in; each deals the mean of its range, so any rate that keeps an Ignite up gives the same


# `virtual_total_limit_+` (0x275d7c0): each stat counts for a skill of one of these client types.
LIMITS = {"base_limit_+": (), "elemental_skill_limit_+": ("Fire", "Cold", "Lightning"), "fire_skill_limit_+": ("Fire",), "cold_skill_limit_+": ("Cold",),
          "lightning_skill_limit_+": ("Lightning",), "orb_skill_limit_+": ("Orb",), "storm_skill_limit_+": ("Storm",), "support_storm_skill_limit_+": ("Storm",),
          "fissure_skills_limit_+": ("Fissure",), "plant_skill_limit_+": ("Plant",), "hazard_skill_limit_+": ("Hazard",), "curse_skill_limit_+": ("AppliesCurse",)}
SHADES = 3  # the default Shade limit (client keyword Shade)
NO_CREATURES = ("you_cannot_have_non_golem_minions", "you_cannot_have_non_animated_minions", "you_cannot_have_non_spectre_minions")


def more_of(total, types):
    """`virtual_total_limit_+`. total: {stat: sum over the build}."""
    return sum(total.get(stat, 0) for stat, of in LIMITS.items() if not of or set(of) & set(types))


def shade_limit(total, types, helmet):
    """How many Shades there are at most (0x272e6e0)."""
    double = total.get("skill_has_double_limit") or total.get("shade_limit_doubled_while_no_helmet") and not helmet
    return max((SHADES + total.get("base_number_of_shades_limit_+", 0) + more_of(total, types)) * (2 if double else 1), 0)


def creature_limit(base, total, types):
    """How many Spirits of Solerai (0x275f7a0) or Living Lightnings (0x275fad0) there are at most."""
    if not base or any(total.get(s) for s in NO_CREATURES):
        return 0
    n = (base + more_of(total, types) + total.get("temporary_minion_limit_+", 0)) * (2 if total.get("skill_has_double_limit") else 1)
    return max(int(Fraction(n * (100 + total.get("temporary_minion_limit_+%_final_from_archon_of_undeath", 0)), 100)), 0)


def interval_us(ms, increase=0):
    """The time between two releases of Apocalypse after its frequency modifiers, rounded down to a millisecond (0x27c1420)."""
    if increase <= -100:
        raise ValueError("the trigger frequency must stay above zero")
    return max(int(Fraction(ms * 100, 100 + increase)), 1) * 1000


def buff_share(lasts_ms, cooldown_us):
    """The share of the time a buff with a cooldown is up when it is used as soon as it is back."""
    return min(Fraction(lasts_ms * 1000) / cooldown_us, Fraction(1)) if cooldown_us else Fraction(1)


def empowered_share(attacks, cooldown_us, uses):
    """The share of the source's uses that are Empowered: `attacks` of those it makes from one use of the owner to the next."""
    made = Fraction(uses) * cooldown_us / 10 ** 6
    return min(Fraction(attacks) / made, Fraction(1)) if made else Fraction(int(attacks > 0))


def ignites(hits, chance, lasts_s):
    """Ignites a second on a target that cannot be Ignited again until the Ignite ends: one per duration plus the wait for the next."""
    if not hits or not chance or not lasts_s:
        return Fraction(0)
    return 1 / (Fraction(lasts_s) + 1 / (Fraction(hits) * min(Fraction(chance), Fraction(1))))


def held_at_once(rate, lasts_s, limit):
    """How many creatures there are, of a rate of new ones that stay `lasts_s`: at most `limit`, where a new one takes the place of the oldest."""
    return min(Fraction(rate) * Fraction(lasts_s), Fraction(limit))


def bolts(rate, limit, attacks, pace_s):
    """Beams a second of creatures that act `attacks` times, once per `pace_s`, and then go."""
    return min(Fraction(rate) * attacks, Fraction(limit) / Fraction(pace_s))


def tomb(hits, stage_s, most):
    """(triggers a second, stages a trigger spends) of a barrier that gains a stage each `stage_s` up to `most` and loses all of them at a
    hit: hits are Poisson, a stage is lost when no hit came in the last `most` steps, and a hit without a stage does nothing."""
    if not hits:
        return Fraction(0), Fraction(0)
    x = float(hits) * float(stage_s)
    some, kept = -math.expm1(-x), -math.expm1(-x * most)
    return (Fraction(some) / Fraction(stage_s)).limit_denominator(10 ** 9), Fraction(kept / some).limit_denominator(10 ** 9)
