import assert from 'node:assert/strict'
import test from 'node:test'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { Readable } from 'node:stream'
import { fileURLToPath } from 'node:url'
import { WORKFLOW_INSTRUCTIONS } from 'labscript-mcp'
import { apply, name } from '../lib/index.js'

const here = path.dirname(fileURLToPath(import.meta.url))
const fixture = path.join(here, 'fixtures', 'fake-bridge.mjs')
const API_PREFIX = '/dsh-labscript/api'

function response() {
  return {
    status: 0,
    headers: null,
    body: '',
    writeHead(status, headers) { this.status = status; this.headers = headers },
    end(chunk) { this.body += chunk === undefined ? '' : String(chunk) },
    json() { return JSON.parse(this.body) },
  }
}

function getRequest(url) {
  return { url, method: 'GET' }
}

function postRequest(url, body) {
  const request = Readable.from([Buffer.from(JSON.stringify(body), 'utf8')])
  request.url = url
  request.method = 'POST'
  return request
}

function makePlugin(options = {}) {
  const tools = new Map()
  const skills = []
  const routes = []
  const approvals = []
  const ctx = {
    tools: { register(tool) { tools.set(tool.name, tool); return () => {} } },
    skills: { register(skill) { skills.push(skill); return () => {} } },
    effect(factory) {
      const disposer = factory()
      return typeof disposer === 'function' ? disposer : () => {}
    },
    get(service) {
      if (service === 'approval') {
        if (options.noApproval) return undefined
        return {
          async request(request) {
            approvals.push(request)
            return options.approvalOutcome || 'allowed-once'
          },
        }
      }
      if (service === 'webServer') {
        return { register(route) { routes.push(route); return () => {} } }
      }
      if (service === 'connection') {
        return { isTrusted() { return options.trusted !== false } }
      }
      return undefined
    },
    logger: { info() {}, debug() {}, warn() {} },
  }
  const stateDir = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-labscript-shell-'))
  const runtime = apply(ctx, Object.assign({
    python: process.execPath,
    bridgeScript: fixture,
    backend: 'labscript',
    dshHome: stateDir,
    engage: { timeoutS: 5 },
  }, options.config || {}))
  return { ctx, tools, skills, routes, approvals, runtime, stateDir }
}

const exec = { agent: { id: 'agent-1' }, callId: 'call-1', signal: undefined }

test('DSH adapter mounts ten tools and the runtime skill', () => {
  const plugin = makePlugin()
  assert.equal(name, 'dsh-labscript')
  assert.deepEqual([...plugin.tools.keys()].sort(), [
    'labs_analysis', 'labs_branch', 'labs_data', 'labs_doctor', 'labs_engage',
    'labs_protocol', 'labs_restore', 'labs_set', 'labs_status', 'labs_wait',
  ])
  const status = plugin.tools.get('labs_status')
  assert.equal(status.isConcurrencySafe(), true)
  assert.equal(status.parameters.type, 'object')
  assert.equal(status.output.schema.additionalProperties, true)
  assert.equal(typeof status.output.render, 'function')
  assert.equal(plugin.tools.get('labs_engage').isConcurrencySafe(), false)

  assert.equal(plugin.skills.length, 1)
  assert.equal(plugin.skills[0].name, 'labscript')
  assert.equal(plugin.skills[0].source, 'runtime')
  assert.equal(plugin.skills[0].content, WORKFLOW_INSTRUCTIONS)
  assert.deepEqual(plugin.skills[0].invocation, { modelInvocable: true, userInvocable: true })
})

test('DSH adapter keeps its state and artifact defaults', () => {
  const plugin = makePlugin({ config: { panelHistoryDir: '', mock: {} }, noApproval: true })
  assert.equal(plugin.runtime.packageName, 'dsh-labscript')
  assert.equal(plugin.runtime.version, '0.4.0')
  assert.equal(plugin.runtime.uiConfigPath(), path.join(plugin.stateDir, 'labscript.config.json'))
  assert.equal(plugin.runtime.uiHome, plugin.stateDir)
  assert.equal(plugin.runtime.config.panelHistoryDir, path.join(os.homedir(), '.dsh-labscript', 'panel_history'))
  assert.equal(plugin.runtime.config.mock.stateDir, path.join(os.homedir(), '.dsh-labscript', 'mock'))
})

test('allowed-once approval is passed through to the DSH approval service', async () => {
  const plugin = makePlugin()
  const engaged = await plugin.tools.get('labs_engage').execute({ note: 'shell approval test' }, exec)
  assert.equal(engaged.accepted, true)
  assert.equal(plugin.approvals.length, 1)
  assert.equal(plugin.approvals[0].toolName, 'labs_engage')
  assert.equal(plugin.approvals[0].callId, 'call-1')
  assert.equal(plugin.approvals[0].agent.id, 'agent-1')
  assert.equal(plugin.approvals[0].displayReason, plugin.approvals[0].reason)
  assert.match(plugin.approvals[0].reason, /purpose: shell approval test/)
})

test('a rejected approval fails closed and no second approval state is invented', async () => {
  const plugin = makePlugin({ approvalOutcome: 'rejected' })
  await assert.rejects(
    plugin.tools.get('labs_engage').execute({}, exec),
    (error) => error.code === 'APPROVAL_DENIED',
  )
  assert.equal(plugin.approvals.length, 1)
})

test('a missing DSH approval service refuses real-hardware actions', async () => {
  const plugin = makePlugin({ noApproval: true })
  await assert.rejects(plugin.tools.get('labs_engage').execute({}, exec), /no approval service/)
  assert.equal(plugin.approvals.length, 0)
})

test('DSH routes expose config, doctor and trusted-origin handling under /dsh-labscript/api', async () => {
  const plugin = makePlugin()
  assert.equal(plugin.routes.length, 1)
  const route = plugin.routes[0]
  assert.equal(route.kind, 'prefix')
  assert.equal(route.path, API_PREFIX)

  const configResponse = response()
  await route.handler(getRequest(API_PREFIX + '/config'), configResponse)
  assert.equal(configResponse.status, 200)
  const config = configResponse.json()
  assert.equal(config.ok, true)
  assert.equal(config.version, '0.4.0')
  assert.equal(config.packageName, 'dsh-labscript')
  assert.equal(config.config.backend, 'labscript')
  assert.equal(config.configFile, path.join(plugin.stateDir, 'labscript.config.json'))
  assert.equal(config.stateFile, path.join(plugin.stateDir, 'labscript-state.json'))
  assert.equal(config.python, process.execPath)

  const stored = { backend: 'mock-labscript', python: process.execPath, runmanager: {}, protocolsDir: plugin.stateDir }
  const saveResponse = response()
  await route.handler(postRequest(API_PREFIX + '/config', stored), saveResponse)
  assert.equal(saveResponse.status, 200)
  assert.equal(saveResponse.json().config.backend, 'mock-labscript')
  assert.equal(JSON.parse(fs.readFileSync(path.join(plugin.stateDir, 'labscript.config.json'), 'utf8')).backend, 'mock-labscript')

  const reloaded = response()
  await route.handler(getRequest(API_PREFIX + '/config'), reloaded)
  assert.equal(reloaded.json().config.backend, 'mock-labscript')

  const doctorResponse = response()
  await route.handler({ url: API_PREFIX + '/doctor', method: 'POST' }, doctorResponse)
  assert.equal(doctorResponse.status, 200)
  assert.equal(doctorResponse.json().ok, true)
  assert.equal(typeof doctorResponse.json().version, 'string')

  const untrusted = makePlugin({ trusted: false })
  const denied = response()
  await untrusted.routes[0].handler(getRequest(API_PREFIX + '/config'), denied)
  assert.equal(denied.status, 403)
  assert.equal(denied.json().ok, false)

  const missing = response()
  await route.handler(getRequest('/another/prefix/config'), missing)
  assert.equal(missing.status, 404)
})
