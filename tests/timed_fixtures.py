from pob2opt.domain.identity import content_hash

ROW = {"cast_us": 1_000_000, "attack_time_raw": 0, "attack_speed_multiplier_raw": 0,
       "cooldown_us": 0, "stored_uses": 0, "cooldown_paused_while_active": False,
       "cooldown_group_raw": 66, "cooldown_bypass_raw": 5}
MANA = {"type_row": 0, "type_id": "Mana", "amount": 3, "divisor": 1}
RATE = {"type_row": 1, "type_id": "ManaPerMinute", "amount": 600, "divisor": 60}
LIMIT = 10_000_000


def build(comps=(MANA,), cast_us=500_000, extra_row=None, tamper=None):
    cost = {"schema": "catalog.skill_costs/1", "patch_verified": False, "sources": {"steam_build": "fixture"},
            "links": [{"effect_row": 0, "effect_id": "fire", "support": False}],
            "levels": [{"effect_id": "fire", "effect_row": 0, "level": 1, "level_row": 7,
                        "components": [dict(c) for c in comps]}]}
    cost["levels_sha256"] = content_hash(cost["levels"])
    ch = content_hash(cost)
    row = {**ROW, "effect_id": "fire", "effect_row": 0, "level": 1, "level_row": 7,
           "cast_us": cast_us}
    tim = {"schema": "catalog.skill_timing/1", "sources": {"steam_build": "fixture"}, "cost_snapshot_sha256": ch,
           "levels": [row] + ([extra_row] if extra_row else [])}
    if tamper:
        tamper(tim)
    tim["levels_sha256"] = content_hash(tim["levels"])
    profiles = {"schema": "catalog.action_profiles/1", "sources": cost["sources"],
                "profiles": [{"effect_row": 0, "effect_id": "fire", "active_row": 1,
                              "active_id": "a", "gem": True, "manual": True, "tags": ["Spell"]}]}
    return cost, ch, tim, content_hash(tim), profiles, content_hash(profiles)


def with_tags(args, *tags):
    profiles = args[-2]
    profiles["profiles"][0]["tags"] = list(tags)
    return (*args[:-1], content_hash(profiles))
