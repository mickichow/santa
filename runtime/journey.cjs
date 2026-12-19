#!/usr/bin/env node
// Compile a trusted local specification into Santa check and probe executables.
// No selectors, URLs, scripts, commands or Playwright options from the candidate.
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')

function validate(spec) {
  assert(/^[a-zA-Z0-9_-]+\.html$/.test(spec.file))
  assert(Array.isArray(spec.steps) && spec.steps.length > 0 && spec.steps.length <= 24)
  const criteria = new Set()
  let prefix = 0
  for (const step of spec.steps) {
    assert(Array.isArray(step) && step.length === 5)
    const [criterion, id, action, before, after] = step
    assert(/^[a-zA-Z][a-zA-Z0-9_-]{0,40}$/.test(id))
    assert(['outcome', 'preserve', 'proof'].includes(criterion))
    assert(['click', 'fill', 'text', 'visible', 'value', 'checked', 'valid', 'hash', 'enabled', 'focus'].includes(action))
    for (const v of [before, after]) assert(typeof v === 'string' && v.length <= 60)
    if (['click','fill'].includes(action)) {
      assert.equal(before, after)
      assert(action === 'fill' || before === '')
      prefix += id.length + action.length + before.length + 3
      continue
    }
    if (criterion === 'preserve') assert.equal(before, after)
    if (criterion === 'outcome') assert.notEqual(before, after)
    assert(prefix + id.length + action.length + before.length + after.length + 80 <= 240)
    criteria.add(criterion)
  }
  assert.equal(criteria.size, 3)
}

function compile(file, output, library) {
  const spec = JSON.parse(fs.readFileSync(file, 'utf8'))
  validate(spec)
  const modulePath = require.resolve(path.resolve(library))
  const executable = require(modulePath).chromium.executablePath()
  let dir = path.dirname(executable)
  while (dir !== path.dirname(dir) && !/^chromium-\d+$/.test(path.basename(dir))) dir = path.dirname(dir)
  assert(dir !== path.dirname(dir), 'Expected a Playwright Chromium installation')
  const cache = path.dirname(dir)
  assert(fs.existsSync(executable), 'Install the matching Chromium build first')
  assert(!/\s/.test(process.execPath))
  const source = fs.readFileSync(__filename, 'utf8').split('\n// Entry point')[0]
  fs.mkdirSync(output, {mode: 0o700})
  fs.writeFileSync(path.join(output, 'journey.json'), JSON.stringify(spec), {mode: 0o600, flag: 'wx'})
  for (const role of ['check','probe']) {
    const config = JSON.stringify({role, spec, modulePath, cache})
    const code = '#!' + process.execPath + '\n' + source.slice(source.indexOf('\n')) +
      '\nmain(' + config + ').catch(() => {process.exitCode = 1})\n'
    fs.writeFileSync(path.join(output, role), code, {mode: 0o700, flag: 'wx'})
  }
}

function markup(files, name) {
  assert.deepEqual(Object.keys(files), [name])
  const text = files[name]
  assert(typeof text === 'string' && text.length <= 65536)
  // Strict subset for offline, script-free local documents.
  const allowed = /^(html|head|body|title|main|nav|section|article|header|footer|aside|h[1-6]|p|strong|em|span|div|ul|ol|li|br|a|details|summary|form|label|input|button|select|option|textarea|fieldset|legend|output)$/i
  for (const part of text.replace(/^\s*<!doctype html>/i, '').split('<').slice(1)) {
    if (/^meta\s+charset=["']?utf-8["']?\s*\/?>/i.test(part)) continue
    const tag = part.match(/^\/?([a-zA-Z0-9]+)(?=[\s/>])/)
    assert(tag && allowed.test(tag[1]))
  }
  assert(!/\s(?:on\w+|style|src\w*|action|formaction|target|download|ping)\s*=/i.test(text))
  assert(!/\shref\s*=\s*(?!["']#[a-zA-Z0-9_-]+["'])/i.test(text))
  return text
}

async function observe(browser, html, steps) {
  const context = await browser.newContext({offline: true, javaScriptEnabled: false,
    serviceWorkers: 'block', acceptDownloads: false})
  try {
    await context.route('**/*', route => route.abort())
    const page = await context.newPage()
    page.setDefaultTimeout(1800)
    await page.setContent('<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; base-uri \'none\'; form-action \'none\'">' + html.replace(/^\s*<!doctype html>/i, ''))
    const values = []
    for (const [, id, op, arg] of steps) {
      const field = page.locator('#' + id)
      if (op === 'click') { await field.click(); continue }
      if (op === 'fill') { await field.fill(arg); continue }
      const read = {
        visible: () => field.isVisible(),
        text: async () => { assert(await field.isVisible()); return field.innerText() },
        value: () => field.inputValue(),
        enabled: () => field.isEnabled(),
        valid: () => field.evaluate(e => e.validity.valid),
        focus: () => field.evaluate(e => e === document.activeElement),
        checked: () => field.isChecked(),
        hash: () => new URL(page.url()).hash
      }
      assert.equal(await field.count(), 1)
      values.push(String(await read[op]()))
      assert.equal(context.pages().length, 1)
    }
    return values
  } finally { await context.close() }
}

async function main({role, spec, modulePath, cache}) {
  const data = JSON.parse(fs.readFileSync(0, 'utf8'))
  const actions = []
  let trace = ''
  for (const [, id, op, arg] of spec.steps) {
    if (op === 'click' || op === 'fill') trace += op + ' ' + id + (arg ? ' ' + arg : '') + ', '
    else actions.push(trace)
  }
  const tests = spec.steps.filter(s => !['click','fill'].includes(s[2]))
  const cases = tests.map(([criterion, id, action, before, after], i) => ({
    id: 'step' + i, criterion, required: true,
    description: id + ' ' + action + ', expect ' + before + ' -> ' + after
  }))
  const send = value => console.log(JSON.stringify(value))
  if (role === 'probe' && data.op === 'catalog') return send({cases})
  const before = markup(data.before, spec.file)
  const after = markup(data.after, spec.file)
  assert.notEqual(before, after)
  if (role === 'check') return send({effects: []})
  assert.equal(data.op, 'run')
  assert.deepEqual(data.ids, cases.map(row => row.id))
  process.env.PLAYWRIGHT_BROWSERS_PATH = cache
  const browser = await require(modulePath).chromium.launch({headless: true, chromiumSandbox: true})
  try {
    const a = await observe(browser, before, spec.steps)
    const b = await observe(browser, after, spec.steps)
    const observations = {}
    tests.forEach(([, id, op, old, target], i) => {
      assert.equal(a[i], old)
      observations[cases[i].id] = {
        status: b[i] === target ? 'verified' : 'failed',
        observation: ('Chromium ' + browser.version() + ' before and after: ' + actions[i] + id + ' ' + op +
                      ' expected ' + target + ', observed ' + a[i] + ' -> ' + b[i])
      }
    })
    send({candidate: data.candidate, run: data.run, observations})
  } finally { await browser.close() }
}

// Entry point
assert.equal(process.argv.length, 5, 'Usage: node runtime/journey.cjs SPEC.json NEW_DIRECTORY PLAYWRIGHT_DIRECTORY')
compile(...process.argv.slice(2))
