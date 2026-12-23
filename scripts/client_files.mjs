// Local-only bundle file reader. Same pinned tools and bundle loading as chayula_dat.mjs.
// Usage: node client_files.mjs <install root> <tools dir> <file path>... (paths inside the bundle index).
// Prints JSON {bundles, files, contents} with contents as {path: utf-8 text}, or {path: null} if absent.
// Arguments of the form table:<Name>:<Column>,<Column> read Data/Balance/<Name>.datc64 into tables[Name] rows
// (pinned schema, same column decoding as chayula_dat.mjs). A column the schema does not name is _col<index>.
// Arguments of the form bin:<path> read a bundle file as raw bytes into binary[path] (base64); `binary` is printed only then.
import { readFile } from 'node:fs/promises'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { resolve, sep } from 'node:path'
import { pathToFileURL } from 'node:url'

const [root, tools, ...paths] = process.argv.slice(2)
const sha = bytes => createHash('sha256').update(bytes).digest('hex')
const schemaBytes = await readFile(resolve(tools, 'schema.json'))
if (sha(schemaBytes) !== 'b7b9b258b4eab7631890c5d75814ca0b4b25aaea7470f6549ee0fbad80e0006c')
  throw Error('unapproved DAT schema digest')
const req = createRequire(resolve(tools, 'package.json'))
const { FileLoader } = await import(pathToFileURL(req.resolve('pathofexile-dat/bundles.js')))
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
const { getHeaderLength, readDatFile, readColumn } = await import(pathToFileURL(req.resolve('pathofexile-dat/dat.js')))
const schema = JSON.parse(schemaBytes)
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
const files = {}, contents = {}, tables = {}, binary = {}
for (const path of paths.filter(p => p.startsWith('table:'))) {
  const [, name, columns] = path.split(':')
  const data = await loader.getFileContents('Data/Balance/' + name + '.datc64')
  files['Data/Balance/' + name + '.datc64'] = sha(data)
  const dat = readDatFile('.datc64', data)
  const spec = schema.tables.find(t => t.name === name && (t.validFor & 2))
  let offset = 0
  const headers = spec.columns.map((c, i) => {
    const h = {name: c.name ?? '_col' + i, offset, type: descriptor(c)}
    offset += getHeaderLength(h, dat)
    return h
  })
  if (offset !== dat.rowLength) throw Error(name + ' row width mismatch ' + offset + '/' + dat.rowLength)
  const keys = columns.split(',')
  const cols = keys.map(k => readColumn(headers.find(h => h.name === k), dat))
  tables[name] = Array.from({length: dat.rowCount}, (_, i) => Object.fromEntries(keys.map((k, j) => [k, cols[j][i]])))
}
for (const spec of paths.filter(p => p.startsWith('bin:'))) {
  const path = spec.slice(4)
  const data = await loader.getFileContents(path)
  files[path] = sha(data)
  binary[path] = Buffer.from(data).toString('base64')
}
for (const path of paths.filter(p => !p.startsWith('table:') && !p.startsWith('bin:'))) {
  let data = null
  try { data = await loader.getFileContents(path) } catch (e) { data = null }
  if (data) {
    files[path] = sha(data)
    const buf = Buffer.from(data)
    // .ot files are UTF-16LE with a BOM.
    const text = buf[0] === 0xff && buf[1] === 0xfe ? buf.toString('utf16le') : buf.toString('utf8')
    contents[path] = text.replace(/^\uFEFF/, '')
  } else contents[path] = null
}
process.stdout.write(JSON.stringify({bundles, files, contents, tables, ...(Object.keys(binary).length ? {binary} : {}), schema_hash: sha(schemaBytes)}))
