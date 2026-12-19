// Run from a temporary npm project as documented in docs/research/mcp-apps.md.
import { AppBridge } from '@modelcontextprotocol/ext-apps/app-bridge'
import { JSDOM } from 'jsdom'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { setTimeout as pause } from 'node:timers/promises'

const read = (path) => readFileSync(path, 'utf8')
const html = read(process.argv[2])
const fixture = (key) => JSON.parse(read(key + '.json'))
for (const variant of ['mc-read', 'ef', 'mc', 'fp']) {
  const key = variant.split('-')[0]
  const [args, data] = fixture(key)
  const bridge = new AppBridge(
    null,
    { name: 'Test', version: '1' },
    variant === 'mc-read' ? {} : { serverTools: {} },
  )
  let win, called
  const transport = {
    async start() {},
    async close() {},
    async send(message) {
      win.dispatchEvent(new win.MessageEvent('message', { data: message, source: win.parent }))
    },
  }
  await bridge.connect(transport)
  bridge.oncalltool = async (params) => {
    called = params
    return { content: [], structuredContent: fixture(key + '2')[1] }
  }
  bridge.oninitialized = async () => {
    await bridge.sendToolInput({ arguments: args })
    await bridge.sendToolResult({ content: [], structuredContent: data })
  }
  const dom = new JSDOM(html, {
    runScripts: 'dangerously',
    beforeParse(w) {
      win = w
      w.postMessage = (message) => queueMicrotask(() => transport.onmessage(message))
    },
  })
  const doc = win.document
  await pause(100)
  assert.ok(doc.querySelector('svg path'), doc.body.innerText)
  if (variant === 'mc-read') {
    assert.equal(doc.querySelector('button'), null)
  } else if (key === 'ef') {
    for (const i of [1, 2]) {
      doc.querySelectorAll('svg circle')[i].dispatchEvent(new win.MouseEvent('click'))
      const row = data.ef_points.data[i]
      for (const col of ['Risk', 'Mean return', ...data.symbols]) {
        assert.equal(
          Number(doc.querySelector('td[data-name="' + col + '"]').dataset.value),
          row[data.ef_points.columns.indexOf(col)],
        )
      }
    }
  } else {
    const [next, result] = fixture(key + '2')
    const field = doc.querySelector(key === 'mc' ? '#capital' : '#years0')
    assert.equal(
      doc.querySelector('path[fill="var(--blue)"]')?.getAttribute('opacity'),
      key === 'mc' ? '0.07' : '0.12',
    )
    const median = (d) => String(d.wealth_paths.percentiles['50'].values.at(-1))
    assert.equal(doc.querySelector('#terminal').dataset.value, median(data))
    field.value = '-1'
    doc.querySelector('form').requestSubmit()
    assert.ok(!called)
    field.value = key === 'mc' ? '2000' : '2'
    if (key === 'fp') {
      assert.equal(doc.querySelectorAll('line[data-stage]').length, 1)
      const date = doc.querySelector('#start0')
      date.value = '2021-12'
      doc.querySelector('form').requestSubmit()
      assert.ok(!called && doc.querySelector('[role=alert]').textContent)
      date.value = args.plan.stages[0].portfolio.first_date
    }
    doc.querySelector('form').requestSubmit()
    await pause(100)
    assert.equal(called.name, key === 'mc' ? 'monte_carlo_forecast' : 'finplan_forecast')
    assert.deepEqual(JSON.parse(JSON.stringify(called.arguments)), next)
    assert.equal(doc.querySelector('#terminal').dataset.value, median(result))
    if (key === 'fp')
      assert.deepEqual(
        [...doc.querySelectorAll('td')].map((cell) => cell.dataset.value),
        result.stage_boundaries.data.flat().map(String),
      )
  }
  const exact = doc.querySelector('#values')
  exact.open = true
  await pause(20)
  const expected =
    key === 'ef'
      ? data.ef_points.data[0][0]
      : variant === 'mc-read'
        ? data.wealth_paths.percentiles[50].values[0]
        : fixture(key + '2')[1].wealth_paths.percentiles[50].values[0]
  assert.ok(exact.textContent.includes(String(expected)))
  await bridge.close()
  dom.window.close()
  console.log(variant, 'PASS')
}
