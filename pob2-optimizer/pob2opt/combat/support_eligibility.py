"""Which supports can support which active skill, decided from the client's skill type data (#82). Opt-in.

Client data (`catalog.skill_geometry/4`, `skill_types`): the types of each active skill (`ActiveSkills.ActiveSkillTypes`) and, per
support, `AllowedActiveSkillTypes`, `ExcludedActiveSkillTypes`, `AddedActiveSkillTypes`, `SupportsGemsOnly`, `IgnoreMinionTypes`; and
`GrantedEffects.CannotBeSupported` per active effect. The type table holds the three tokens `OR`, `AND` and `NOT`.

Model choices (the files read give the lists, not how to read them):
* A type list is a postfix expression: a type pushes whether the skill has it, `OR` and `AND` combine the top two, `NOT` flips the
  top. The expression matches when any value left on the stack is true. An empty list is no condition. Underflow refuses.
* A support is refused when its excluded list matches the skill's types, or its allowed list does not match them.
* A support's added types join the skill's types once the support is accepted, repeated until nothing new is accepted. The
  verdicts are then taken against the final types, so the order of the supports does not matter (a support accepted early can
  be refused at the end by a type another support added, but the types it added stay). A support whose own added type is on
  its excluded list is therefore refused: the client lists such types so that two of them cannot stack.
* Minion types are a declared input (`minion_types`, default none): a minion skill's types are not in the files read here. They
  count for a support's allowed list unless the support ignores minion types, never for its excluded list.
Not modeled: weapon restrictions of a support, a trigger support's side, `SupportsGemsOnly` (no support has it in build 27491293;
a snapshot that has it refuses).
"""
from __future__ import annotations

OPERATORS = ("OR", "AND", "NOT")


def _snapshot_types(snapshot):
    types = snapshot.get("skill_types") if isinstance(snapshot, dict) else None
    if types is None:
        raise ValueError("support eligibility needs a catalog.skill_geometry/4 snapshot")
    return types


def matches(expression, have):
    """Postfix type expression (`OPERATORS` are tokens) against the set `have`. See the module text."""
    stack = []
    for token in expression:
        if token == "NOT":
            if not stack:
                raise ValueError("type expression: NOT on an empty stack")
            stack[-1] = not stack[-1]
        elif token in ("OR", "AND"):
            if len(stack) < 2:
                raise ValueError(f"type expression: {token} needs two values")
            other = stack.pop()
            stack[-1] = (stack[-1] or other) if token == "OR" else (stack[-1] and other)
        else:
            stack.append(token in have)
    return any(stack)


def one_per_category(families, worn):
    """Refuse two supports of one Support Gem Category (popup SupportGemCategory). families: {category: support ids}
    (`catalog.debuffs.families`); worn: the support ids of the skill."""
    worn = set(worn)
    for family, members in families.items():
        if len(worn & set(members)) > 1:
            raise ValueError(f"a skill takes one support of the category {family}: " + ", ".join(sorted(worn & set(members))))


def _accepts(info, own, minion):
    if info["gems_only"]:
        raise ValueError("a support that supports gems only is not modeled")
    if info["excluded"] and matches(info["excluded"], own):
        return False
    return not info["allowed"] or matches(info["allowed"], own | (set() if info["ignore_minion_types"] else minion))


def verdicts(snapshot, active_id, support_ids, minion_types=(), with_added=True):
    """{support id: (eligible, reason)} for the supports on `active_id`. Refused: an effect that is not an active skill with
    types, a support the snapshot does not know, a type name the snapshot does not have. `with_added=False` judges each support
    on the skill's own types alone, without the types the supports add (the check of one pair)."""
    data = _snapshot_types(snapshot)
    if active_id not in data["active"]:
        raise ValueError(f"{active_id}: not an active skill with skill types")
    known = set(data["types"])
    minion = set(minion_types)
    if not minion <= known:
        raise ValueError(f"unknown minion types {sorted(minion - known)}")
    for sid in support_ids:
        if sid not in data["supports"]:
            raise ValueError(f"{sid}: not a support effect")
    own = set(data["active"][active_id])
    if active_id in data["cannot_be_supported"]:
        return {sid: (False, f"{active_id} cannot be supported") for sid in support_ids}
    accepted = set()
    grew = with_added
    while grew:
        grew = False
        for sid in support_ids:
            info = data["supports"][sid]
            if sid not in accepted and _accepts(info, own, minion):
                accepted.add(sid)
                own |= set(info["added"])
                grew = True
    out = {}
    for sid in support_ids:
        info = data["supports"][sid]
        if _accepts(info, own, minion):
            out[sid] = (True, "types allowed")
        else:
            out[sid] = (False, "excluded type present" if info["excluded"] and matches(info["excluded"], own)
                        else "allowed types not present")
    return out


def require(snapshot, active_id, support_ids, minion_types=()):
    """Refuse (ValueError) when any support cannot support the skill, naming each with its reason."""
    bad = [f"{sid} ({why})" for sid, (ok, why) in verdicts(snapshot, active_id, support_ids, minion_types).items() if not ok]
    if bad:
        raise ValueError(f"{active_id}: cannot be supported by " + ", ".join(bad))
