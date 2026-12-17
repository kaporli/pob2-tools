const decaySelect = {
  GameConstants: (r) => /decay|herald_of_chayula/i.test(String(r.Id ?? '')),
  BuffDefinitions: (r) => /decay/i.test(String(r.Id ?? '')),
  effects: ['HeraldOfChayulaPlayer', 'HeraldOfChayulaActivePlayer'],
  levels: [1, 12],
};

export function decayProjection(tables) {
  const rowsOf = name => tables[name]
  const refs = v => v ?? []
  const stats = rowsOf('Stats');
  const statId = (i, where) => {
    const r = stats[i];
    if (!Number.isInteger(i) || !r || typeof r.Id !== 'string') throw new Error(`decayProjection: bad stat index ${i} in ${where}`);
    return r.Id;
  };
  const statIds = (v, where) => refs(v).map((i) => statId(i, where));

  const pick = (name, pred) => {
    const out = [];
    rowsOf(name).forEach((r, i) => {
      if (pred(r)) out.push({ row: i, ...r });
    });
    return out;
  };

  const GameConstants = pick('GameConstants', decaySelect.GameConstants);
  const resourceStat = id => /^(?:current_decay$|(?:base_)?decay_(?:gained|lost|inflicted|to_consume|to_inflict)_|trigger_herald_of_chayula_)/.test(id);
  const BuffDefinitions = pick('BuffDefinitions', (b) => {
    const id = String(b.Id ?? '');
    if (id === 'herald_of_chayula') return true;
    return decaySelect.BuffDefinitions(b) || statIds(b.Stats, id).some(resourceStat);
  }).map((b) => {
    return { ...b, StatsIds: statIds(b.Stats, b.Id) };
  });

  const combos = {};
  for (const effect of tables.GrantedEffects) {
    const sets = [effect.StatSet, ...refs(effect.AdditionalStatSets)].filter(i => i != null);
    if (sets.length < 2) continue;
    const parts = sets.map(index => {
      const set = row(tables.GrantedEffectStatSets, 'GrantedEffectStatSets', index);
      const stats = statIds(set.ConstantStats, set.Id);
      return {row: index, modifiers: Object.fromEntries(stats.flatMap((id, i) =>
        /animation_combo_index|supplementary_stat_container_attack_speed/.test(id)
          ? [[id, set.ConstantStatsValues[i]]] : []))};
    });
    if (parts.some(p => Object.keys(p.modifiers).length)) combos[effect.Id] = parts;
  }

  const [lo, hi] = decaySelect.levels;
  const inLevels = (n) => typeof n === 'number' && n >= lo && n <= hi;
  const geRows = rowsOf('GrantedEffects');
  const gelRows = rowsOf('GrantedEffectsPerLevel');
  const ssRows = rowsOf('GrantedEffectStatSets');
  const sslRows = rowsOf('GrantedEffectStatSetsPerLevel');

  const effects = {};
  for (const id of decaySelect.effects) {
    const idx = geRows.findIndex((r) => r.Id === id);
    if (idx < 0) throw new Error(`decayProjection: GrantedEffects ${id} not found`);
    const ge = geRows[idx];

    const perLevel = [];
    gelRows.forEach((r, i) => {
      if (r.GrantedEffect === idx && inLevels(r.Level)) perLevel.push({ row: i, ...r });
    });
    if (!perLevel.length) throw new Error(`decayProjection: no GrantedEffectsPerLevel for ${id}`);

    const setIdx = [ge.StatSet, ...refs(ge.AdditionalStatSets)].filter((v) => v !== null);
    if (!setIdx.length) throw new Error(`decayProjection: ${id} has no StatSet`);

    const statSets = setIdx.map((si) => {
      const ss = ssRows[si];
      if (!ss) throw new Error(`decayProjection: StatSet ${si} missing for ${id}`);
      const levels = [];
      sslRows.forEach((r, i) => {
        if (r.StatSet === si && inLevels(r.GemLevel)) {
          levels.push({
            row: i,
            ...r,
            FloatStatIds: statIds(r.FloatStats, ss.Id),
            AdditionalStatIds: statIds(r.AdditionalStats, `${ss.Id}.AdditionalStats L${r.GemLevel}`),
          });
        }
      });
      if (!levels.length) throw new Error(`decayProjection: no StatSetsPerLevel for ${ss.Id}`);
      return {
        row: si,
        ...ss,
        ConstantStatIds: statIds(ss.ConstantStats, `${ss.Id}.ConstantStats`),
        ImplicitStatIds: statIds(ss.ImplicitStats, `${ss.Id}.ImplicitStats`),
        levels,
      };
    });

    effects[id] = { row: idx, ...ge, perLevel, statSets };
  }

  const related = r => /decay|heraldofchayula/i.test(r.Id)
  return { GameConstants, BuffDefinitions, effects, combos,
    keywords: pick('KeywordPopups', related) }
}

const LEVEL = 31;
function row(table, name, index) {
  if (!Array.isArray(table) || !Number.isInteger(index) || index < 0 || index >= table.length || !table[index]) {
    throw new Error(`broken key: ${name}[${index}]`);
  }
  return table[index];
}

function cmp(a, b) {
  return a < b ? -1 : a > b ? 1 : 0;
}

export function attackPool(tables) {
  const effects = tables.GrantedEffects;
  const activeSkills = tables.ActiveSkills;
  const skillTypes = tables.ActiveSkillType;
  const levels = tables.GrantedEffectsPerLevel;

  // Requirement per (experience group, level). After the last progression
  // row the previous requirement is kept, and it never decreases.
  const progression = new Map();
  const entries = tables.ItemExperiencePerLevel.map((r) => [r.ItemExperienceType, r.ItemCurrentLevel, r.Level]);
  entries.sort((a, b) => cmp(a[0], b[0]) || cmp(a[1], b[1]));
  const floors = new Map();
  for (const [group, level, requirement] of entries) {
    const floor = Math.max(floors.get(group) ?? 0, requirement);
    floors.set(group, floor);
    if (!progression.has(group)) progression.set(group, []);
    progression.get(group).push({level, floor});
  }

  // Experience groups of every gem available at this level, by effect index.
  const groups = new Map();
  for (const gem of tables.SkillGems) {
    if (gem.MinLevelReq > LEVEL) continue;
    for (const ref of gem.GemEffects) {
      const index = row(tables.GemEffects, "GemEffects", ref).GrantedEffect;
      row(effects, "GrantedEffects", index);
      if (!groups.has(index)) groups.set(index, new Map());
      const group = gem.ItemExperienceType;
      const byGroup = groups.get(index);
      byGroup.set(group, Math.min(byGroup.get(group) ?? Infinity, gem.MinLevelReq));
    }
  }

  // Per effect: sorted type ids when it is a non-Herald attack, else null.
  const typeCache = new Map();
  function attackTypes(index) {
    if (typeCache.has(index)) return typeCache.get(index);
    const effect = row(effects, "GrantedEffects", index);
    let result = null;
    if (!effect.IsSupport && effect.ActiveSkill !== null && effect.ActiveSkill !== undefined) {
      const active = row(activeSkills, "ActiveSkills", effect.ActiveSkill);
      const ids = (active.ActiveSkillTypes ?? []).map((x) => row(skillTypes, "ActiveSkillType", x).Id);
      if (ids.includes("Attack") && !ids.includes("Herald")) {
        result = [...new Set(ids)].sort();
      }
    }
    typeCache.set(index, result);
    return result;
  }

  const out = new Map();
  for (const lr of levels) {
    const idx = lr.GrantedEffect;
    const level = lr.Level;
    row(effects, "GrantedEffects", idx);
    const set = groups.get(idx);
    if (!set) continue;
    let required = Infinity;
    for (const [group, minimum] of set) {
      const curve = progression.get(group);
      if (!curve) throw new Error('unknown progression group ' + group);
      const point = curve.findLast(p => p.level <= level);
      if (point) required = Math.min(required, Math.max(minimum, point.floor));
    }
    if (required > LEVEL) continue;
    const types = attackTypes(idx);
    if (!types) continue;
    const active = activeSkills[effects[idx].ActiveSkill];
    const weapons = active.WeaponRequirements == null ? null :
      row(tables.ActiveSkillWeaponRequirement, "ActiveSkillWeaponRequirement", active.WeaponRequirements).Id;
    const id = effects[idx].Id;
    const key = `${id}/${level}`;
    const prev = out.get(key);
    if (!prev || required < prev.required) {
      out.set(key, { id, level, required, types, weapons,
        manual: active.IsManuallyCasted, gem: active.IsGem,
        attackTime: lr.AttackTime, speed: lr.AttackSpeedMultiplier, cooldown: lr.Cooldown });
    }
  }

  return [...out.values()].sort((a, b) => cmp(a.id, b.id) || a.level - b.level);
}
