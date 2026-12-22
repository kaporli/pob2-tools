// Length of the rearm animation of each trap model (#333): the time a trap without a stated rearm time takes to rearm.
// Usage: node trap_rearm_animation.mjs <install root> <tools dir> <out json>
// Reads the animation metadata of the trap base types from the installed bundles. The base items name the model folder in their visual
// identity (held model), and the Endgame bases share the folder of the base they upgrade.
import { readFile, writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const FOLDER = 'art/models/items/weapons/twohandweapons/traps/basetypes/'
const NAME = 'detonate_nondestructive_01'
const LEGS = 'art/particles/supports/skitterbots/rig.amd'  // the model of the traps the Skitterbots support gives legs
const LEGS_NAME = 'trigger_rearm_02'
const [root, tools, out] = process.argv.slice(2)
const req = createRequire(resolve(tools, 'package.json'))
const base = resolve(req.resolve('pathofexile-dat/bundles.js'), '..')
const imp = n => import(pathToFileURL(resolve(base, n)))
const { decompressedBundleSize, decompressSliceInBundle } = await imp('bundles/bundle.js')
const { readIndexBundle } = await imp('bundles/index-bundle.js')
const { unpackPaths } = await imp('bundles/index-paths.js')
const { murmur64a } = await imp('utils/murmur2.js')

const dir = resolve(root, 'Bundles2')
const raw = async n => { const r = await readFile(resolve(dir, n)); return new Uint8Array(r.buffer, r.byteOffset, r.byteLength) }
const unpacked = u => { const d = new Uint8Array(decompressedBundleSize(u)); decompressSliceInBundle(u, 0, d); return d }
const index = readIndexBundle(unpacked(await raw('_.index.bin')))
const names = []
const info = new DataView(index.bundlesInfo.buffer, index.bundlesInfo.byteOffset, index.bundlesInfo.byteLength)
for (let o = 0; o < index.bundlesInfo.byteLength;) {
  const n = info.getInt32(o, true)
  names.push(new TextDecoder().decode(index.bundlesInfo.subarray(o + 4, o + 4 + n)) + '.bundle.bin')
  o += 8 + n
}
const wanted = new Map()
for (const p of unpackPaths(unpacked(index.pathRepsBundle))) {
  const q = p.toLowerCase()
  if (q.startsWith(FOLDER) && q.endsWith('.amd')) wanted.set(Buffer.from(murmur64a(q)).toString('hex'), q.slice(FOLDER.length))
  else if (q === LEGS) wanted.set(Buffer.from(murmur64a(q)).toString('hex'), LEGS)
}
const files = Buffer.from(index.filesInfo.buffer, index.filesInfo.byteOffset, index.filesInfo.byteLength)
const found = {}
for (let i = 0; i < files.length; i += 20) {
  const p = wanted.get(files.toString('hex', i, i + 8))
  if (p === undefined) continue
  const bytes = new Uint8Array(files.readInt32LE(i + 16))
  decompressSliceInBundle(await raw(names[files.readInt32LE(i + 8)]), files.readInt32LE(i + 12), bytes)
  const m = new RegExp('"' + (p === LEGS ? LEGS_NAME : NAME) + '"\\s+\\w+\\s+(\\d+)').exec(Buffer.from(bytes.buffer).toString('utf16le'))
  if (m) found[p] = Number(m[1])
}
const sorted = Object.fromEntries(Object.entries(found).sort(([a], [b]) => (a < b ? -1 : 1)))
await writeFile(out, JSON.stringify({ animation: NAME, animation_with_legs: LEGS_NAME, milliseconds: sorted }, null, 1) + '\n')
console.log(Object.keys(sorted).length, 'trap models')
