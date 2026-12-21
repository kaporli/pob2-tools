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
import { inferArray, inferLayout, columnWidth, stringAt } from './client_dump_infer.mjs'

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
  if (f.samples.length < 10 && !textExts.has(e)) f.samples.push(p)
}
const tableSpecs = schema.tables.filter(t => t.validFor & 2)
const tablePath = name => 'Data/Balance/' + name + '.datc64'
const wanted = new Map()   // hash hex -> path
const want = p => {
  const h = Buffer.from(murmur64a(p.toLowerCase())).toString('hex')
  if (!wanted.has(h)) wanted.set(h, p)
}
for (const p of paths) if (textExts.has(extOf(p))) want(p)
for (const f of Object.values(formats)) for (const p of f.samples) want(p)
for (const t of tableSpecs) { want(tablePath(t.name)); want(tablePath(t.name).replace(/c64$/, 'cl64')) }
// Binary data formats exported as raw bytes, and the table files the schema does not describe.
const RAW_EXTS = new Set(['psg', 'dat', 'pjd', 'slg', 'bin', 'mtp'])
const rawPaths = paths.filter(p => RAW_EXTS.has(extOf(p)))
for (const p of rawPaths) want(p)
const balance = new Set()
for (const p of paths) if (/^data\/balance\/[^/]+\.datc64$/i.test(p)) balance.add(p.toLowerCase())
for (const p of balance) want(p)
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
  const loc = location.get(p) || location.get(p.toLowerCase())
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
const rowCounts = {}
const inferred = {columns: {}, layouts: {}}
// Offsets come from the schema. A row width that differs from the file is resolved by inferLayout unless noInfer.
async function openTable(spec, noInfer = false) {
  const data = await read(tablePath(spec.name))
  if (!data) throw Error('table file not in the bundle index')
  const dat = readDatFile('.datc64', data)
  const names = columnNames(spec)
  const widths = spec.columns.map(c => columnWidth({type: c.type, array: c.array, interval: c.interval}))
  const width = widths.reduce((a, b) => a + b, 0)
  let insertAt = -1, extra = 0
  if (dat.rowCount > 0 && width !== dat.rowLength) {
    const layout = noInfer || dat.rowLength < width ? null : inferLayout(dat, spec.columns.map(c => ({
      type: c.type, array: c.array, interval: c.interval,
      bound: c.references && rowCounts[c.references.table]
    })))
    if (!layout) throw Error('row width mismatch ' + width + '/' + dat.rowLength)
    insertAt = layout.at
    extra = layout.delta
    inferred.layouts[spec.name] = {
      schema_width: width, row_width: dat.rowLength, extra_bytes: extra, inserted_before_column: insertAt,
      before: insertAt < names.length ? names[insertAt] : null, tied_positions: layout.tied,
      mismatches_by_position: layout.scores
    }
  }
  const headers = []
  let offset = 0
  const push = (c, i, extraCol) => {
    const type = descriptor(c)
    const h = {name: extraCol ? c.name : names[i], offset, type: type || {array: true}}
    offset += getHeaderLength(h, dat)
    headers.push({h, unknown: type === null, col: extraCol ? null : c,
      meta: {name: h.name, type: c.type, array: !!c.array, ref: (c.references && c.references.table) || null,
             ...(extraCol ? {inferred: 'raw'} : {})}})
  }
  for (let i = 0; i <= spec.columns.length; i++) {
    if (i === insertAt) {
      const unit = extra % 4 === 0 ? 4 : 1
      for (let j = 0; j < extra / unit; j++)
        push({name: `_extra${i}_${j}`, type: unit === 4 ? 'i32' : 'u8', array: false}, 0, true)
    }
    if (i < spec.columns.length) push(spec.columns[i], i, false)
  }
  if (dat.rowCount > 0 && offset !== dat.rowLength) throw Error('row width mismatch ' + offset + '/' + dat.rowLength)
  return {dat, headers}
}
const enums = new Map(schema.enumerations.filter(e => e.validFor & 2).map(e => [e.name, e]))
const ids = {}          // table name -> Id column values (null when the table has no string Id column)
const failures = {tables: {}, columns: {}}
for (const spec of tableSpecs) {
  ids[spec.name] = null
  const data = await read(tablePath(spec.name))
  if (data) {
    try { rowCounts[spec.name] = readDatFile('.datc64', data).rowCount } catch (e) { /* reported later */ }
  }
}
for (const spec of tableSpecs) {
  const col = columnNames(spec).indexOf('Id')
  if (col >= 0 && spec.columns[col].type === 'string' && !spec.columns[col].array) {
    try {
      const {dat, headers} = await openTable(spec, true)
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
// Start offsets of every string and typed array in a table's variable data.
function blockStarts(dat, headers) {
  const set = new Set()
  const fx = dat.readerFixed, vr = dat.readerVariable
  for (const {h, unknown} of headers) {
    if (unknown) continue
    for (let i = 0; i < dat.rowCount; i++) {
      const base = i * dat.rowLength + h.offset
      if (h.type.array) {
        const n = fx.getUint32(base, true), v = fx.getUint32(base + 8, true)
        if (n > 0 && v < dat.dataVariable.length) {
          set.add(v)
          if (h.type.string) for (let j = 0; j < n && v + j * 8 + 4 <= dat.dataVariable.length; j++) set.add(vr.getUint32(v + j * 8, true))
        }
      } else if (h.type.string) set.add(fx.getUint32(base, true))
    }
  }
  return [...set].sort((a, b) => a - b)
}
const tableInfo = {}
for (const spec of tableSpecs) {
  const info = {columns: [], rowCount: null}
  try {
    const {dat, headers} = await openTable(spec)
    const cols = []
    let starts = null
    for (const entry of headers) {
      const {h, unknown, col, meta} = entry
      info.columns.push(meta)
      if (unknown) {
        starts ??= blockStarts(dat, headers)
        const result = inferArray(dat, h.offset, starts)
        if (result.fail) {
          (failures.columns[spec.name] ??= {})[h.name] = 'array of unknown element type: ' + result.fail
          cols.push(null)
        } else if (result.empty) {
          (inferred.columns[spec.name] ??= {})[h.name] = {type: 'unknown',
            evidence: 'every row has an empty array, the element type cannot be inferred'}
          meta.inferred = 'empty'
          cols.push(Array.from({length: dat.rowCount}, () => []))
        } else {
          (inferred.columns[spec.name] ??= {})[h.name] = {type: result.type, width: result.width,
            elements: result.elements, evidence: result.evidence}
          meta.inferred = 'array'
          meta.type = result.type
          cols.push(result.rows)
        }
        continue
      }
      try {
        let values = readColumn(h, dat)
        const wrap = col ? wrapper(spec, col) : null
        if (col && col.type === 'f32') values = values.map(v => Array.isArray(v) ? v.map(x => Number(x.toPrecision(7))) : Number(v.toPrecision(7)))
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

// Schema tables missing from the client: search the whole bundle index by name, any directory and extension.
const missing = new Set(Object.keys(failures.tables)
  .filter(n => failures.tables[n].startsWith('table file not in')).map(n => n.toLowerCase()))
const absentSearch = Object.fromEntries([...missing].map(n => [n, {count: 0, paths: []}]))
for (const p of paths) {
  const m = /([^/]+?)(\.[^./]+)?$/.exec(p)
  const hit = m && absentSearch[m[1].toLowerCase()]
  if (hit) { hit.count++; if (hit.paths.length < 5) hit.paths.push(p) }
}
const absentNames = Object.fromEntries(Object.keys(failures.tables)
  .filter(n => missing.has(n.toLowerCase())).map(n => [n, absentSearch[n.toLowerCase()]]))

// datcl64 files: same rows as datc64? Compare shape, fixed bytes and the first strings (UTF-32LE) of every table.
const clCheck = {tables: 0, same_shape: 0, fixed_identical: 0, string_cells: 0, string_equal: 0, mismatched: []}
function stringUtf32(data, off) {
  const v = data.dataVariable
  if (off < 8 || off >= v.length) return null
  let end = off
  while (end + 3 < v.length && (v[end] | v[end + 1] | v[end + 2] | v[end + 3]) !== 0) end += 4
  if (end + 3 >= v.length) return null
  return String.fromCodePoint(...new Uint32Array(v.buffer.slice(v.byteOffset + off, v.byteOffset + end)))
}
for (const spec of tableSpecs) {
  if (!(spec.name in rowCounts) || failures.tables[spec.name]) continue
  const clPath = tablePath(spec.name).replace(/c64$/, 'cl64')
  const data = await read(clPath)
  if (!data) continue
  clCheck.tables++
  try {
    const {dat: a, headers} = await openTable(spec)
    const b = readDatFile('.datc64', data)
    if (a.rowCount !== b.rowCount || a.rowLength !== b.rowLength) { clCheck.mismatched.push(spec.name); continue }
    clCheck.same_shape++
    if (Buffer.compare(a.dataFixed, b.dataFixed) === 0) clCheck.fixed_identical++
    for (const {h} of headers) {
      if (!h.type.string || h.type.array) continue
      for (let i = 0; i < Math.min(a.rowCount, 50); i++) {
        const left = stringAt(a, a.readerFixed.getUint32(i * a.rowLength + h.offset, true))
        const right = stringUtf32(b, b.readerFixed.getUint32(i * b.rowLength + h.offset, true))
        clCheck.string_cells++
        if (left === right) clCheck.string_equal++
      }
    }
  } catch (e) { clCheck.mismatched.push(spec.name + ': ' + String(e.message).slice(0, 80)) }
  delete fileHashes[clPath]
}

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

// Raw binary data formats, and the table files the schema does not describe.
const rawOut = {}
const otherIndexes = {}
for (const name of ['_.index.high.bin', '_.index.low.bin']) {
  try {
    const bytes = await readFile(resolve(bundleDir, name))
    otherIndexes[name] = {bytes: bytes.length, sha256: sha(bytes)}
  } catch (e) { /* not installed */ }
}
const rawList = [...rawPaths, ...unschemaed].filter(p => location.has(p))
for (const p of rawList) {
  const bytes = await read(p)
  const target = resolve(out, 'raw', p)
  await mkdir(resolve(target, '..'), {recursive: true})
  await writeFile(target, bytes)
  const e = extOf(p)
  const entry = rawOut[e] ??= {files: 0, bytes: 0}
  entry.files++
  entry.bytes += bytes.length
}
const unschemaedInfo = {}
for (const p of unschemaed) {
  const data = await read(p)
  if (!data) continue
  try {
    const dat = readDatFile('.datc64', data)
    unschemaedInfo[p] = {rows: dat.rowCount, row_width: dat.rowLength, variable_bytes: dat.dataVariable.length}
  } catch (e) { unschemaedInfo[p] = {error: String(e.message).slice(0, 80)} }
}

// Formats not exported: do the sampled paths resolve to a bundle location, and are they textual?
const skipped = {}
const dirs = {}
for (const p of paths) if (extOf(p) === '') { const d = p.split('/')[0]; dirs[d] = (dirs[d] || 0) + 1 }
for (const [e, f] of Object.entries(formats)) {
  if (textExts.has(e)) continue
  let kind = 'binary'
  let resolved = 0
  for (const [i, p] of f.samples.entries()) {
    const bytes = await read(p)
    if (bytes) resolved++
    if (bytes && i < 2 && kind === 'binary' && sniff(bytes)) kind = 'text'
    if (!RAW_EXTS.has(e) && !known.has(p.toLowerCase()) && !unschemaed.includes(p.toLowerCase())) delete fileHashes[p]
  }
  skipped[e] = {count: f.count, looks: kind, sampled: f.samples.length, sample_resolved: resolved}
}
await writeFile(resolve(out, 'raw.json'), JSON.stringify({
  tables: tableInfo, failures, inferred, unschemaed, unschemaedInfo, absentNames, datcl64Check: clCheck,
  textCounts, binaryInTextFormats: {counts: binaryCounts, samples: binaryPaths}, rawExports: rawOut,
  extensionlessTopDirs: Object.fromEntries(Object.entries(dirs).sort((a, b) => b[1] - a[1]).slice(0, 10)),
  skipped, indexStats: {paths: paths.length, file_records: index.filesInfo.byteLength / 20}, otherIndexes,
  bundles: bundleHashes, files: fileHashes, schema_hash: sha(schemaBytes), pathCount: paths.length
}))
