// One-command browser verification for the D11 attachment picker.
//
//   cd vue/admin && node media-picker-harness/run.mjs
//
// It starts Vite for this harness, launches headless Chrome through the
// DevTools Protocol, drives the real ConversationsView (open -> load more ->
// use -> send) and fails with exit code 1 if any assertion is false.
// Only @wa/api-client and authStore are stubbed; see README.md.

import { spawn } from 'node:child_process'
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const adminDir = path.resolve(here, '..')
const viteBin = path.resolve(adminDir, 'node_modules/vite/bin/vite.js')
const REAL = process.env.HARNESS_REAL === '1'
const FE_PORT = Number(process.env.HARNESS_FE_PORT ?? (REAL ? 5275 : 5274))
const CDP_PORT = Number(process.env.HARNESS_CDP_PORT ?? 9334)
const VITE_CONFIG = REAL ? 'vite.real.config.mjs' : 'vite.config.mjs'
const RUN_ID = REAL ? 'picker-real' : 'picker'
const APP = `http://127.0.0.1:${FE_PORT}/media-picker-harness/${REAL ? 'real.html' : ''}`
const REAL_QUERY = new URLSearchParams({
  tenant: process.env.HARNESS_TENANT_CODE ?? '',
  user: process.env.HARNESS_USER ?? '',
  pass: process.env.HARNESS_PASSWORD ?? '',
})

const chromeCandidates = [
  process.env.CHROME_BIN,
  '/usr/bin/google-chrome',
  '/usr/bin/google-chrome-stable',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
].filter(Boolean)

function resolveChrome() {
  for (const candidate of chromeCandidates) {
    if (existsSync(candidate)) return candidate
    if (!candidate.includes('/')) return candidate
  }
  throw new Error(
    'Chrome not found. Set CHROME_BIN to a Chrome/Chromium binary.',
  )
}

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))

async function waitHttp(url, timeoutMs, isReady) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url)
      if (await isReady(response)) return response
    } catch {
      // not up yet
    }
    await sleep(200)
  }
  throw new Error(`timed out waiting for ${url}`)
}

function startProcess(command, args, options) {
  const child = spawn(command, args, { ...options, stdio: ['ignore', 'pipe', 'pipe'] })
  let output = ''
  child.stdout?.on('data', chunk => { output += chunk })
  child.stderr?.on('data', chunk => { output += chunk })
  child.on('exit', code => {
    if (code !== 0 && !output.trim()) output = `exited with code ${code}`
  })
  return { child, output: () => output }
}

async function waitExit(child, timeoutMs) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    if (child.exitCode !== null || child.signalCode !== null) return
    await sleep(100)
  }
}

async function main() {
  if (REAL && !process.env.HARNESS_TENANT_CODE) {
    throw new Error(
      'Real mode needs HARNESS_TENANT_CODE, HARNESS_USER, HARNESS_PASSWORD and a running service at 127.0.0.1:8100.',
    )
  }
  if (!existsSync(viteBin)) {
    throw new Error(
      `Vite not installed at ${viteBin}. Run: pnpm install --frozen-lockfile --prefer-offline`,
    )
  }
  if (typeof WebSocket === 'undefined') {
    throw new Error('Node 22+ is required (global WebSocket).')
  }
  const chrome = resolveChrome()
  const profile = mkdtempSync(path.join(tmpdir(), 'd11-picker-'))
  const vite = startProcess(
    process.execPath,
    [viteBin, '--config', path.join(here, VITE_CONFIG), '--port', String(FE_PORT), '--strictPort'],
    { cwd: adminDir },
  )
  const chromeProcess = startProcess(chrome, [
    '--headless=new',
    `--remote-debugging-port=${CDP_PORT}`,
    '--remote-allow-origins=*',
    `--user-data-dir=${profile}`,
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-gpu',
    '--window-size=1440,1000',
    'about:blank',
  ], {})
  let ws
  try {
    await waitHttp(APP, 60_000, response => response.status === 200)
    const version = await waitHttp(
      `http://127.0.0.1:${CDP_PORT}/json/version`,
      30_000,
      async response => response.ok,
    )
    const browser = (await version.json())?.Browser ?? 'unknown'
    const target = await (
      await fetch(`http://127.0.0.1:${CDP_PORT}/json/new?about:blank`, {
        method: 'PUT',
      })
    ).json()

    ws = new WebSocket(target.webSocketDebuggerUrl)
    await new Promise((resolve, reject) => {
      ws.onopen = resolve
      ws.onerror = reject
    })
    let seq = 0
    const pending = new Map()
    ws.onmessage = event => {
      const message = JSON.parse(event.data)
      if (!message.id || !pending.has(message.id)) return
      const { resolve, reject } = pending.get(message.id)
      pending.delete(message.id)
      if (message.error) reject(new Error(JSON.stringify(message.error)))
      else resolve(message.result)
    }
    const send = (method, params = {}) => {
      const id = ++seq
      ws.send(JSON.stringify({ id, method, params }))
      return new Promise((resolve, reject) => pending.set(id, { resolve, reject }))
    }
    const evaluate = async (expression, awaitPromise = false) => {
      const result = await send('Runtime.evaluate', {
        expression,
        awaitPromise,
        returnByValue: true,
        timeout: 180_000,
      })
      if (result.exceptionDetails) {
        throw new Error(JSON.stringify(result.exceptionDetails))
      }
      return result.result.value
    }

    await send('Page.enable')
    await send('Runtime.enable')
    await send('Emulation.setDeviceMetricsOverride', {
      width: 1440,
      height: 1000,
      deviceScaleFactor: 1,
      mobile: false,
    })
    const url = REAL ? `${APP}?${REAL_QUERY.toString()}` : `${APP}?run=picker`
    await send('Page.navigate', { url })
    // 90s, not 30s: the first run in a fresh worktree pays Vite's dependency
    // pre-bundling (esbuild optimize) on top of the app transform, which can
    // blow past 30s and surface as an opaque "window.__run is not a function".
    let ready = false
    for (let index = 0; index < 900; index += 1) {
      try {
        if (await evaluate(`window.__ready === true && window.__RUN_ID === '${RUN_ID}'`)) {
          ready = true
          break
        }
      } catch {
        // page context not created yet
      }
      await sleep(100)
    }
    if (!ready) {
      throw new Error(
        'picker harness page did not become ready within 90s (Vite cold start or a module load error; see the vite output above)',
      )
    }

    const result = await evaluate('window.__run()', true)
    const assertions = (result?.assertions ?? {})
    const failures = Object.entries(assertions).filter(([, value]) => value !== true)
    console.log(`Chrome: ${browser}`)
    console.log(`UA: ${result?.ua}`)
    for (const [name, value] of Object.entries(assertions)) {
      console.log(`${value === true ? 'PASS' : 'FAIL'}  ${name}`)
    }
    if (process.env.HARNESS_OUT) {
      writeFileSync(process.env.HARNESS_OUT, JSON.stringify(result, null, 2))
      console.log(`Result written to ${process.env.HARNESS_OUT}`)
    }
    console.log(
      `RESULT: ${Object.keys(assertions).length - failures.length}/${Object.keys(assertions).length} assertions passed`,
    )
    if (failures.length > 0) {
      console.log(`FAILED: ${failures.map(([name]) => name).join(', ')}`)
      process.exitCode = 1
    }
  } finally {
    try { ws?.close() } catch {}
    try { chromeProcess.child.kill('SIGTERM') } catch {}
    try { vite.child.kill('SIGTERM') } catch {}
    await sleep(300)
    try { chromeProcess.child.kill('SIGKILL') } catch {}
    try { vite.child.kill('SIGKILL') } catch {}
    rmSync(profile, { recursive: true, force: true })
    if (chromeProcess.output().trim() && process.exitCode) {
      console.error('chrome output:', chromeProcess.output().slice(-1000))
    }
    if (vite.output().trim() && process.exitCode) {
      console.error('vite output:', vite.output().slice(-1000))
    }
  }
}

main().catch(error => {
  console.error('HARNESS ERROR:', error?.message ?? error)
  process.exit(1)
})
