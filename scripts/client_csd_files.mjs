// Local-only reader of every stat description file (Data/StatDescriptions/**/*.csd) in the Steam bundles.
// Usage: node client_csd_files.mjs <install root> <tools dir> <output dir>
// Writes each file's default (English) text, UTF-8, under the output dir with its path below Data/StatDescriptions.
// Uses the bundle index and loader of the pinned pathofexile-dat package in the tools directory. Read only.
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { resolve, dirname, sep } from 'node:path'
import { pathToFileURL } from 'node:url'

const [root, tools, outdir] = process.argv.slice(2)
const req = createRequire(resolve(tools, 'package.json'))
const lib = name => import(pathToFileURL(req.resolve('pathofexile-dat/' + name + '.js')))
const { FileLoader } = await lib('bundles')
const dist = resolve(tools, 'node_modules/pathofexile-dat/dist/bundles/')
const load = name => import(pathToFileURL(resolve(dist, name)))
const { readIndexBundle } = await load('index-bundle.js')
const { decompressSliceInBundle, decompressedBundleSize } = await load('bundle.js')
const { getDirContent } = await load('index-paths.js')
const bundleDir = resolve(root, 'Bundles2')
const fetchFile = async name => {
  const path = resolve(bundleDir, name)
  if (!path.startsWith(bundleDir + sep)) throw Error('invalid bundle path')
  return await readFile(path)
}
const unpack = bytes => {
  const out = new Uint8Array(decompressedBundleSize(bytes))
  decompressSliceInBundle(bytes, 0, out)
  return out
}
const index = readIndexBundle(unpack(await fetchFile('_.index.bin')))
const pathReps = unpack(index.pathRepsBundle)
const files = []
const walk = dir => {
  const found = getDirContent(dir, pathReps, index.dirsInfo)
  files.push(...found.files)
  found.dirs.forEach(walk)
}
walk('data/statdescriptions')
const loader = await FileLoader.create({ fetchFile })
for (const f of files.filter(f => f.endsWith('.csd')).sort()) {
  const text = Buffer.from(await loader.getFileContents(f)).toString('utf16le').replace(/^﻿/, '')
  // Keep the default (English) text: drop every `lang "..."` block up to the next description, as chayula_dat.mjs does.
  let skip = false
  const kept = text.split(/\r?\n/).filter(line => {
    if (/^\tlang /.test(line)) skip = true
    else if (!line.startsWith('\t')) skip = false
    return !skip
  })
  const target = resolve(outdir, f.replace('data/statdescriptions/', ''))
  await mkdir(dirname(target), { recursive: true })
  await writeFile(target, kept.join('\n'))
}
console.log(files.length, 'files')
