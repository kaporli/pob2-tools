// Client evidence projection from pinned DAT arrays. No interpretation.
const GE_IDS = ['IceStrikePlayer', 'TempestFlurryPlayer', 'HeraldOfChayulaPlayer', 'HeraldOfChayulaActivePlayer'];
const KEYWORD_IDS = ['Strike', 'Hit', 'Consume', 'KillingBlow', 'Decay', 'Herald'];

function table(tables, name) {
  const t = tables?.[name];
  if (!Array.isArray(t)) throw new Error(`table ${name} missing or not an array`);
  return t;
}

function unique(rows, id, label) {
  const hits = [];
  rows.forEach((r, i) => {
    if (r?.Id === id) hits.push(i);
  });
  if (hits.length === 0) throw new Error(`${label} ${id} absent`);
  if (hits.length > 1) throw new Error(`${label} ${id} duplicated at rows ${hits.join(',')}`);
  return hits[0];
}

function index(value, rows, what) {
  if (!Number.isInteger(value) || value < 0 || value >= rows.length) {
    throw new Error(`${what}: invalid index ${JSON.stringify(value)}`);
  }
  return value;
}

function nonEmpty(value, what) {
  if (typeof value !== 'string' || value.trim() === '') throw new Error(`${what} is empty`);
  return value;
}

export function orderEvidence(tables) {
  const effects = table(tables, 'GrantedEffects');
  const actives = table(tables, 'ActiveSkills');
  const typeRows = table(tables, 'ActiveSkillType');
  const popups = table(tables, 'KeywordPopups');

  const skills = {};
  for (const id of GE_IDS) {
    const effectRow = unique(effects, id, 'GrantedEffects');
    const activeRow = index(effects[effectRow].ActiveSkill, actives, `${id}.ActiveSkill`);
    const active = actives[activeRow];
    const raw = active?.ActiveSkillTypes;
    if (!Array.isArray(raw)) throw new Error(`${id}: ActiveSkillTypes is not an array`);
    const types = raw.map((fk, n) => {
      const row = index(fk, typeRows, `${id}.ActiveSkillTypes[${n}]`);
      return nonEmpty(typeRows[row]?.Id, `${id}.ActiveSkillTypes[${n}] Id`);
    });
    skills[id] = {
      effectRow,
      activeRow,
      id: nonEmpty(active.Id, `${id} ActiveSkills Id`),
      description: nonEmpty(active.Description, `${id} description`),
      types,
    };
  }

  const keywords = {};
  for (const id of KEYWORD_IDS) {
    const row = unique(popups, id, 'KeywordPopups');
    keywords[id] = { row, definition: nonEmpty(popups[row].Definition, `${id} definition`) };
  }

  return { skills, keywords };
}
