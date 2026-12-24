"""The two scorers to start from (#388): `standard`, with every finished model on, and `minimal`, the one the older records pin.

`standard(install, tools)` is the default of the scripts and of the coverage rules. It needs no hash from the caller: `HASHES` pins every snapshot
of Steam build 27615557, and `client_score.from_client` checks each against the client (a capture kept on this machine is used only with a pinned
hash and an unchanged client, `catalog.kept`; `fresh=True` reads everything again). A new model is on by default when its hash and its option are
added here and `scripts/check_standard_mode.py` passes.

What the mode does beyond turning the options on:

* a skill the minimal scorer gives a number keeps one when the open skills rules do not settle it; `Score.gaps["not_covered"]` names what is missing;
* a refusal says which kind it is (`Score.refusals`, `evaluation.refusals`);
* `score_triggered` takes None for its snapshot: the mode holds the triggered skills, the heralds and the skills an event sets off;
* the enemy level is the profile's when the build declares none (Leech Resistance, curse levels).

See docs/specs/standard-mode.md.
"""
from __future__ import annotations

from ..catalog import event_effects, granted_effects, kept, repeats, triggered_effects, weapon_needs
from ..combat.weapon_needs import Needs
from . import client_score

MODE = "standard/1"
MINIMAL = "minimal"
STANDARD = "standard"  # its name on a command line
# Arguments of `from_client`. "on-tree" refuses a node that is not on the passive tree; "connected" is stricter and refuses what the tree alone cannot
# judge (a jewel that opens a second start), so it stays a choice of the caller. "settled" counts a stat the defences read as read.
OPTIONS = {"supports": "v4", "passives": "v4", "round3": True, "mana": True, "tree": "on-tree", "links2": True, "defence_stats": True,
           "deployables": True, "hit_rules": True, "coverage": "settled",
           "support_wording": "721d2ab22b785f37b4f4ba33b829846172bc7a408b3f179c5cf03a761bfe729d"}
# SHA-256 of every snapshot, Steam build 27615557. cost to conversions are the captures made ready for deployed skills, which hold those of links2.
HASHES = {
    "cost": "3ab2db02853814e9f19269ffa5add6d63d36da6d054177a21d3388937358b855",
    "timing": "5d999f0883df7c744142189ebe2231e8104e3a98b11d988e2cd59927e540d3ab",
    "profile": "6c7592a3d41007f79c61367d9e099c6c3a3d1fcf2e494c964255a871a6cc0019",
    "damage": "14827f41ae2ea606f9ca225f73ff463082520e0bb6d6f639700aa51e914901d9",
    "conversions": "3a013eac90f5fa72b19449cf05f309cc60f1105862c6fa9a700893f4090b7772",
    "passives": "c665a109125b7ee65609a5542f638afca3f00fe0f1ef89d81cdd751b78a07db1",
    "gear": "2041852ca9b26637ac885b7ee27a152f3c1fa753f531fb5ea99334986d29da9c",
    "constants": "b5e3d608da8343f71c2c205802292c596f6350d05741032bc963bce2ca6e29c6",
    "class_base": "33133acfce5c5bb0e0f3ab57a3a462be491a8eb89971ee25921e8cd613c1f585",
    "armour": "61c6edb9b56ec1e48458da8c34884ee776041c0558ccf16ca876b7ba51e62979",
    "monsters": "14782cbc86c68b01d1776adb11aec4cb7083c70c9aa07e7f111857705e4faed3",
    "actions": "e57be4acc28751042ead0e0a8c198320f772646ec285967022906610541989a3",
    "ailments": "9a4fd5bfb9f5ac8edb6ef9c5bbd9fbfeb2d547462efbfa90da546299e0347121",
    "ascendancy": "7679307070836358a684c4d8c3f3ad6c6975ff45e311b285ccfa1e47c9568a20",
    "auras": "e02dd7db7c77011436b50586c18de787b58b0981d15fbcafce916d74bb31130b",
    "block": "bdab413da9afd2c85eb141bac4a9355718e716caa5e6d8d380c2fece926632d1",
    "buffs": "c56ae63de195ae0a58000a3742a622548e64fd513956d774d39aa4a662012d39",
    "charges": "38ee9657198e30ca4f24abb71b44f609d9b713cd1581f22eaa7ca4dde804d318",
    "conditions": "842e80100f9b6fa2c05b565c7e579a04fded651f298899300d528f0310ccc530",
    "curse_warcry": "310d722281bddfb1476d14e80ec09938f54ceb7cbd386ee2d7ee5da70e06759e",
    "damage_conversion": "c6fa9dff97200538cd2c826dfa632f9a2c20986fa873f023e71388ea824f469d",
    "darkness": "901bb90fcbe54df6faf30d94a5385758a73013c3a549a7642ed4260c4180743c",
    "debuffs": "456217a46329c4b6c558157e2e01e77c15d8981b57afc4ccc16200617993585f",
    "delivery": "f90edcdfab430c69181f926b2fc33d9b0ffa8b76e1122f781a890af9cce99c9a",
    "deployables": "a6e6be6f6dce730c17291150e88c399ddeb446be3dc2c44f17fa4eec39522203",
    "dot_rules": "bd0954297892e26ac4f1de428dad252441ef439411c3b941ea8d34fd0d9c4543",
    "dreamers_wrath": "5886199a0e1936194576703cddbfa65666ca954ee540669399f1431a7fe602f4",
    "durations": "d74cbc6365e92dba41bed26d2e246d829ede252d35424362bd2819ab727389d9",
    "elemental": "4b20e80f069700c0729e23a40187d69758012a07c8bacfced83fa98c6e332fe9",
    "enemy_states": "2800a1fb509f9f77affe4dde16bcc72e6ff957c5ad6df64b21cb7df158bd6479",
    "event_effects": "f705d9e5f94ddb5430b656326057078fa07eab047c41a8d10ffdb0d2015360c6",
    "granted_effects": "facf3d7361a2544240193f091c97f018be8303dc45a731c501250839572c97a9",
    "flasks": "f18e19b096819726a89ddaa39713e61b5923ad043c3c9a3697fca6fba9dacee8",
    "gems": "f9b020db32f286f87a73b8ed68e133e53db8cf23a660dce11d8df1ebd4145c28",
    "granted": "66878be35cd8509660df0cc5a47d90587dc823a277faba855ef556c3a8c650b3",
    "held_buffs": "cd771940e00daeacd288abc74f206b7410172e8059c41aada87148c6012e93f3",
    "item_properties": "079ad7c1be85fd3cb3fbbad14db7251523b5bc053e3a2cc355b68c0df1a6af50",
    "item_quality": "ea302bfb07056d83f9fbd0e2f6918ebb6152ae4cdfd811e13f40cd96988c9e5f",
    "jewels": "093d6027ba1ec5ca805758473668beb515a7f85c82a7afcc4dc5dd79dd8d5710",
    "keystones": "96ee8ec712630400362489c28d6527fcc631e2dedb440215b1d7f105b21ad7bb",
    "leech": "f83e4a922e84dc5955d49410f52fb8fd180d708a98f4709c4a3a10ec75e2395b",
    "mages_legacy": "779593a6ed17e95326d520c3a060ded836c146b4a44844981ef72a97ea09caae",
    "marks": "b6f0a2adbdd7c99aed0ea0cfe55c0fbb7df0b2289456d36cb388c80db716dc51",
    "minion_model": "99ab1eba69107a2f610a19e846b8458dd9f0c3fa05afa7445918f3077591f20b",
    "minion_monsters": "20f623763bec483bc6b95908e7ec6773b942b92e0b2b0e63695580459090c886",
    "minion_skills": "72a402d5a5ef964440dc10b2b36b592f70ae43efb8daac2b8173c1298faec7e8",
    "minions": "13b3c8ffd35da5585695df0cf3ac1bc30dd431e5e1e8019e70c8f04c34acf8c4",
    "movement": "50cd11ac43e4d800a9feb39876af07c6b3f347fecb505d8ca5dd8412070ee218",
    "open_skills": "1160610630aad1506d618b4c57e955c110ead948508f4b48d317cceff65d930e",
    "repeats": "15a9f79bb06f15e096e1a9db234223e83677eb3a3839b8d7d0e7b0c3d3a1f2a0",
    "resources": "927b6b88a78270ed812bd46e3b01f3d7a56d47f5abff541d1dba0bff0b083427",
    "skill_dot": "90fc283f4eb7061ac8e09bd2758c2d5d9534b8c1e6eeacb9feb1ee6bd910f935",
    "skill_geometry": "1a6683b16d3819feda85337007b69f061b16b9a771181946c85e729684a7afe6",
    "socketables": "272693a168647be2a7b3e18fc50ba773afcc2efee25f3c672b486403bb061148",
    "spirit": "868386e3da073406be37f170cf3f262b3767a8bcb0e616ff8a716039fa14b031",
    "stun": "e429c539989060111c197f3d10184055e05a6fbd71c389b642e9e22fdc5879d8",
    "support_effects": "8b36171684d86913af78ca11dfe3e648f24f9a797cc80a3155aa9bc3ac357244",
    "sustain": "c26042534ba785557c9a6b2b98073076ebe47d6685f85dfaccb8b98710955735",
    "triggered_effects": "1d2cad1e3605a7636ab5e10ac6e56eb5072b47b0655409769afc6d3275e0591e",
    "unique_jewels": "dc64856920242a83d0695b60410b9884ca996d80f1e35ef2ec1aa978d28d57c9",
    "uptime": "8da1af7988c870987c77eb434f9c01fa5ce2fc29d88667d8ca17e0e271087ee8",
    "weapon_needs": "66b09047d2649f6e4f1f68bd00e63e886fa1df9d710080fe3b0bc93845ea89ff",
}
OWN = {"repeats": repeats, "triggered_effects": triggered_effects, "event_effects": event_effects, "granted_effects": granted_effects,
       "weapon_needs": weapon_needs}  # snapshots the mode adds to those of `from_client`
# Read on the way to a pinned value, kept beside the others: the stat texts the support wording is built from.
TEXTS = ("05694888b3af68270737c1dbc30777815046f7117253fcc657e9916f68aead09", "92aba33162ba677afcf0c4ef6ad81577871f09daf3a8f13d659fdcbf133a0468")
# The minimal scorer: no option, the snapshots of the records of 2e216b1 (`scripts/check_client_score.py`, records digest cdcf7014...).
MINIMAL_HASHES = {
    "cost": "f5ae5fb6975fe34ec46c413f3fbc665ed22cac8e75210ac058e5208c8b88ec72",
    "timing": "52efb5a59dbf6c379f6981773ad88de326e1c1edb60f232a3054e2e208652d14",
    "profile": "919b7157e6f017c7442d8768e38527c71ebb8ba0474d0a03dabfa90afbb2a86b",
    "damage": "bb0e768f1c7c0affc58c39a0ca2eff045e3a1d31a05427c86d191cacd87e7349",
    "conversions": "5a22437f897763289c564b0c9dc3a23ed8bb9caf39627d1bdacc0f4a1f213908",
    "passives": "f8f012974e27126aef3b7b38fd2435d92c165f8bafdacf6a29a3660f152ec43c",
    "gear": "2041852ca9b26637ac885b7ee27a152f3c1fa753f531fb5ea99334986d29da9c",
    "constants": "cad35cfa66ce4821e286b5b8fe60118eb48e0feaa0d9ba512534fad31633784b",
    "class_base": "33133acfce5c5bb0e0f3ab57a3a462be491a8eb89971ee25921e8cd613c1f585",
    "armour": "61c6edb9b56ec1e48458da8c34884ee776041c0558ccf16ca876b7ba51e62979",
    "monsters": "14782cbc86c68b01d1776adb11aec4cb7083c70c9aa07e7f111857705e4faed3",
}


def standard(install, tools, threshold=client_score.THRESHOLD, *, tree=OPTIONS["tree"], fresh=False, reader=None):
    """The `ClientScorer` with every finished model on; its scores carry the pin ("mode", MODE)."""
    reader = reader or kept.Reader(install, (*HASHES.values(), *TEXTS), fresh=fresh)
    scorer = client_score.from_client(install, tools, HASHES, threshold, read=reader, **{**OPTIONS, "tree": tree})
    own = {k: m.load(reader(m.capture, install, tools), HASHES[k]) for k, m in OWN.items()}  # read by no option of `from_client`
    scorer.triggered = granted_effects.joined(event_effects.joined(own["triggered_effects"], own["event_effects"]), own["granted_effects"])
    scorer.dot_rules = granted_effects.with_dots(scorer.dot_rules, own["granted_effects"])
    return set_mode(scorer, own["repeats"], {k: HASHES[k] for k in own}, own["weapon_needs"])


def set_mode(scorer, bounds=None, pins=None, hands=None):
    """Turn on the rules of the standard mode that are no option of `from_client`. bounds: `catalog.repeats`. hands:
    `catalog.weapon_needs`."""
    scorer.mode = MODE
    scorer.pins = tuple(sorted({**dict(scorer.pins), **(pins or {}), "mode": MODE}.items()))
    if scorer.open_skills is not None:
        scorer.open_skills.keep_default, scorer.open_skills.repeats = True, dict(bounds or {})
        scorer.open_skills.hands = None if hands is None else Needs(hands)
        scorer.replay.hit_kinds = True
    return scorer


def minimal(install, tools, hashes=None, threshold=client_score.THRESHOLD, **options):
    """The scorer of the older records: no option but those the caller names. Not a default: most finished models are off."""
    return client_score.from_client(install, tools, {**MINIMAL_HASHES, **(hashes or {})}, threshold, **options)


def add_arguments(parser):
    """The scorer of a script: `--mode`, and the hash flags of the older commands, which name the minimal scorer."""
    parser.add_argument("--mode", choices=(STANDARD, MINIMAL),
                        help="standard: every finished model on (the default). minimal: the scorer of the older records, also chosen by any hash flag")
    for key in client_score.PIN_KEYS:
        parser.add_argument("--" + key.replace("_", "-") + "-hash", help="SHA-256 of a snapshot of the minimal scorer (default: modes.MINIMAL_HASHES)")


def of_arguments(args, install, tools, threshold=client_score.THRESHOLD, hashes=None, **options):
    """The scorer the arguments name. hashes, options: what the caller's flags add to the minimal scorer; None and False: the flag was not
    given. The standard mode has its own value for each and refuses another one."""
    options = {k: v for k, v in options.items() if v is not None and v is not False}
    hashes = {k: v for k, v in (hashes or {}).items() if v is not None}
    given = {k: v for k in client_score.PIN_KEYS if (v := getattr(args, k + "_hash"))}
    if (args.mode or (MINIMAL if given else STANDARD)) == MINIMAL:
        return minimal(install, tools, {**given, **hashes}, threshold, **options)
    if given:
        raise SystemExit("a hash flag names a snapshot of the minimal scorer: the standard mode has its own pins (evaluation/modes.py)")
    other = sorted([k for k, v in hashes.items() if HASHES.get(k) != v] + [k for k, v in options.items() if OPTIONS.get(k) != v])
    if other:
        raise SystemExit(f"{', '.join(other)}: the standard mode has another value (evaluation/modes.py); --mode minimal takes this one")
    return standard(install, tools, threshold)
