import test from 'node:test';
import assert from 'node:assert/strict';
import { orderEvidence } from './chayula_order.mjs';

const GE = ['IceStrikePlayer', 'TempestFlurryPlayer', 'HeraldOfChayulaPlayer', 'HeraldOfChayulaActivePlayer'];
const KW = ['Strike', 'Hit', 'Consume', 'KillingBlow', 'Decay', 'Herald'];

// Rows deliberately permuted, with decoys, so joins must follow indices not order.
function fixture() {
  const actives = GE.map((id, i) => ({ Id: `act_${id}`, Description: `desc ${i}`, ActiveSkillTypes: [2, 0] }));
  const types = [{ Id: 'Attack' }, { Id: 'Unused' }, { Id: 'Melee' }];
  const effects = [{ Id: 'Decoy', ActiveSkill: 0 }];
  [3, 1, 0, 2].forEach((a) => effects.push({ Id: GE[a], ActiveSkill: a }));
  const popups = [{ Id: 'Other', Definition: 'x' }];
  [...KW].reverse().forEach((id) => popups.push({ Id: id, Definition: `def ${id}` }));
  return { GrantedEffects: effects, ActiveSkills: actives, ActiveSkillType: types, KeywordPopups: popups };
}



test('joins by index across permuted rows', () => {
  const r = orderEvidence(fixture());
  assert.equal(r.skills.IceStrikePlayer.effectRow, 3);
  assert.equal(r.skills.IceStrikePlayer.activeRow, 0);
  assert.equal(r.skills.IceStrikePlayer.id, 'act_IceStrikePlayer');
  assert.deepEqual(r.skills.HeraldOfChayulaActivePlayer.types, ['Melee', 'Attack']);
  assert.equal(r.keywords.Strike.row, 6);
  assert.equal(r.keywords.Herald.definition, 'def Herald');
});

test('missing skill or keyword throws', () => {
  const a = fixture(); a.GrantedEffects = a.GrantedEffects.filter((e) => e.Id !== 'TempestFlurryPlayer');
  assert.throws(() => orderEvidence(a), /absent/);
  const b = fixture(); b.KeywordPopups = b.KeywordPopups.filter((k) => k.Id !== 'Decay');
  assert.throws(() => orderEvidence(b), /absent/);
});

test('duplicate keyword or effect throws', () => {
  const a = fixture(); a.KeywordPopups.push({ Id: 'Hit', Definition: 'dup' });
  assert.throws(() => orderEvidence(a), /duplicated/);
  const b = fixture(); b.GrantedEffects.push({ Id: 'IceStrikePlayer', ActiveSkill: 0 });
  assert.throws(() => orderEvidence(b), /duplicated/);
});

test('malformed indices throw', () => {
  for (const bad of [-1, 99, 1.5, null, '0']) {
    const a = fixture(); a.GrantedEffects.find((e) => e.Id === 'IceStrikePlayer').ActiveSkill = bad;
    assert.throws(() => orderEvidence(a), /invalid index/);
    const b = fixture(); b.ActiveSkills[0].ActiveSkillTypes = [bad];
    assert.throws(() => orderEvidence(b), /invalid index/);
  }
  const c = fixture(); c.ActiveSkills[0].ActiveSkillTypes = 'x';
  assert.throws(() => orderEvidence(c), /not an array/);
  assert.throws(() => orderEvidence({}), /missing or not an array/);
});

test('empty descriptions and definitions throw', () => {
  for (const bad of ['', '  ', undefined]) {
    const a = fixture(); a.ActiveSkills[1].Description = bad;
    assert.throws(() => orderEvidence(a), /description is empty/);
    const b = fixture(); b.KeywordPopups.find((k) => k.Id === 'Consume').Definition = bad;
    assert.throws(() => orderEvidence(b), /definition is empty/);
  }
});
