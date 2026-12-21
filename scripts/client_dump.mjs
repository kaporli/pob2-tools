// Local-only full client export for scripts/client_dump.py. Same pinned tools and schema as chayula_dat.mjs.
// Usage: node client_dump.mjs <install root> <tools dir> <out dir> <text extensions, comma separated>
// Writes into <out dir>:
//   tables/<Name>.jsonl   line 1 {columns, rowCount}, then one JSON array per row (foreign keys as {r, id}).
//   text/<ext>.jsonl      one {p, h, t} per text file (path, sha256 of the raw bytes, UTF-8 text).
//   raw.json              tables, failures, bundle and file hashes, formats seen but not exported.
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import { openSync, writeSync, closeSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const [root, tools, out, extList] = process.argv.slice(2)
const textExts = new Set(extList.split(',').filter(Boolean))
const sha = bytes => createHash('sha256').update(bytes).digest('hex')
const schemaBytes = await readFile(resolve(tools, 'schema.json'))
if (sha(schemaBytes) !== 'b7b9b258b4eab7631890c5d75814ca0b4b25aaea7470f6549ee0fbad80e0006c')
  throw Error('unapproved DAT schema digest')
const schema = JSON.parse(schemaBytes)
const req = createRequire(resolve(tools, 'package.json'))
const base = resolve(req.resolve('pathofexile-dat/bundles.js'), '..')
const imp = n => import(pathToFileURL(resolve(base, n)))
const { decompressedBundleSize, decompressSliceInBundle } = await imp('bundles/bundle.js')
const { readIndexBundle } = await imp('bundles/index-bundle.js')
const { unpackPaths } = await imp('bundles/index-paths.js')
const { murmur64a } = await imp('utils/murmur2.js')
const { getHeaderLength, readDatFile, readColumn } = await import(pathToFileURL(req.resolve('pathofexile-dat/dat.js')))

const bundleDir = resolve(root, 'Bundles2')
const bundleHashes = {}
const bundleCache = {name: null, bytes: null}
async function bundleBytes(name) {
  if (bundleCache.name !== name) {
    const bytes = await readFile(resolve(bundleDir, name))
    bundleHashes[name] = sha(bytes)
    bundleCache.name = name
    bundleCache.bytes = new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  }
  return bundleCache.bytes
}
const unpacked = async name => {
  const raw = await readFile(resolve(bundleDir, name))
  bundleHashes[name] = sha(raw)
  const u = new Uint8Array(raw.buffer, raw.byteOffset, raw.byteLength)
  const data = new Uint8Array(decompressedBundleSize(u))
  decompressSliceInBundle(u, 0, data)
  return data
}

const index = readIndexBundle(await unpacked('_.index.bin'))
const reps = new Uint8Array(decompressedBundleSize(index.pathRepsBundle))
decompressSliceInBundle(index.pathRepsBundle, 0, reps)
const paths = unpackPaths(reps)
const bundleNames = []
{
  const view = new DataView(index.bundlesInfo.buffer, index.bundlesInfo.byteOffset, index.bundlesInfo.byteLength)
  for (let o = 0; o < index.bundlesInfo.byteLength;) {
    const n = view.getInt32(o, true)
    bundleNames.push(new TextDecoder().decode(index.bundlesInfo.subarray(o + 4, o + 4 + n)) + '.bundle.bin')
    o += 8 + n
  }
}
const extOf = p => { const m = /\.([^./]+)$/.exec(p); return m ? m[1].toLowerCase() : '' }

// Paths to read: every schema table, every text-format file, and two samples of each other format.
const formats = {}
for (const p of paths) {
  const e = extOf(p)
  const f = formats[e] ??= {count: 0, samples: []}
  f.count++
  if (f.samples.length < 2 && !textExts.has(e)) f.samples.push(p)
}
const tableSpecs = schema.tables.filter(t => t.validFor & 2)
const tablePath = name => 'Data/Balance/' + name + '.datc64'
const wanted = new Map()   // hash hex -> path
const want = p => wanted.set(Buffer.from(murmur64a(p.toLowerCase())).toString('hex'), p)
for (const p of paths) if (textExts.has(extOf(p))) want(p)
for (const f of Object.values(formats)) for (const p of f.samples) want(p)
for (const t of tableSpecs) want(tablePath(t.name))
const balance = new Set()
for (const p of paths) if (/^data\/balance\/[^/]+\.datc64$/i.test(p)) balance.add(p.toLowerCase())
const location = new Map() // path -> [bundle name, offset, size]
{
  const b = Buffer.from(index.filesInfo.buffer, index.filesInfo.byteOffset, index.filesInfo.byteLength)
  for (let i = 0; i < b.length; i += 20) {
    const p = wanted.get(b.toString('hex', i, i + 8))
    if (p !== undefined)
      location.set(p, [bundleNames[b.readInt32LE(i + 8)], b.readInt32LE(i + 12), b.readInt32LE(i + 16)])
  }
}
const fileHashes = {}
async function read(p) {
  const loc = location.get(p)
  if (!loc) return null
  const bytes = new Uint8Array(loc[2])
  decompressSliceInBundle(await bundleBytes(loc[0]), loc[1], bytes)
  fileHashes[p] = sha(bytes)
  return bytes
}
const byBundle = p => (location.get(p) || ['', 0])
function sniff(bytes) {
  if (bytes.length >= 2 && bytes[0] === 0xff && bytes[1] === 0xfe) return 'utf16le'
  const n = Math.min(bytes.length, 4096)
  let odd = 0
  for (let i = 0; i < n; i++) {
    const c = bytes[i]
    if (c === 0 || (c < 9) || (c > 13 && c < 32)) odd++
  }
  return odd === 0 ? 'utf8' : null
}
function decode(bytes) {
  const kind = sniff(bytes)
  if (!kind) return null
  const buf = Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  return (kind === 'utf16le' ? buf.toString('utf16le') : buf.toString('utf8')).replace(/^﻿/, '')
}

// Tables.
function descriptor({type, array, interval}) {
  const shape = {array, interval}
  if (type === 'array' && array) return null
  if (type === 'enumrow') type = 'i32'
  if (/^[iu](8|16|32|64)$/.test(type))
    shape.integer = {size: Number(type.slice(1)) / 8, unsigned: type[0] === 'u'}
  else if (['row', 'foreignrow'].includes(type)) shape.key = {foreign: type === 'foreignrow'}
  else if (type === 'f32') shape.decimal = {size: 4}
  else if (type === 'f64') shape.decimal = {size: 8}
  else if (type === 'string') shape.string = {}
  else if (type === 'bool') shape.boolean = {}
  else throw Error('unsupported column type ' + type)
  return shape
}
const columnNames = spec => {
  const seen = new Set()
  return spec.columns.map((c, i) => {
    let n = c.name || ('_col' + i)
    while (seen.has(n)) n += '_' + i
    seen.add(n)
    return n
  })
}
// Offsets come from the schema, the summed width must equal the file's row width.
async function openTable(spec) {
  const data = await read(tablePath(spec.name))
  if (!data) throw Error('table file not in the bundle index')
  const dat = readDatFile('.datc64', data)
  const names = columnNames(spec)
  let offset = 0
  const headers = spec.columns.map((c, i) => {
    const type = descriptor(c)
    const h = {name: names[i], offset, type: type || {array: true}}
    offset += getHeaderLength(h, dat)
    return {h, unknown: type === null}
  })
  if (dat.rowCount > 0 && offset !== dat.rowLength) throw Error('row width mismatch ' + offset + '/' + dat.rowLength)
  return {dat, headers}
}
const enums = new Map(schema.enumerations.filter(e => e.validFor & 2).map(e => [e.name, e]))
const ids = {}          // table name -> Id column values (null when the table has no string Id column)
const failures = {tables: {}, columns: {}}
for (const spec of tableSpecs) {
  ids[spec.name] = null
  const col = columnNames(spec).indexOf('Id')
  if (col >= 0 && spec.columns[col].type === 'string' && !spec.columns[col].array) {
    try {
      const {dat, headers} = await openTable(spec)
      ids[spec.name] = readColumn(headers[col].h, dat)
    } catch (e) { /* reported in the table pass */ }
  }
}
function wrapper(spec, c) {
  const target = c.references && c.references.table
  if (c.type === 'enumrow') {
    const e = target && enums.get(target)
    if (!e || !e.enumerators.length) return null
    return v => v === null ? null : {r: v, id: e.enumerators[v - e.indexing] ?? null}
  }
  if (c.type !== 'row' && c.type !== 'foreignrow') return null
  const targetIds = ids[target || (c.type === 'row' ? spec.name : null)]
  return v => v === null ? null : (targetIds && targetIds[v] !== undefined ? {r: v, id: targetIds[v]} : {r: v})
}
await mkdir(resolve(out, 'tables'), {recursive: true})
await mkdir(resolve(out, 'text'), {recursive: true})
const tableInfo = {}
for (const spec of tableSpecs) {
  const info = {columns: [], rowCount: null}
  try {
    const {dat, headers} = await openTable(spec)
    const cols = []
    for (const [i, c] of spec.columns.entries()) {
      const {h, unknown} = headers[i]
      const meta = {name: h.name, type: c.type, array: !!c.array, ref: (c.references && c.references.table) || null}
      info.columns.push(meta)
      if (unknown) {
        (failures.columns[spec.name] ??= {})[h.name] = 'array of unknown element type, not readable'
        cols.push(null)
        continue
      }
      try {
        let values = readColumn(h, dat)
        const wrap = wrapper(spec, c)
        if (c.type === 'f32') values = values.map(v => Array.isArray(v) ? v.map(x => Number(x.toPrecision(7))) : Number(v.toPrecision(7)))
        if (wrap) values = values.map(v => Array.isArray(v) ? v.map(wrap) : wrap(v))
        cols.push(values)
      } catch (e) {
        (failures.columns[spec.name] ??= {})[h.name] = String(e.message || e).slice(0, 200)
        cols.push(null)
      }
    }
    info.rowCount = dat.rowCount
    const fd = openSync(resolve(out, 'tables', spec.name + '.jsonl'), 'w')
    writeSync(fd, JSON.stringify({columns: info.columns, rowCount: dat.rowCount}) + '\n')
    for (let i = 0; i < dat.rowCount; i++)
      writeSync(fd, JSON.stringify(cols.map(c => c === null ? null : c[i])) + '\n')
    closeSync(fd)
  } catch (e) {
    failures.tables[spec.name] = String(e.message || e).slice(0, 200)
    info.rowCount = null
  }
  tableInfo[spec.name] = info
}
const known = new Set(tableSpecs.map(t => tablePath(t.name).toLowerCase()))
const unschemaed = [...balance].filter(p => !known.has(p)).sort()

// Text files, grouped by bundle so each bundle is read once.
const textPaths = paths.filter(p => textExts.has(extOf(p)) && location.has(p))
textPaths.sort((a, b) => { const x = byBundle(a), y = byBundle(b); return x[0] < y[0] ? -1 : x[0] > y[0] ? 1 : x[1] - y[1] })
const fds = {}
const textCounts = {}, binaryCounts = {}, binaryPaths = {}
for (const p of textPaths) {
  const e = extOf(p)
  const bytes = await read(p)
  const text = decode(bytes)
  if (text === null) {
    binaryCounts[e] = (binaryCounts[e] || 0) + 1
    ;(binaryPaths[e] ??= []).length < 3 && binaryPaths[e].push(p)
    continue
  }
  const fd = fds[e] ??= openSync(resolve(out, 'text', e + '.jsonl'), 'w')
  writeSync(fd, JSON.stringify({p, h: fileHashes[p], t: text}) + '\n')
  textCounts[e] = (textCounts[e] || 0) + 1
}
for (const fd of Object.values(fds)) closeSync(fd)

// Formats not exported: sniff two samples to say whether they look textual.
const skipped = {}
for (const [e, f] of Object.entries(formats)) {
  if (textExts.has(e)) continue
  let kind = 'binary'
  for (const p of f.samples) {
    const bytes = await read(p)
    if (bytes && sniff(bytes)) { kind = 'text'; break }
  }
  for (const p of f.samples) delete fileHashes[p]
  skipped[e] = {count: f.count, looks: kind}
}
await writeFile(resolve(out, 'raw.json'), JSON.stringify({
  tables: tableInfo, failures, unschemaed, textCounts, binaryInTextFormats: {counts: binaryCounts, samples: binaryPaths},
  skipped, bundles: bundleHashes, files: fileHashes, schema_hash: sha(schemaBytes), pathCount: paths.length
}))
