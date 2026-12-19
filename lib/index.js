/**
 * dsh-labscript -- DeepSeek Harness host adapter.
 *
 * The tools, their execution and their workflow instructions live in the
 * labscript-mcp package. This file only adapts that host-agnostic core to DSH:
 * it injects DSH's allowed-once approval service, mounts the tools and the
 * runtime skill, and serves the small configuration/doctor HTTP API used by
 * lib/client.js.
 *
 * A separate stdio MCP server ships in labscript-mcp; do not run it and this
 * plugin against the same runmanager at the same time.
 */
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import {
  createRuntime,
  createToolDefs,
  LabError,
  WORKFLOW_INSTRUCTIONS,
  writeUiConfig,
} from 'labscript-mcp'

export const name = 'dsh-labscript'
export const inject = ['tools', 'skills']

const PACKAGE = JSON.parse(fs.readFileSync(new URL('../package.json', import.meta.url), 'utf8'))
const API_PREFIX = '/dsh-labscript/api'
const MAX_BODY_BYTES = 64 * 1024
const LOOSE_OUTPUT_SCHEMA = { type: 'object', additionalProperties: true }
const SKILL_DESCRIPTION = 'Control a labscript-suite experiment through the labs_* tools: read the runmanager panel, write globals and scans, submit runs without blocking, wait for completion, run YAML fixed-operation protocols with postprocess write-back and an optional lyse analysis, run your own multishot analysis scripts, read run HDF5 data, restore panel snapshots.'
const SKILL_WHEN_TO_USE = 'When the user asks to inspect or change the labscript panel, run shots or scans, run a fixed experiment protocol, or read results of a labscript run.'

function approvalServiceOf(ctx) {
  try { return typeof ctx.get === 'function' ? ctx.get('approval') : undefined } catch { return undefined }
}

function makeApprover(ctx) {
  return async ({ toolName, reason, exec }) => {
    const approval = approvalServiceOf(ctx)
    if (!approval) {
      throw new LabError('APPROVAL_UNAVAILABLE', 'no approval service is composed; refusing to run a real-hardware action')
    }
    return approval.request({
      agent: exec ? exec.agent : undefined,
      toolName: toolName,
      callId: exec ? exec.callId : undefined,
      reason: reason,
      displayReason: reason,
      signal: exec ? exec.signal : undefined,
    })
  }
}

function makeApprovalStatus(ctx) {
  return () => {
    const approval = approvalServiceOf(ctx)
    return approval
      ? { status: 'ok', detail: 'approval service available' }
      : { status: 'warn', detail: 'no approval service', hint: 'real-hardware engage/protocol run will be refused' }
  }
}

function registerTools(ctx, runtime) {
  for (const definition of createToolDefs(runtime)) {
    ctx.tools.register({
      name: definition.name,
      description: definition.description,
      parameters: definition.inputSchema,
      isConcurrencySafe: definition.isConcurrencySafe,
      output: { schema: LOOSE_OUTPUT_SCHEMA, render: definition.render },
      execute: definition.execute,
    })
  }
}

function registerSkill(ctx) {
  ctx.skills.register({
    name: 'labscript',
    description: SKILL_DESCRIPTION,
    whenToUse: SKILL_WHEN_TO_USE,
    source: 'runtime',
    content: WORKFLOW_INSTRUCTIONS,
    invocation: { modelInvocable: true, userInvocable: true },
  })
}

function sendJson(response, status, body) {
  response.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' })
  response.end(JSON.stringify(body))
}

function readJsonBody(request) {
  return new Promise((resolve, reject) => {
    const chunks = []
    let size = 0
    request.on('data', (chunk) => {
      size += chunk.length
      if (size > MAX_BODY_BYTES) {
        reject(new Error('request body too large'))
        request.destroy()
        return
      }
      chunks.push(chunk)
    })
    request.on('end', () => {
      try {
        resolve(chunks.length === 0 ? {} : JSON.parse(Buffer.concat(chunks).toString('utf8')))
      } catch (error) {
        reject(new Error('request body is not JSON'))
      }
    })
    request.on('error', reject)
  })
}

function isTrustedRequest(ctx, request) {
  let connection
  try {
    connection = typeof ctx.get === 'function' ? ctx.get('connection') : undefined
  } catch {
    connection = undefined
  }
  if (connection === undefined) return false
  try {
    if (typeof connection.isTrusted === 'function' && connection.isTrusted(request) === true) return true
    if (typeof connection.requestRejection === 'function') {
      const code = connection.requestRejection(request)
      return code === undefined || code === null || code === false
    }
  } catch {
    /* fall through to reject */
  }
  return false
}

function registerRoutes(ctx, runtime) {
  const webServer = typeof ctx.get === 'function' ? ctx.get('webServer') : ctx.webServer
  if (!webServer || typeof webServer.register !== 'function') return
  const handler = async (request, response) => {
    const url = new URL(request.url || '/', 'http://127.0.0.1')
    if (!url.pathname.startsWith(API_PREFIX)) {
      sendJson(response, 404, { ok: false, error: 'not found' })
      return
    }
    if (!isTrustedRequest(ctx, request)) {
      sendJson(response, 403, { ok: false, error: 'untrusted request origin' })
      return
    }
    const route = url.pathname.slice(API_PREFIX.length).replace(/\/+$/, '') || '/'
    try {
      if (route === '/config' && request.method === 'GET') {
        const config = runtime.config
        const doctorInfo = { configFile: runtime.uiConfigPath(), stateFile: runtime.statePath(), python: config.python }
        sendJson(response, 200, {
          ok: true,
          version: runtime.version,
          packageName: PACKAGE.name,
          ...doctorInfo,
          config: {
            backend: config.backend,
            python: config.python,
            runmanager: config.runmanager,
            protocolsDir: config.protocolsDir,
          },
        })
        return
      }
      if (route === '/config' && request.method === 'POST') {
        const body = await readJsonBody(request)
        const stored = writeUiConfig(body, runtime.uiHome)
        sendJson(response, 200, { ok: true, config: stored })
        return
      }
      if (route === '/doctor' && request.method === 'POST') {
        const result = await runtime.doctor()
        sendJson(response, 200, { ok: true, ...result })
        return
      }
      sendJson(response, 404, { ok: false, error: 'not found' })
    } catch (error) {
      sendJson(response, 400, { ok: false, error: error && error.message ? error.message : String(error) })
    }
  }
  ctx.effect(() => webServer.register({ kind: 'prefix', path: API_PREFIX, handler }))
}

// DSH used to own the Python bridge defaults. Keep its historical artifact
// locations while the shared core uses the neutral labscript-mcp defaults.
function dshStateDir(rawConfig) {
  const source = rawConfig && typeof rawConfig === 'object' ? rawConfig : {}
  if (typeof source.dshHome === 'string' && source.dshHome !== '') return source.dshHome
  const fromEnv = process.env.DSH_HOME
  if (typeof fromEnv === 'string' && fromEnv.trim() !== '') return fromEnv
  return path.join(os.homedir(), '.dsh')
}

function withDshDefaults(rawConfig) {
  const source = rawConfig && typeof rawConfig === 'object' ? rawConfig : {}
  const config = Object.assign({}, source)
  delete config.dshHome
  const artifactHome = path.join(os.homedir(), '.dsh-labscript')
  if (!config.panelHistoryDir) config.panelHistoryDir = path.join(artifactHome, 'panel_history')
  const mock = source.mock && typeof source.mock === 'object' && !Array.isArray(source.mock)
    ? Object.assign({}, source.mock)
    : {}
  if (!mock.stateDir) mock.stateDir = path.join(artifactHome, 'mock')
  config.mock = mock
  return config
}

export function apply(ctx, config) {
  const runtime = createRuntime(withDshDefaults(config), {
    stateDir: dshStateDir(config),
    uiConfigEnabled: true,
    approver: makeApprover(ctx),
    approvalStatus: makeApprovalStatus(ctx),
    packageName: PACKAGE.name,
    packageVersion: PACKAGE.version,
    configHint: 'fix the DSH profile cordis.patch.yml config',
  })
  registerTools(ctx, runtime)
  registerSkill(ctx)
  registerRoutes(ctx, runtime)
  const logger = ctx.logger
  if (logger && typeof logger.info === 'function') {
    const current = runtime.config
    logger.info('[dsh-labscript] v' + runtime.version + ' backend=' + current.backend + ' python=' + (current.python || '<unset>'))
    if (current.backend === 'labscript' && !current.python) {
      logger.warn('[dsh-labscript] backend is labscript but config.python is empty; every hardware tool will fail')
    }
  }
  return runtime
}

export { LabError }
