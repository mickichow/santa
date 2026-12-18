#!/usr/bin/env node
// Synthetic fixture only. Accept two literal link variants. Never load arbitrary markup.
const fs = require('node:fs')
const data = JSON.parse(fs.readFileSync(0, 'utf8'))
const tests = [
  ['label', 'outcome', 'Read visible link text'],
  ['link', 'preserve', 'Compare destination to baseline'],
  ['click', 'proof', 'Click the link and read the resulting fragment'],
  ['target', 'preserve', 'Check that the navigation target exists']
]

async function run() {
  if (data.op === 'catalog') {
    return {cases: tests.map(([id, criterion, description]) =>
      ({id, criterion, description, required: id !== 'target'}))}
  }
  const base = '<a href="#help">Hlep</a><section id="help">Guide</section>\n'
  const fixed = base.replace('Hlep', 'Help')
  const after = data.after['index.html']
  if (data.op !== 'run' || data.before['index.html'] !== base ||
      ![fixed, fixed.replace('#help', '#home')].includes(after)) throw Error('Unsupported fixture')

  const browser = await require('playwright').chromium.launch({headless: true})
  try {
    async function read(html) {
      const page = await browser.newPage({offline: true, javaScriptEnabled: false})
      await page.setContent(html)
      const link = page.getByRole('link')
      const label = await link.innerText()
      const href = await link.getAttribute('href')
      await link.click()
      const hash = new URL(page.url()).hash
      const target = hash && await page.locator(hash).count() === 1
      return {label, href, hash, target}
    }
    const a = await read(base)
    const b = await read(after)
    if (a.hash !== '#help' || !a.target) throw Error('Invalid baseline')
    const values = {
      label: [b.label === 'Help', 'Visible text ' + a.label + ' -> ' + b.label],
      link: [b.href === a.href, 'Destination ' + a.href + ' -> ' + b.href],
      click: [b.hash === '#help', 'Chromium ' + browser.version() + ' link click, baseline -> candidate: ' + a.hash + ' -> ' + b.hash],
      target: [b.target, 'Target exists ' + String(b.target)]
    }
    const observations = {}
    for (const id of data.ids) {
      const [ok, observation] = values[id]
      observations[id] = {status: ok ? 'verified' : 'failed', observation}
    }
    return {candidate: data.candidate, run: data.run, observations}
  } finally {
    await browser.close()
  }
}

run().then(result => console.log(JSON.stringify(result))).catch(() => { process.exitCode = 1 })
