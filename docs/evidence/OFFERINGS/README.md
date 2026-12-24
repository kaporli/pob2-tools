# Offerings and buffs that grow (#351, #330)

Kind of evidence: a dev run of the engine on the live client (Steam build 27615557). Specs: `docs/specs/minion-score.md` ("Offerings") and
`docs/specs/held-buffs.md` ("Buffs that grow").

```
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_offerings.py --install <game> --tools <tools> --json docs/evidence/OFFERINGS/real-score.json
python scripts/check_offerings_pob.py --pob2-mcp <pob2-mcp> --pob-root <PoB checkout>
```

`real-score.json`: a level 90 Witch with Fireball and ten (or three) Skeletal Warriors or Snipers, each offering alone and all three, with her own
Skeletons on the spikes or those of another skill, with and without enemy hits on the spikes; sweeps of seven stats; and Sigil of Power, Rite of
Restoration and Virtuous Barrier, also with a support, with both Sigils and with more skill gems. More maximum Mana and cheaper skills lower Sigil of
Power by the client's rule: two rows show it and are no failure. The script fails when a case is refused, when an offering or more of a helpful stat lowers a score, or when a
claimed stat moves nothing.

With Bone's explosion counted (#330) only `dps_attacked` moves, in the rows with Bone and in the sweeps, which hold all three. A new spike as soon as possible is then worth more than a long one,
so the claims of Bone are tried with minions that deal more than the explosion.

Path of Building 0.26.0 is a check only. Pain Offering on four kinds of minions and Soul Offering at levels 1 and 20, and Sigil of Power at 1 to 4
Stages: 14 of 14 give the same hit and speed as the same increase written as a custom modifier with the client's numbers. It has no buff for Bone
Offering and Rite of Restoration, no time cost of a use, and counts every Mote as held, so those are not compared.
