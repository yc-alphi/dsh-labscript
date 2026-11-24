import assert from 'node:assert/strict'
import test from 'node:test'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { apply } from '../lib/index.js'

const here = path.dirname(fileURLToPath(import.meta.url))
const fixture = path.join(here, 'fixtures', 'fake-bridge.mjs')

function makePlugin(overrides) {
  const tools = new Map()
  const skills = []
  const ctx = {
    tools: { register(tool) { tools.set(tool.name, tool); return () => {} } },
    skills: { register(skill) { skills.push(skill); return () => {} } },
    logger: { info() {}, debug() {}, warn() {} },
  }
  const dshHome = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-labscript-runtime-test-'))
  const runtime = apply(ctx, Object.assign({
    python: process.execPath,
    bridgeScript: fixture,
    dshHome,
    engage: { timeoutS: 5 },
  }, overrides || {}))
  return { tools, skills, ctx, runtime, dshHome }
}

test('backend defaults to the simulator, not real hardware', () => {
  const plugin = makePlugin()
  assert.equal(plugin.runtime.config.backend, 'mock-labscript')
})

test('pending run state is persisted and reloaded after a restart', async () => {
  const plugin = makePlugin()
  await plugin.tools.get('labs_engage').execute({ note: 'persist test' }, { agent: {}, callId: 'c1' })
  // Pending state keeps the mapped folder (the raw one is in remote_run_folder) so that a
  // mapped path quoted back by the agent still refers to the same run.
  assert.equal(plugin.runtime.state.pending.run_folder, '/mnt/lab/runs/run_000001')
  assert.equal(plugin.runtime.state.pending.remote_run_folder, '/tmp/runs/run_000001')
  const reloaded = makePlugin({ dshHome: plugin.dshHome })
  assert.equal(reloaded.runtime.state.pending.run_folder, '/mnt/lab/runs/run_000001')
  await reloaded.tools.get('labs_wait').execute({}, { agent: {}, callId: 'c2' })
  assert.equal(reloaded.runtime.state.pending, null)
  const after = makePlugin({ dshHome: plugin.dshHome })
  assert.equal(after.runtime.state.pending, null)
})

test('labs_doctor reports bridge and local checks', async () => {
  const plugin = makePlugin()
  const result = await plugin.tools.get('labs_doctor').execute({}, { agent: {}, callId: 'd' })
  assert.equal(result.version, plugin.runtime.version)
  const names = result.checks.map((check) => check.name)
  assert.ok(names.includes('config'))
  assert.ok(names.includes('python-path'))
  assert.ok(names.includes('numpy'))
})

test('a corrupt config file fails loudly instead of silently using the simulator', async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-labscript-corrupt-'))
  const file = path.join(home, 'labscript.config.json')
  fs.writeFileSync(file, '{ "backend": "labscript", ')
  const plugin = makePlugin({ dshHome: home })
  await assert.rejects(
    plugin.tools.get('labs_status').execute({}, { agent: {}, callId: 'c1' }),
    (error) => error.code === 'BAD_CONFIG' && /config file is unusable/.test(error.message),
  )
  // The settings page reads this getter: it has to keep loading so the file can be repaired.
  assert.equal(plugin.runtime.config.backend, 'mock-labscript')
  const doctor = await plugin.runtime.doctor()
  const row = doctor.checks.find((check) => check.name === 'config-file')
  assert.ok(row && row.status === 'fail', JSON.stringify(doctor.checks))
  // A failed read is never cached: fixing the file repairs the very next call.
  fs.writeFileSync(file, JSON.stringify({ backend: 'labscript', python: process.execPath }))
  const ok = await plugin.tools.get('labs_status').execute({}, { agent: {}, callId: 'c2' })
  assert.equal(ok.n_shots, 2)
})

