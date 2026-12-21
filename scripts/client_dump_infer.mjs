// Type inference for DAT columns the pinned schema cannot describe. Pure functions on a parsed datc64 file
// {rowCount, rowLength, readerFixed, readerVariable, dataVariable} (as returned by pathofexile-dat readDatFile).
// Command line (used by the tests): node client_dump_infer.mjs <file.datc64> array <offset>
//   (array takes an optional JSON list of other block start offsets)
//                                   node client_dump_infer.mjs <file.datc64> layout <columns json> [rowCounts json]
import { readFile } from 'node:fs/promises'
import { pathToFileURL } from 'node:url'

const NULL32 = 0xfefefefe
const MAGIC = Buffer.from([0xbb, 0xbb, 0xbb, 0xbb, 0xbb, 0xbb, 0xbb, 0xbb])

export function parseDat(bytes) {
  const buf = Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  const rowCount = buf.readUInt32LE(0)
  let boundary = -1
  for (let from = 4; ;) {
    const i = buf.indexOf(MAGIC, from)
    if (i < 0) break
    if (rowCount === 0 || (i - 4) % rowCount === 0) { boundary = i - 4; break }
    from = i + 1
  }
  if (boundary < 0) throw Error('variable data section not found')
  const fixed = buf.subarray(4, 4 + boundary)
  const variable = buf.subarray(4 + boundary)
  return {
    rowCount, rowLength: rowCount ? boundary / rowCount : 0, dataFixed: fixed, dataVariable: variable,
    readerFixed: new DataView(fixed.buffer, fixed.byteOffset, fixed.byteLength),
    readerVariable: new DataView(variable.buffer, variable.byteOffset, variable.byteLength)
  }
}

// UTF-16LE string at a variable data offset, or null when it has no terminator or is not readable text.
export function stringAt(dat, off) {
  const v = dat.dataVariable
  if (off < 8 || off >= v.length) return null
  let end = off
  while (end + 1 < v.length && (v[end] !== 0 || v[end + 1] !== 0)) end += 2
  if (end + 1 >= v.length) return null
  const text = Buffer.from(v.buffer, v.byteOffset + off, end - off).toString('utf16le')
  return /[\u0000-\u0008\u000b\u000c\u000e-\u001f�]/.test(text) ? null : text
}

const FIT_WIDTHS = [16, 8, 4, 2, 1]
const plausibleFloat = x => Number.isFinite(x) && x !== 0 && Math.abs(x) > 1e-6 && Math.abs(x) < 1e9

// Infer the element type of an array column at fixed offset `off`.
// Returns {empty: true} | {fail: reason} | {type, width, evidence, rows: [[element, ...] per row]}.
export function inferArray(dat, off, starts = []) {
  const fx = dat.readerFixed, vr = dat.readerVariable
  const varLen = dat.dataVariable.length
  const cells = []
  const offsets = new Map()
  for (let i = 0; i < dat.rowCount; i++) {
    const base = i * dat.rowLength + off
    const n = fx.getUint32(base, true), v = fx.getUint32(base + 8, true)
    cells.push([n, v])
    if (n > 0) {
      if (n > 1e6 || v >= varLen) return {fail: 'array count or offset out of range'}
      offsets.set(v, Math.max(offsets.get(v) || 0, n))
    }
  }
  if (!offsets.size) return {empty: true}
  const sorted = [...offsets.entries()].sort((a, b) => a[0] - b[0])
  // Every other block start in the variable data (other columns, strings) bounds where an array can end.
  const all = [...new Set([...starts, ...offsets.keys()])].sort((a, b) => a - b)
  const nextStart = o => {
    let lo = 0, hi = all.length
    while (lo < hi) { const mid = (lo + hi) >> 1; if (all[mid] <= o) lo = mid + 1; else hi = mid }
    return lo < all.length ? all[lo] : null
  }
  const gaps = sorted.map(([o, n]) => [nextStart(o), n, o]).filter(([next]) => next !== null)
    .map(([next, n, o]) => [next - o, n])
  let width = 0, evidence = ''
  let best = 0
  for (const w of FIT_WIDTHS) {
    const fit = gaps.filter(([d, n]) => d === n * w).length
    if (fit > best) { best = fit; width = w }
  }
  if (gaps.length && best >= Math.max(1, gaps.length / 2)) {
    evidence = `element width ${width} from ${best}/${gaps.length} packed offset gaps`
  } else {
    // Fall back to the widest width that keeps every array before the next one.
    const bound = Math.min(...gaps.map(([d, n]) => d / n), (varLen - sorted[sorted.length - 1][0]) / sorted[sorted.length - 1][1])
    width = FIT_WIDTHS.find(w => w <= bound) || 0
    evidence = `element width ${width} is the widest that fits (upper bound ${bound.toFixed(2)})`
  }
  if (!width) return {fail: 'no element width fits the variable data'}
  const last = sorted[sorted.length - 1]
  if (last[0] + last[1] * width > varLen) return {fail: 'last array runs past the variable data'}
  const total = cells.reduce((s, [n]) => s + n, 0)
  const read = (v, j) => v + j * width
  const each = fn => cells.map(([n, v]) => Array.from({length: n}, (_, j) => fn(read(v, j))))
  const sample = []
  for (const [n, v] of cells) for (let j = 0; j < n && sample.length < 3000; j++) sample.push(read(v, j))
  const u8 = o => vr.getUint8(o), u16 = o => vr.getUint16(o, true), u32 = o => vr.getUint32(o, true)
  const out = (type, rows, note) => ({type, width, evidence: evidence + (note ? '; ' + note : ''), elements: total, rows})
  if (width === 1) {
    return sample.every(o => u8(o) <= 1) ? out('bool', each(o => u8(o) === 1), 'all values 0 or 1')
      : out('u8', each(u8))
  }
  if (width === 2) return out('i16', each(o => vr.getInt16(o, true)))
  if (width === 4) {
    const ints = sample.map(o => vr.getInt32(o, true))
    const floats = sample.map(o => vr.getFloat32(o, true))
    if (ints.some(x => Math.abs(x) > (1 << 24)) && floats.every(plausibleFloat))
      return out('f32', each(o => Number(vr.getFloat32(o, true).toPrecision(7))), 'values are plausible floats, not small integers')
    return out('i32', each(o => vr.getInt32(o, true)))
  }
  if (width === 8) {
    const hi = o => u32(o + 4), lo = o => u32(o)
    if (sample.every(o => hi(o) === 0 && stringAt(dat, lo(o)) !== null))
      return out('string', each(o => stringAt(dat, lo(o))), 'every element is an offset of readable UTF-16 text')
    if (sample.some(o => lo(o) === NULL32) && sample.every(o => (hi(o) === 0 || hi(o) === NULL32) && (lo(o) === NULL32 || lo(o) < 5e6)))
      return out('row', each(o => lo(o) === NULL32 ? null : {r: lo(o)}), 'row keys with the null marker 0xfefefefe')
    const doubles = sample.map(o => vr.getFloat64(o, true))
    if (sample.some(o => hi(o) !== 0) && doubles.every(plausibleFloat))
      return out('f64', each(o => vr.getFloat64(o, true)))
    return out('i64', each(o => Number(vr.getBigInt64(o, true))), 'may be row keys without nulls')
  }
  // width 16
  const keyLike = o => (u32(o) === NULL32 || u32(o) < 5e6) && (u32(o + 4) === 0 || u32(o + 4) === NULL32)
  if (sample.every(keyLike))
    return out('foreignrow', each(o => u32(o) === NULL32 ? null : {r: u32(o)}), 'foreign row keys, target table unknown')
  return out('raw16', each(o => Buffer.from(vr.buffer, vr.byteOffset + o, 16).toString('hex')))
}

const WIDTH = {bool: 1, i8: 1, u8: 1, i16: 2, u16: 2, i32: 4, u32: 4, f32: 4, enumrow: 4, i64: 8, u64: 8, f64: 8,
  string: 8, row: 8, foreignrow: 16, array: 16}
export const columnWidth = c => c.array ? 16 : WIDTH[c.type] * (c.interval ? 2 : 1)

// For a table whose schema width is smaller than the file's row width, find where the extra bytes sit.
// cols: [{type, array, interval, bound}] in schema order. `bound` is the row count of a referenced table.
// Scores every insertion point by how many sampled cells of the shifted columns look wrong.
// Returns {delta, at, tied: [positions], scores: {position: score}} (at = the last best position).
export function inferLayout(dat, cols) {
  const widths = cols.map(columnWidth)
  const width = widths.reduce((a, b) => a + b, 0)
  const delta = dat.rowLength - width
  if (delta <= 0 || !dat.rowCount) return null
  const fx = dat.readerFixed
  const varLen = dat.dataVariable.length
  const rows = []
  const step = Math.max(1, Math.floor(dat.rowCount / 300))
  for (let i = 0; i < dat.rowCount; i += step) rows.push(i)
  const bad = (c, base) => {
    if (c.array) {
      const n = fx.getUint32(base, true), v = fx.getUint32(base + 8, true)
      return n > 1e5 || (n > 0 && v + n > varLen) ? 1 : 0
    }
    if (c.type === 'string') return stringAt(dat, fx.getUint32(base, true)) === null ? 1 : 0
    if (c.type === 'row' || c.type === 'foreignrow') {
      const lo = fx.getUint32(base, true), hi = fx.getUint32(base + 4, true)
      return (lo === NULL32 || lo < (c.bound || 5e6)) && (hi === 0 || hi === NULL32) ? 0 : 1
    }
    if (c.type === 'bool') return fx.getUint8(base) > 1 ? 1 : 0
    if (c.type === 'f32') { const x = fx.getFloat32(base, true); return Number.isFinite(x) && Math.abs(x) < 1e12 ? 0 : 1 }
    return 0
  }
  const scores = {}
  for (let k = 0; k <= cols.length; k++) {
    let score = 0
    for (const r of rows) {
      let off = 0
      for (let j = 0; j < cols.length; j++) {
        if (j === k) off += delta
        score += bad(cols[j], r * dat.rowLength + off)
        off += widths[j]
      }
    }
    scores[k] = score
  }
  const min = Math.min(...Object.values(scores))
  const tied = Object.keys(scores).filter(k => scores[k] === min).map(Number)
  return {delta, at: tied[tied.length - 1], tied, scores}
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [file, mode, arg, extra] = process.argv.slice(2)
  const dat = parseDat(await readFile(file))
  const result = mode === 'array' ? inferArray(dat, Number(arg), extra ? JSON.parse(extra) : []) : inferLayout(dat, JSON.parse(arg))
  process.stdout.write(JSON.stringify(result))
}
