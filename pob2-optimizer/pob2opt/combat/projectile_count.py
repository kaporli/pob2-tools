"""How many projectiles a use fires, by the stats of its stat set (#361). Standard mode. See docs/specs/hit-kind.md.

Executable, build 27491293, the same in 27615557: a use fires (its own count + the added ones) x the final multipliers (0x1cf7aa0, 0x1cf7880).

* A stat set that fires no arrows and has neither `base_is_projectile` nor `show_number_of_projectiles` fires none (0x278f250, 0x27ecb00): its hit is one
  contact, and nothing is added.
* With a stat of `FIXED` it fires its own count, whatever a support, item or passive adds (0x278ee60).
* `INSTEAD` hands the added ones to something else: more splits (0x278f9f0), more targets pierced (0x27b6660).
* `DOUBLE`: a use with both hands doubles the count (0x278f040, 0x2642b10). The client's text of the stat: while dual wielding, spread over both weapons.
"""
from __future__ import annotations

from dataclasses import dataclass

FIRES = ("base_is_projectile", "show_number_of_projectiles")
SPLITTING, PIERCING = ("modifiers_to_number_of_projectiles_instead_apply_to_splitting",
                       "modifiers_to_number_of_projectiles_instead_apply_to_number_of_targets_projectile_pierces")
INSTEAD = {SPLITTING: "split", PIERCING: "pierce"}
REPEATS = "base_modifiers_to_number_of_projectiles_instead_apply_to_repeats"
FIXED = ("number_of_projectiles_cannot_be_modified", "base_modifiers_to_projectile_count_do_not_apply", REPEATS, *INSTEAD)
DOUBLE = "double_number_of_projectiles_from_dual_wielding"
READ = ("base_is_projectile", *FIXED, DOUBLE)  # what a skill can have and a number of the standard mode moves with
PCT = "active_skill_projectile_count_+%_final_while_dual_wielding"  # not covered yet: no snapshot has its value


@dataclass(frozen=True)
class Count:
    fires: bool = True
    fixed: str | None = None     # the stat that keeps the count as it is
    into: str | None = None      # what takes the added projectiles instead
    factor: int = 1
    arrows: bool | None = None   # whether the projectiles are arrows, None when not known: then the skill's types say it

    @property
    def why(self):
        """Why an added projectile changes nothing, None when it counts."""
        if not self.fires:
            return "the stat set fires no projectile"
        return None if self.fixed is None or self.into else f"the skill's projectile count is not modified ({self.fixed})"

    def projectiles(self, own, added):
        if not self.fires:
            return 1
        return own if self.fixed else max(1, (own + added) * self.factor)

    def instead(self, what, added):
        """The added projectiles that count as `what`."""
        return added if self.into == what else 0


def of(stats, two_weapons=False, arrows=None):
    """The rule of a stat set. stats: its stat ids, or None for an effect whose stats are not known: then every projectile counts. arrows: as `Count`."""
    if stats is None:
        return Count()
    fixed = next((s for s in FIXED if s in stats), None)
    return Count(bool(arrows) or any(s in stats for s in FIRES), fixed, INSTEAD.get(fixed), 2 if two_weapons and DOUBLE in stats else 1, arrows)


LEFT_OUT = "added projectiles repeat the skill instead: the repeats are not counted"
TOO_FAST = ("twice the projectiles while dual wielding, from the text of the stat; the lower attack speed of the skill while dual wielding is not read: "
            "the number is too high")


def notes(count):
    """What a result with this count leaves out, for its `not_modelled`."""
    if count is None:
        return ()
    return (*((LEFT_OUT,) if count.fixed == REPEATS else ()), *((TOO_FAST,) if count.factor > 1 else ()))
