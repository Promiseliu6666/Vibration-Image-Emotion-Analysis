import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, h, markRaw, nextTick, reactive } from 'vue'

const source = readFileSync(new URL('../src/components/MonitorControls.vue', import.meta.url), 'utf8')
const { descriptor } = parse(source)
const code = compileScript(descriptor, { id: 'monitor-controls', inlineTemplate: true }).content
  .replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
  .replace(/import \{ ElMessage \} from '[^']*'/, 'const ElMessage = { warning: text => globalThis.__monitorMessages.warning(text), success: text => globalThis.__monitorMessages.success(text) }')
  .replace(/import request from '[^']*'/, 'const request = options => globalThis.__monitorRequest(options)')
const { default: Controls } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))
const flush = async () => { await new Promise(resolve => setImmediate(resolve)); await nextTick() }

function mount(request, initialProps = {}) {
  const calls = [], events = [], messages = []
  globalThis.__monitorRequest = options => { calls.push(options); return request(options) }
  globalThis.__monitorMessages = { warning: text => messages.push(text), success: text => messages.push(text) }
  const node = (type, text = '') => markRaw({ type, text, props: {}, children: [], parent: null })
  const renderer = createRenderer({
    createElement: type => node(type), createText: text => node('text', text), createComment: text => node('comment', text),
    setText: (target, text) => { target.text = text },
    setElementText: (target, text) => { target.text = text; target.children = [] },
    patchProp: (target, key, old, value) => { target.props[key] = value },
    parentNode: target => target.parent, nextSibling: () => null,
    insert(target, parent) { parent.children.push(target); target.parent = parent },
    remove(target) { target.parent.children = target.parent.children.filter(child => child !== target) }
  })
  const props = reactive({ cameraId: 'local', canStart: true, ...initialProps })
  const app = renderer.createApp({ setup: () => () => h(Controls, { ...props, onStateChange: value => events.push(value) }) })
  app.component('el-button', { setup: (_, { attrs, slots }) => () => h('button', attrs, slots.default?.()) })
  const root = node('root')
  app.mount(root)
  const nodes = target => [target, ...target.children.flatMap(nodes)]
  const text = target => target.text + target.children.map(text).join('')
  return { app, props, calls, events, messages, text: () => text(root),
    button: label => nodes(root).find(target => target.type === 'button' && text(target) === label) }
}

test('temporary leave releases preview without stopping the background monitor', async () => {
  const view = mount(async options => ({ stopped: false }))
  try {
    await flush()
    assert.equal(view.calls[1].url, '/video/monitor/start')
    assert.deepEqual(view.calls[1].data, { camera_id: 'local', resume: false })
    const count = view.calls.length
    view.button('暂离预览').props.onClick()
    await nextTick()
    assert.equal(view.events.at(-1).previewPaused, true)
    assert.match(view.text(), /后台继续监测/)
    view.button('恢复预览').props.onClick()
    await nextTick()
    assert.equal(view.events.at(-1).previewPaused, false)
    assert.equal(view.calls.length, count)
  } finally { view.app.unmount() }
  assert.ok(!view.calls.some(call => call.url.endsWith('stop-all')), 'Leaving a page must not stop its background job')
})

test('close sends one global stop and camera changes do not silently restart it', async () => {
  let stopped = false
  const view = mount(async options => {
    if (options.url.endsWith('stop-all')) stopped = true
    if (options.data?.resume) stopped = false
    return { stopped }
  })
  try {
    await flush()
    await view.button('关闭全部').props.onClick()
    await flush()
    assert.equal(view.events.at(-1).stopped, true)
    const stop = view.calls.find(call => call.url.endsWith('stop-all'))
    assert.equal(stop.method, 'post')
    assert.equal(stop.data, undefined)
    const count = view.calls.length
    view.props.cameraId = 'xiaozhi:a'
    await flush()
    assert.equal(view.calls.length, count)
    await view.button('开始监测').props.onClick()
    await flush()
    assert.deepEqual(view.calls.at(-1).data, { camera_id: 'xiaozhi:a', resume: true })
    assert.equal(view.events.at(-1).stopped, false)
  } finally { view.app.unmount() }
})

test('a failed or partially confirmed shutdown remains visible and can be retried', async () => {
  let attempts = 0
  const view = mount(async options => {
    if (options.url.endsWith('stop-all')) {
      if (++attempts === 1) throw Error('timeout')
      return { stopped: true, warnings: ['小智服务未确认关闭'] }
    }
    return { stopped: false }
  })
  try {
    await flush()
    await view.button('关闭全部').props.onClick()
    await flush()
    assert.match(view.text(), /未确认全部关闭/)
    assert.ok(!view.messages.includes('全部摄像头已关闭'))
    await view.button('关闭全部').props.onClick()
    await flush()
    assert.match(view.text(), /小智服务未确认关闭/)
    assert.ok(view.button('重试关闭'))
  } finally { view.app.unmount() }
})

test('Xiaozhi uses its existing analyzer instead of starting a duplicate platform model', async () => {
  const view = mount(async options => ({ stopped: options.url.endsWith('status') }), { backgroundMonitor: false })
  try {
    await flush()
    assert.equal(view.calls.length, 1)
    await view.button('开始监测').props.onClick()
    await flush()
    assert.deepEqual(view.calls.at(-1).data, { camera_id: 'local', resume: true, background: false })
  } finally { view.app.unmount() }
})
