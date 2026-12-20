// Local-only DAT projection. Resolve the pinned runtime in the declared tools directory.
import { readFile } from 'node:fs/promises'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { resolve, sep } from 'node:path'
import { pathToFileURL } from 'node:url'

const [root, tools] = process.argv.slice(2)
const sha = bytes => createHash('sha256').update(bytes).digest('hex')
const schemaBytes = await readFile(resolve(tools, 'schema.json'))
if (sha(schemaBytes) !== 'b7b9b258b4eab7631890c5d75814ca0b4b25aaea7470f6549ee0fbad80e0006c')
  throw Error('unapproved DAT schema digest')
const schema = JSON.parse(schemaBytes)
const req = createRequire(resolve(tools, 'package.json'))
const lib = name => import(pathToFileURL(req.resolve('pathofexile-dat/' + name + '.js')))
const { FileLoader } = await lib('bundles')
const { getHeaderLength, readDatFile, readColumn } = await lib('dat')
const dir = resolve(root, 'Bundles2')
const bundles = {}
const loader = await FileLoader.create({
  async fetchFile(name) {
    const path = resolve(dir, name)
    if (!path.startsWith(dir + sep)) throw Error('invalid bundle path')
    const bytes = await readFile(path)
    bundles[name] = sha(bytes)
    return bytes
  }
})
function descriptor({type, array, interval}) {
  const shape = {array, interval}
  if (type === 'array' && array) return shape
  if (type === 'enumrow') type = 'i32'
  if (/^[iu](16|32)$/.test(type))
    shape.integer = {size: Number(type.slice(1))/8, unsigned: type[0] === 'u'}
  else if (['row', 'foreignrow'].includes(type)) shape.key = {foreign: type === 'foreignrow'}
  else if (type === 'f32') shape.decimal = {size: 4}
  else if (type === 'string') shape.string = {}
  else if (type === 'bool') shape.boolean = {}
  else throw Error('unsupported column type ' + type)
  return shape
}
const files = {}, tables = {}
async function unpack(name) {
  const data = await loader.getFileContents(name)
  files[name] = sha(data)
  return data
}
const order = process.argv[4] === '--order'
const decay = order || process.argv[4] === '--decay'
const select = decay ? {
  KeywordPopups: ['Id','Term','Definition'],
  GameConstants: ['Id','Value','Divisor'],
  BuffDefinitions: ['Id','MergeMode','CancelOnDeath','Stats','BuffLimit','Implementation'],
  Stats: ['Id'],
  GrantedEffects: ['Id','IsSupport','ActiveSkill','StatSet','AdditionalStatSets'],
  GrantedEffectsPerLevel: ['GrantedEffect','Level','Cooldown','AttackTime','AttackSpeedMultiplier','ActorLevel','CostAmounts'],
  GrantedEffectStatSets: ['Id','ImplicitStats','ConstantStats','ConstantStatsValues'],
  GrantedEffectStatSetsPerLevel: ['StatSet','GemLevel','AdditionalStats','AdditionalStatsValues','BaseResolvedValues','FloatStats','ActorLevel'],
  ActiveSkills: ['ActiveSkillTypes','WeaponRequirements','IsManuallyCasted','IsGem'],
  ActiveSkillWeaponRequirement: ['Id'],
  ActiveSkillType: ['Id'],
  SkillGems: ['GemEffects','ItemExperienceType','MinLevelReq'],
  ItemExperiencePerLevel: ['ItemExperienceType','ItemCurrentLevel','Level'],
  GemEffects: ['Id','GrantedEffect']
} : {
  PassiveSkillTrees: ['Id','PassiveSkillGraph'],
  PassiveSkills: ['Id','PassiveSkillGraphId','Name','IsNotable','IsKeystone','IsJewelSocket',
                  'IsAscendancyStartingNode','Stats','Stat1Value','Stat2Value','Stat3Value','Stat4Value','Stat5Value','Stat6Value','Stat7Value','GrantedSkill'],
  Stats: ['Id'],
  SkillGems: ['GemEffects','ItemExperienceType','MinLevelReq'],
  ItemExperiencePerLevel: ['ItemExperienceType','ItemCurrentLevel','Level'],
  GemEffects: ['Id','GrantedEffect'],
  CostTypes: ['Id','Divisor'],
  ActiveSkillType: ['Id'],
  GrantedEffects: ['Id','IsSupport','CostTypes','AllowedActiveSkillTypes','ExcludedActiveSkillTypes'],
  GrantedEffectsPerLevel: ['GrantedEffect','Level','CostAmounts','ActorLevel'],
  Mods: ['Id','Level','Domain','GrantedEffectsPerLevel',
         ...Array.from({length:8}, (_, i) => ['Stat'+(i+1),'Stat'+(i+1)+'Value']).flat()]
}
const armour = process.argv[4] === '--armour'
const base = process.argv[4] === '--base' || armour
const links2 = process.argv[4] === '--links2'
const typed3 = process.argv[4] === '--typed3' || base || links2
const sets = process.argv[4] === '--sets' || typed3
const profiles = ['--profiles', '--damage', '--extended', '--sets', '--typed3', '--base', '--armour', '--links2'].includes(process.argv[4])
if (profiles) {
  select.GrantedEffects.push('ActiveSkill')
  select.ActiveSkills = ['Id', 'ActiveSkillTypes', 'IsManuallyCasted', 'IsGem']
}
const timing = process.argv[4] === '--timing' || links2
if (timing) {
  select.GrantedEffects.push('CastTime', 'CooldownNotRecoverDuringActive')
  select.GrantedEffectsPerLevel.push('Cooldown', 'CooldownBypassType', 'CooldownGroup',
                                     'StoredUses', 'AttackSpeedMultiplier', 'AttackTime')
}
if (profiles || timing || process.argv[4] === '--mechanics') {
  select.SkillGems.push('BaseItemType', 'CraftingLevel', 'CraftingTypes')
  select.GrantedEffects.push('StatSet', 'AdditionalStatSets')
  select.GrantedEffectStatSets = ['Id', 'ConstantStats', 'ConstantStatsValues']
  select.GrantedEffectStatSetsPerLevel = ['StatSet', 'GemLevel', 'FloatStats', 'BaseResolvedValues',
                                         'AdditionalStats', 'AdditionalStatsValues']
  select.BaseItemTypes = ['Id', 'Name']
}
const extended = process.argv[4] === '--extended' || sets
if (extended) {
  select.GrantedEffects.push('AddedActiveSkillTypes', 'SupportsGemsOnly', 'CannotBeSupported',
                             'SupportWeaponRestrictions', 'AddedMinionActiveSkillTypes')
  // Schema SHA pinned above. Column 23 is unnamed, matched against exported level data.
  select.GrantedEffectsPerLevel.push('CostMultiplier', 'ReservationMultiplier', 'offsetMs')
}
if (extended || process.argv[4] === '--damage') {
  select.ActiveSkills.push('WeaponRequirements')
  select.ActiveSkillWeaponRequirement = ['Id', 'WieldableClasses']
  select.WieldableClasses = ['ItemClass', 'TwoWeaponSlots']
  select.ItemClasses = ['Id']
  select.WeaponClasses = ['ItemClass']
  select.WeaponTypes = ['BaseItemType', 'WeaponClass', 'Speed', 'DamageMin', 'DamageMax', 'CritChance']
  select.BaseItemTypes.push('ItemClass', 'Implicit_Mods')
  select.GrantedEffectStatSetsPerLevel.push('BaseMultiplier', 'GrantedEffects')
}
if (sets) {
  // Superset of --extended: set labels, per-set attack multiplier flag and ignored stats.
  select.GrantedEffectStatSets.push('Label', 'UseSetAttackMulti', 'IgnoredStats')
  select.GrantedEffectLabels = ['Id', 'Text']
}
if (links2) {
  // gem_links2: the effects a gem lists next to its own (the Herald's explosion skill). Superset of --typed3 and --timing.
  select.GemEffects.push('AdditionalGrantedEffects')
}
if (typed3) {
  // Superset of --sets: base critical chance columns of each stat level row.
  select.GrantedEffectStatSetsPerLevel.push('SpellCritChance', 'AttackCritChance')
  // The v2 support catalog reads the implicit stats of support stat sets.
  select.GrantedEffectStatSets.push('ImplicitStats')
}
if (base) {
  // Superset of --typed3: per-class base life, mana, attributes and unarmed weapon.
  select.Characters = ['Id','Name','BaseMaxLife','BaseMaxMana','WeaponSpeed','MinDamage','MaxDamage',
                       'MaxAttackDistance','IntegerId','BaseStrength','BaseDexterity','BaseIntelligence']
}
if (armour) {
  // Superset of --base: base defences of armour, evasion, energy shield and ward items.
  select.ArmourTypes = ['BaseItemType', 'Armour', 'Evasion', 'EnergyShield', 'Ward']
}
const stats = process.argv[4] === '--stats' || process.argv[4] === '--keystones'
if (stats) {
  // Stat semantics and context flags, with the stat description files (English text only).
  select.Stats = ['Id', 'IsLocal', 'IsWeaponLocal', 'Semantic', 'IsVirtual', 'Category', 'IsScalable', 'ContextFlags', 'DotFlag']
  select.VirtualStatContextFlags = ['Id']
  select.PassiveSkillStatCategories = ['Id', 'Name']
  // Stat ids of support effects (their stat sets), to measure the stat vocabulary against.
  select.GrantedEffects.push('StatSet', 'AdditionalStatSets')
  select.GrantedEffectStatSets = ['Id', 'ConstantStats', 'ImplicitStats']
  select.GrantedEffectStatSetsPerLevel = ['StatSet', 'GemLevel', 'AdditionalStats', 'FloatStats']
}
if (process.argv[4] === '--keystones') {
  // Superset of --stats: the keyword popups (keystone definitions) the stat texts link to.
  select.KeywordPopups = ['Id', 'Term', 'Definition']
}
if (process.argv[4] === '--overrides') {
  // Class and ascendancy replacements of passive nodes (switchable nodes).
  select.Characters = ['Id', 'Name']
  select.Ascendancy = ['Id']
  select.ClassPassiveSkillOverrides = ['CharacterToOverrideFor', 'SkillToOverride', 'Override']
  select.AscendancyPassiveSkillOverrides = ['AscendancyToOverrideFor', 'SkillToOverride', 'Override']
}
if (process.argv[4] === '--live') {
  select.PassiveSkills.push('Ascendancy')
  select.BaseItemTypes = ['Id', 'Name']
}
if (order) select.ActiveSkills.push('Id', 'Description')
for (const [name, keys] of Object.entries(select)) {
  const data = await unpack('Data/Balance/' + name + '.datc64')
  const dat = readDatFile('.datc64', data)
  const spec = schema.tables.find(t => t.name === name && (t.validFor & 2))
  let offset = 0
  const headers = spec.columns.map((c, i) => {
    const recovered = extended && name === 'GrantedEffectsPerLevel' && i === 23
    if (recovered && (c.name || c.type !== 'i32' || c.array || c.interval))
      throw Error('revalidate additional attack time column')
    const h = {name:recovered ? 'offsetMs' : c.name, offset, type:descriptor(c)}
    offset += getHeaderLength(h, dat)
    return h
  })
  if (offset !== dat.rowLength) throw Error(name + ' row width mismatch ' + offset + '/' + dat.rowLength)
  const cols = keys.map(k => readColumn(headers.find(h => h.name === k), dat))
  tables[name] = Array.from({length:dat.rowCount}, (_,i) =>
    Object.fromEntries(keys.map((k,j) => [k, cols[j][i]])))
}
if (decay) {
  const {decayProjection, attackPool} = await import('./chayula_decay.mjs')
  const evidence = order ? (await import('./chayula_order.mjs')).orderEvidence(tables) : undefined
  process.stdout.write(JSON.stringify({bundles, files, schema_hash:sha(schemaBytes), evidence,
    decay:decayProjection(tables), attacks:attackPool(tables)}))
} else {
  let descriptions
  if (stats) {
    descriptions = {}
    for (const n of ['stat_descriptions', 'passive_skill_stat_descriptions', 'advanced_mod_stat_descriptions']) {
      const text = Buffer.from(await unpack('data/statdescriptions/' + n + '.csd')).toString('utf16le').replace(/^\uFEFF/, '')
      // Keep the default (English) text: drop every `lang "..."` block up to the next description.
      let skip = false
      descriptions[n] = text.split(/\r?\n/).filter(line => {
        if (/^\tlang /.test(line)) skip = true
        else if (!line.startsWith('\t')) skip = false
        return !skip
      }).join('\n')
    }
  }
  const graph = tables.PassiveSkillTrees.find(r => r.Id === 'Default').PassiveSkillGraph + '.psg'
  const psg = Buffer.from(await unpack(graph)).toString('base64')
  process.stdout.write(JSON.stringify({bundles, files, tables, psg, descriptions, schema_hash:sha(schemaBytes)}))
}
