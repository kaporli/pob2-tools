"""Which supports cannot share one skill (client 27491293, socketing check 0x213dc10).

The client walks the supports already in the skill gem and refuses a new one that is the same SupportGems row as one of them, or
that shares any entry of the Family list with one of them. A support can have two families: one shared family is enough. Lineage
supports have families and follow the same rule. The client skips this whole test for a support without a family (15 rows). Such a
support twice is still refused here, on the client text ItemErrorDuplicateSupportGemInSkill; no code that tests it was found.
Limits over the whole character (lineage copies and others) are not part of this rule: see gem_levels.socketing.
"""


def conflicts(families, supports):
    """[(first support, second support, family)] for every pair of `supports` (the support effect ids of one skill) that the client
    refuses. families: {support effect id: [family id, ...]}. The family is None for the same support twice; a pair that shares
    two families is listed once, with the first in name order. A support that `families` does not hold has no family."""
    out = []
    supports = list(supports)
    for i, a in enumerate(supports):
        for b in supports[i + 1:]:
            if a == b:
                out.append((a, b, None))
                continue
            shared = sorted(set(families.get(a, ())) & set(families.get(b, ())))
            if shared:
                out.append((a, b, shared[0]))
    return out
