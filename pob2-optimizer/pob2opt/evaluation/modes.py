"""The two scorers to start from (#388): `standard`, with every finished model on, and `minimal`, the one the older records pin.

`standard(install, tools)` is the default of the scripts and of the coverage rules. It needs no hash from the caller: `HASHES` pins every snapshot
of Steam build 27491293, and `client_score.from_client` checks each against the client (a capture kept on this machine is used only with a pinned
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

from ..catalog import event_effects, kept, repeats, triggered_effects, weapon_needs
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
# SHA-256 of every snapshot, Steam build 27491293. cost to conversions are the captures made ready for deployed skills, which hold those of links2.
HASHES = {
    "cost": "aad87e09cebaff1d3d155d21732156e5f338643a851f094ce299a92a429c8f34",
    "timing": "5455ef359fd052f24ce160bc280f57aa5ed5b427f6f4f0e73cba89baa46e435d",
    "profile": "44b7d9bec44a4126a43be8ca458904ec7aa1c5b6addb95452ffce9c85916bb0d",
    "damage": "886676c678f7308681ea4548b67a5a66033b9f73355f8558b89c1946f01066d4",
    "conversions": "e03249d4c8c4a4c9b2cf35ff152e83d6a6a6cdfaa5dc68b902c4c359966bddf8",
    "passives": "1af67a9861fa7615e5af5a8d416f275c684273ab7659644d992952fd00259a86",
    "gear": "188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8",
    "constants": "41e1a361aaa90b342614f8576396838ee0290f8fd8dac27f78941f5d025161da",
    "class_base": "01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf",
    "armour": "1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b",
    "monsters": "896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723",
    "actions": "09dcbb97a0ffc85350e9fb95990f64ac450ab26edb64e17e24efd0fdf6cd5366",
    "ailments": "91f155cc4b0f366c4f5d19f6ba0bc4d82502c7e9ab593ed8514a579dcef34edc",
    "ascendancy": "4b7770fa12a81f1b6adf4147920560cb2c7aedc2639bdd5b2cad52ceb3ed0a1c",
    "auras": "a4d9dc609e240c42c3624972f0c9ec90c04646db15dd280654326c6162b09a21",
    "block": "8fa4913ceff9adc956a9b7e7399e42ddb963b4e95329e06354a417fe40a8fcd0",
    "buffs": "635f993d59f4eff61b729397ee4a521e2b8c1ea50c53a88ce0acb73a7f7d62d8",
    "charges": "e0faffe6fe6e30f8fe1110fac2c464bd354f27601da1e3c634ea00fa09f19c9a",
    "conditions": "19b5090ca82f21d4b37c4233ec79114c228f6d47c6bc9034cd19ce144e9cc9f5",
    "curse_warcry": "5ef288027a4f7c3829433ccf9d2ab53207d521d57a1f960ac90f4f6920ef745a",
    "damage_conversion": "b84cb638220cd28b660a8a4c613a8ce569e19b368d87d4f25edcce44fec63017",
    "darkness": "a5de946bc3d6b71db6a2d3ee851a2e83f6bb7cb588c3f600ee60ec20605a2360",
    "debuffs": "5a5c78bce15fd116ca77aa4fe1b27f4384d1b43ec7fc94c46fb45d23ff5a83c2",
    "delivery": "7c53c4c71e5a7964970d3777155cd25ec2c00335018f3ff7d8d1d0456268f135",
    "deployables": "7134dbf117cce019fd27226cfdaa02a0443630895661e446490810603c62b816",
    "dot_rules": "52eb6a8398cd240d7fd1c7442135bf7163b8c3330726b25a3ce2eccc0961cc95",
    "dreamers_wrath": "2317fb7d6dee5a16b0c29c5500d710b26449492be25a7058415cde059b8c7212",
    "durations": "6b9afab3b4e75339853d8df3ebf4dc25a4f4940c69b6c148511660536aae613b",
    "elemental": "bc25ae4f59390f9e0a8a786a3c054da976bb7e876f775fd2f4b6153803b1eca3",
    "enemy_states": "5da83f2bea608240d5dc2422c757c911ae558fe5f911dfe8ce9ce8ecedfa4ce9",
    "event_effects": "3e9b9e9b23be736c09975869029a9f8877ad46562f7fe61be92cf52035bf9da5",
    "flasks": "ff125346e01afc05d3b2eedd53f7cbd811c29a035d21447e0e147a01a0912d25",
    "gems": "7f210b9de7f3402b5a4e3870db0040e77b1e09c563556d9ad9ea1a51ad6b6081",
    "granted": "e6696a551809ae83a245d23aba9367c90673e15bc02a951dee9003ed9986640a",
    "held_buffs": "9dd5ea2e5b790d0f0bc2d4fcf8bdb2659597892e5cae6648ecb98e508f8aa798",
    "item_properties": "333d9660643119633942726e138c945b68221c91f64ddec4d011e0be9b7d68e6",
    "item_quality": "d16f4c0a307adaabb9a692df90069871aa20705ee3084243938b31889fb57d82",
    "jewels": "23184289b9b7305c429ad3b5ed66d5eb3c7cdd02f4e8007f3eb7798a965ebbed",
    "keystones": "7501e7ae297df0cab7c58714325a978121d65f8fe40679c028ce07903d6bed72",
    "leech": "a847a97049320298cfc04ddf174e73e54f46f17aabc234d708f758c9bfdb61f7",
    "mages_legacy": "ee8775608e520e345f97bf39d8503db2f0cc277700f84f6c57038bebbf31d653",
    "marks": "dc2fcfa66e9c8e1a3dfa6bdf146cc02f6a46dcf29a1999ba8dcd1e4a7dcddff0",
    "minion_model": "db962dae85373784aa8fe1fae83d1787b0b7dec9cfbafd398bdae90d39c295ce",
    "minion_monsters": "002e41474b8460c8a671ad50cd16d7a5bfa6b1a9046e6ad774c136b738b24911",
    "minions": "b6deba277d25270b639425d230c0938e483cdb45e5e4d22ad94217968b6b4ffa",
    "movement": "ec4c986e58122b1963516e589832f5ff9bd7c215ea5d89fb30722afe78f09ffa",
    "open_skills": "9ad6f342d48e5d046c0c98165f728136c25c334d2817b6472068925ac32671ee",
    "repeats": "a78f2dffe0b596820546c732c2860d5cd408247af584a249aa110d02b081804a",
    "resources": "36fb232b70e511620087474d40968f0b2e2317e1407abd36de20e026242c49e6",
    "skill_dot": "77afac2b047e941eaa2f714f694bcd639ca87d4cf4efbd0884b9cd9be7838094",
    "skill_geometry": "e235ab947620371250d93e73fbf23f7069836783d15d52bb88d22852c5918e17",
    "socketables": "fee1659d0e927ef96c1c3c73fac02c7535576ff3b1023cc5eac40aedfea363c0",
    "spirit": "82718f2950d5dc259bd6173715460b4e85cb8780a6e8ad6e208dd0b71b106620",
    "stun": "32ac52414240e4d5fd4a1741a04ec6979ab4cd3bed1fb26ee59da5cf5003e469",
    "support_effects": "0c6b1b5919380441b52890089cff6d7507fe822dcfb374d2ccfbe4be85062080",
    "sustain": "8ce9de2130d15f6ef99e501f5ec17b4db08405f17406b6af48b5b624455cab81",
    "triggered_effects": "8c7f1435523e8fd1c1aa193ade191770c1de1e394aed1994d6f02d278a32f2e8",
    "unique_jewels": "447f62bff4927eadb20c9d0ae11c032f41968143d60b68c6df5e34a717803b77",
    "uptime": "f2cc9b11c4191e4374695c071c02b0b481af7498ede64479f7da14f74e756f7f",
    "weapon_needs": "d487571ef3fde68bcad3effd8cf0fc9f21987b0eb16b769f398e0db2a2365e99",
}
OWN = {"repeats": repeats, "triggered_effects": triggered_effects, "event_effects": event_effects, "weapon_needs": weapon_needs}  # snapshots the mode adds to those of `from_client`
# Read on the way to a pinned value, kept beside the others: the stat texts the support wording is built from.
TEXTS = ("0d1b66c89225b62f58f91bb30a200bf3145125942ff4613b7f8323b239f0ab9c", "428821e76b8c9b534aeffbd597984659d17453810b6b19f5cb41eeca5d4c838d")
# The minimal scorer: no option, the snapshots of the records of 2e216b1 (`scripts/check_client_score.py`, records digest cdcf7014...).
MINIMAL_HASHES = {
    "cost": "449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3",
    "timing": "d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895",
    "profile": "28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77",
    "damage": "890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f",
    "conversions": "9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4",
    "passives": "ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a",
    "gear": "188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8",
    "constants": "6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b",
    "class_base": "01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf",
    "armour": "1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b",
    "monsters": "896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723",
}


def standard(install, tools, threshold=client_score.THRESHOLD, *, tree=OPTIONS["tree"], fresh=False, reader=None):
    """The `ClientScorer` with every finished model on; its scores carry the pin ("mode", MODE)."""
    reader = reader or kept.Reader(install, (*HASHES.values(), *TEXTS), fresh=fresh)
    scorer = client_score.from_client(install, tools, HASHES, threshold, read=reader, **{**OPTIONS, "tree": tree})
    own = {k: m.load(reader(m.capture, install, tools), HASHES[k]) for k, m in OWN.items()}  # read by no option of `from_client`
    scorer.triggered = event_effects.joined(own["triggered_effects"], own["event_effects"])
    return set_mode(scorer, own["repeats"], {k: HASHES[k] for k in own}, own["weapon_needs"])


def set_mode(scorer, bounds=None, pins=None, hands=None):
    """Turn on the rules of the standard mode that are no option of `from_client`. bounds: `catalog.repeats`. hands:
    `catalog.weapon_needs`."""
    scorer.mode = MODE
    scorer.pins = tuple(sorted({**dict(scorer.pins), **(pins or {}), "mode": MODE}.items()))
    if scorer.open_skills is not None:
        scorer.open_skills.keep_default, scorer.open_skills.repeats = True, dict(bounds or {})
        scorer.open_skills.hands = None if hands is None else Needs(hands)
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
