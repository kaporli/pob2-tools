import json, sys
D = sys.argv[1].replace("\\", "/").rstrip("/") + "/"
for mode in ("hit", "def"):
    print("=====", mode)
    for r in json.load(open(D + f"pob_cond_{mode}_raw.json"))["results"]:
        if "error" in r: print(r["name"], "ERR", r["error"]); continue
        ch = [(c["field"].replace("/out_mainhand/", "MH:").replace("/out/", ""), c.get("off"), c.get("on")) for c in r["changed"]]
        print(r["name"], "stable", r["off_stable"], r["on_stable"], r["off_again_equal"], len(ch), [(a, b if b is None else round(b, 3), c if c is None else round(c, 3)) for a, b, c in ch if not a.startswith("MH:Physical") and "Stored" not in a][:7])
