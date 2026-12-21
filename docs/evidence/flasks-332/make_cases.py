"""Write cases.json: flask and charm cases (base, client stat lines, the stats they stand for). Usage: python make_cases.py <collection.json>.
Line text is the client stat description text with the value filled in (the cache of scripts/coverage_map.py holds it)."""
import json
import re
import sys
from pathlib import Path

texts = json.load(open(sys.argv[1], encoding="utf-8"))["stats"]
TAG = re.compile(r"\[(?:[^\]|]*\|)?([^\]]*)\]")


def line(stat, value):
    variants = texts[stat]["entry"]["variants"]
    v = variants[1] if value < 0 and len(variants) > 1 and "negate" in variants[1]["handlers"] else variants[0]
    shown = abs(value) if "negate" in v["handlers"] else value
    if any(h.startswith("per_minute_to_per_second") for h in v["handlers"]):
        shown = f"{value / 60:.2f}".rstrip("0").rstrip(".")
    return TAG.sub(r"\1", re.sub(r"\{0(?::[^}]*)?\}", ("+" if "+d" in v["text"] and value >= 0 else "") + str(shown), v["text"]))


LIFE = ["Lesser Life Flask", "Medium Life Flask", "Greater Life Flask", "Grand Life Flask", "Giant Life Flask", "Colossal Life Flask",
        "Gargantuan Life Flask", "Transcendent Life Flask", "Ultimate Life Flask"]
MANA = ["Lesser Mana Flask", "Medium Mana Flask", "Greater Mana Flask", "Grand Mana Flask", "Giant Mana Flask", "Colossal Mana Flask",
        "Gargantuan Mana Flask", "Transcendent Mana Flask", "Ultimate Mana Flask"]
CHARMS = ["Thawing Charm", "Staunching Charm", "Antidote Charm", "Dousing Charm", "Grounding Charm", "Stone Charm", "Silver Charm",
          "Ruby Charm", "Sapphire Charm", "Topaz Charm", "Amethyst Charm", "Golden Charm", "Cleansing Charm"]
cases = [{"name": "base " + b, "base": b, "stats": []} for b in LIFE + MANA + CHARMS]
MODS = {
    "amount_20": [("local_flask_amount_to_recover_+%", 20)],
    "amount_neg": [("local_flask_amount_to_recover_+%", -15)],
    "speed_30": [("local_flask_recovery_speed_+%", 30)],
    "max_25": [("local_max_charges_+%", 25)],
    "used_neg_20": [("local_charges_used_+%", -20)],
    "used_40": [("local_charges_used_+%", 40)],
    "instant_50": [("local_flask_recovery_amount_%_to_recover_instantly", 50)],
    "instant_100": [("local_flask_recovery_amount_%_to_recover_instantly", 100)],
    "gain_30": [("local_charges_added_+%", 30)],
    "per_minute_30": [("local_flask_gain_X_charges_every_minute", 30)],
    "duration_20": [("local_flask_duration_+%", 20)],
    "combo": [("local_flask_amount_to_recover_+%", 30), ("local_flask_recovery_speed_+%", 20), ("local_max_charges_+%", 10),
              ("local_charges_used_+%", -10)],
}
for base, mods in (("Greater Life Flask", ("amount_20", "amount_neg", "speed_30", "max_25", "used_neg_20", "used_40", "instant_50",
                                            "instant_100", "gain_30", "per_minute_30", "duration_20", "combo")),
                   ("Medium Mana Flask", ("amount_20", "speed_30", "max_25", "used_neg_20", "instant_50", "duration_20", "combo")),
                   ("Ruby Charm", ("duration_20", "max_25", "used_neg_20", "used_40", "gain_30")),
                   ("Thawing Charm", ("duration_20", "max_25"))):
    for m in mods:
        cases.append({"name": f"{m} {base}", "base": base, "stats": [list(s) for s in MODS[m]]})
cases.append({"name": "quality_10 Ruby Charm", "base": "Ruby Charm", "stats": [], "quality": 10})
cases.append({"name": "quality_10 duration_20 Ruby Charm", "base": "Ruby Charm", "stats": [["local_charm_duration_+%", 20]], "quality": 10})
for c in cases:
    c["lines"] = [line(s, v) for s, v in c["stats"]]
Path(__file__).with_name("cases.json").write_text(json.dumps(cases, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
print(len(cases), cases[40]["lines"], cases[-1]["lines"])
