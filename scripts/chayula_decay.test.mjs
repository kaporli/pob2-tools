import test from 'node:test';
import assert from 'node:assert/strict';
import { decayProjection, attackPool } from './chayula_decay.mjs';


const decayTables = () => ({
  KeywordPopups: [],
  Stats: [{ Id: 's0' }, { Id: 's1' }, { Id: 's2' }],
  GameConstants: [{ Id: 'DecayRate' }, { Id: 'Unrelated' }],
  BuffDefinitions: [{ Id: 'decay_buff', Stats: [0, 1] }, { Id: 'other' }],
  GrantedEffects: [
    { Id: 'HeraldOfChayulaPlayer', StatSet: 0, AdditionalStatSets: [] },
    { Id: 'HeraldOfChayulaActivePlayer', StatSet: 1, AdditionalStatSets: [] },
  ],
  GrantedEffectsPerLevel: [
    { GrantedEffect: 0, Level: 1 }, { GrantedEffect: 0, Level: 12 }, { GrantedEffect: 0, Level: 13 },
    { GrantedEffect: 1, Level: 1 },
  ],
  GrantedEffectStatSets: [
    { Id: 'ss0', ConstantStats: [0], ImplicitStats: [2] },
    { Id: 'ss1', ConstantStats: [], ImplicitStats: [] },
  ],
  GrantedEffectStatSetsPerLevel: [
    { StatSet: 0, GemLevel: 1, AdditionalStats: [1] },
    { StatSet: 0, GemLevel: 13, AdditionalStats: [1] },
    { StatSet: 1, GemLevel: 1, AdditionalStats: [] },
  ],
});

test('decay: selects rows and joins stat ids for both Herald effects', () => {
  const r = decayProjection(decayTables());
  assert.deepEqual(r.GameConstants.map((x) => x.Id), ['DecayRate']);
  assert.deepEqual(r.BuffDefinitions.map((x) => x.StatsIds), [['s0', 's1']]);
  assert.deepEqual(Object.keys(r.effects), ['HeraldOfChayulaPlayer', 'HeraldOfChayulaActivePlayer']);
  const p = r.effects.HeraldOfChayulaPlayer;
  assert.deepEqual(p.perLevel.map((x) => x.Level), [1, 12]);
  const ss = p.statSets[0];
  assert.deepEqual([ss.ConstantStatIds, ss.ImplicitStatIds], [['s0'], ['s2']]);
  assert.equal(ss.levels.length, 1);
  assert.deepEqual(ss.levels[0].AdditionalStatIds, ['s1']);
  assert.equal(r.effects.HeraldOfChayulaActivePlayer.statSets[0].Id, 'ss1');
});

test('decay: missing effect throws', () => {
  const t = decayTables();
  t.GrantedEffects.pop();
  assert.throws(() => decayProjection(t), /HeraldOfChayulaActivePlayer not found/);
});

test('decay: bad stat index throws', () => {
  const t = decayTables();
  t.GrantedEffectStatSets[0].ConstantStats = [9];
  assert.throws(() => decayProjection(t), /bad stat index 9/);
});

const poolTables = () => ({
  ActiveSkillType: [{ Id: 'Attack' }, { Id: 'Herald' }, { Id: 'Spell' }],
  ActiveSkills: [
    { ActiveSkillTypes: [0] },
    { ActiveSkillTypes: [0, 1] },
    { ActiveSkillTypes: [2] },
  ],
  GrantedEffects: [
    { Id: 'A', IsSupport: false, ActiveSkill: 0 },
    { Id: 'Sup', IsSupport: true, ActiveSkill: 0 },
    { Id: 'H', IsSupport: false, ActiveSkill: 1 },
    { Id: 'Sp', IsSupport: false, ActiveSkill: 2 },
    { Id: 'Late', IsSupport: false, ActiveSkill: 0 },
  ],
  GemEffects: [0, 1, 2, 3, 4].map((g) => ({ GrantedEffect: g })),
  SkillGems: [
    { MinLevelReq: 1, ItemExperienceType: 0, GemEffects: [0, 1, 2, 3] },
    { MinLevelReq: 1, ItemExperienceType: 1, GemEffects: [0] },
    { MinLevelReq: 40, ItemExperienceType: 0, GemEffects: [4] },
  ],
  ItemExperiencePerLevel: [
    { ItemExperienceType: 0, ItemCurrentLevel: 3, Level: 40 },
    { ItemExperienceType: 0, ItemCurrentLevel: 2, Level: 5 },
    { ItemExperienceType: 0, ItemCurrentLevel: 1, Level: 10 },
    { ItemExperienceType: 1, ItemCurrentLevel: 3, Level: 20 },
  ],
  GrantedEffectsPerLevel: [
    ...[1, 2, 3, 4].map((Level) => ({ GrantedEffect: 0, Level })),
    ...[1, 2, 3, 4].map((GrantedEffect) => ({ GrantedEffect, Level: 1 })),
  ].filter((r, i) => i < 4 || r.GrantedEffect > 0),
});

test('pool: floor never decreases and min level is taken across groups', () => {
  const r = attackPool(poolTables());
  assert.deepEqual(r.map((x) => `${x.id}/${x.level}`), ['A/1', 'A/2', 'A/3', 'A/4']);
  assert.deepEqual(r.map((x) => x.required), [10, 10, 20, 20]);
  assert.deepEqual(r[0].types, ['Attack']);
});

test('pool: gems above the level cap contribute nothing', () => {
  const t = poolTables();
  t.SkillGems[1].GemEffects = [];
  const r = attackPool(t);
  assert.deepEqual(r.map((x) => x.required), [10, 10]);
  assert.ok(!r.some((x) => x.id === 'Late'));
});

test('pool: support, Herald and non-attack effects are excluded', () => {
  const ids = new Set(attackPool(poolTables()).map((x) => x.id));
  for (const id of ['Sup', 'H', 'Sp']) assert.ok(!ids.has(id));
});

test('pool: malformed references throw', () => {
  const bad = (fn, re) => {
    const t = poolTables();
    fn(t);
    assert.throws(() => attackPool(t), re);
  };
  bad((t) => { t.SkillGems[0].GemEffects = [99]; }, /broken key: GemEffects\[99\]/);
  bad((t) => { t.GemEffects[0].GrantedEffect = 99; }, /broken key: GrantedEffects\[99\]/);
  bad((t) => { t.GrantedEffects[0].ActiveSkill = 99; }, /broken key: ActiveSkills\[99\]/);
  bad((t) => { t.ActiveSkills[0].ActiveSkillTypes = [1.5]; }, /broken key: ActiveSkillType\[1.5\]/);
  bad((t) => { t.GrantedEffectsPerLevel[0].GrantedEffect = -1; }, /broken key: GrantedEffects\[-1\]/);
});

test('missing progression group fails and gaps carry the preceding requirement', () => {
  const t = poolTables();
  t.SkillGems[0].MinLevelReq = 12;
  t.ItemExperiencePerLevel.splice(1, 1);
  assert.deepEqual(attackPool(t).map(r => r.required), [12, 12, 20, 20]);
  t.ItemExperiencePerLevel.pop();
  assert.throws(() => attackPool(t), /unknown progression/);
});

test('combo indices and resolved values retain source positions', () => {
  const t = decayTables();
  t.GrantedEffects[0].AdditionalStatSets = [1];
  t.Stats[0].Id = 'statset_index_for_final_animation_combo_index';
  t.GrantedEffectStatSets[0].ConstantStatsValues = [1];
  t.GrantedEffectStatSetsPerLevel[0].FloatStats = [2];
  const d = decayProjection(t);
  const parts = d.combos.HeraldOfChayulaPlayer;
  assert.equal(parts[0].modifiers[t.Stats[0].Id], 1);
  assert.equal(parts[1].row, 1);
  assert.deepEqual(d.effects.HeraldOfChayulaPlayer.statSets[0].levels[0].FloatStatIds, ['s2']);
});
