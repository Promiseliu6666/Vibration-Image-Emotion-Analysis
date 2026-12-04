import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import { computed, createRenderer, h, inject, markRaw, nextTick, provide, reactive } from 'vue'

globalThis.__configMessages = {}
globalThis.__configDetector = { props: { detectDevices: Boolean }, emits: ['detected', 'close'], setup(props, { emit }) {
  return () => h('div', { 'data-detection': props.detectDevices, onDetected: id => emit('detected', id), onClose: () => emit('close') })
} }
const source = readFileSync(new URL('../src/views/cameras/index.vue', import.meta.url), 'utf8')
const { descriptor } = parse(source)
const code = compileScript(descriptor, { id: 'camera-configuration-detection', inlineTemplate: true }).content
  .replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
  .replace(/import \{ useRouter \} from '[^']*'/, 'const useRouter = () => globalThis.__configRouter')
  .replace(/import \{ ElMessage \} from '[^']*'/, 'const ElMessage = globalThis.__configMessages')
  .replace(/import useCameraStore from '[^']*'/, 'const useCameraStore = () => globalThis.__configStore')
  .replace(/import XiaozhiWorkspace from '[^']*'/, 'const XiaozhiWorkspace = globalThis.__configDetector')
const { default: Configuration } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))
const camera = id => ({ camera_id: id, name: id, source: id.startsWith('xiaozhi:') ? 'xiaozhi' : id,
  online: true, analysis: { scene: '门岗', algorithm_ids: ['vibration'], show_overlay: false } })
const settle = async () => { await new Promise(resolve => setImmediate(resolve)); await nextTick() }

async function mountConfiguration(refresh = store => store.cameraCatalog.push(camera('xiaozhi:new-device'))) {
  const calls = { reads: 0, saves: [], selections: [], routes: [], warnings: [], successes: [] }
  const store = reactive({ cameraId: 'local', deviceError: '', cameraCatalog: [camera('local')],
    algorithms: [{ id: 'vibration', name: '振动分析', selectable: true, scenes: ['门岗'] }, { id: 'fatigue', name: '疲劳检测', selectable: true, scenes: ['值班室'] }],
    async loadXiaozhiDevices() { if (++calls.reads > 1) await refresh(store) },
    async loadAlgorithms() {},
    async configureCamera(...args) { calls.saves.push(args); return args[1] },
    selectCamera(id) { calls.selections.push(id); this.cameraId = id }
  })
  globalThis.__configStore = store
  globalThis.__configRouter = { push: path => calls.routes.push(path) }
  Object.assign(globalThis.__configMessages, { success: value => calls.successes.push(value), warning: value => calls.warnings.push(value), error: value => calls.warnings.push(value) })
  const node = (type, text = '') => markRaw({ type, text, props: {}, children: [], parent: null })
  const renderer = createRenderer({
    createElement: node, createText: text => node('text', text), createComment: text => node('comment', text),
    setText: (target, text) => { target.text = text },
    setElementText: (target, text) => { target.text = text; target.children = [] },
    patchProp: (target, key, old, value) => { target.props[key] = value },
    parentNode: target => target.parent,
    nextSibling: target => target.parent?.children[target.parent.children.indexOf(target) + 1] || null,
    insert(target, parent, anchor) {
      if (target.parent) target.parent.children = target.parent.children.filter(child => child !== target)
      const index = anchor ? parent.children.indexOf(anchor) : -1
      if (index < 0) parent.children.push(target)
      else parent.children.splice(index, 0, target)
      target.parent = parent
    },
    remove(target) { if (target.parent) target.parent.children = target.parent.children.filter(child => child !== target); target.parent = null }
  })
  const app = renderer.createApp(Configuration)
  for (const name of ['button', 'card', 'select', 'option', 'switch', 'tag', 'alert']) {
    app.component('el-' + name, { props: ['modelValue'], inheritAttrs: false, setup: (props, { attrs, slots }) => () =>
      h(name === 'button' ? 'button' : 'div', { ...attrs, modelValue: props.modelValue, 'data-control': name }, [attrs.title || '', slots.default?.()]) })
  }
  app.component('el-dialog', { props: ['modelValue'], setup: (props, { slots }) => () => props.modelValue ? h('dialog', slots.default?.()) : null })
  app.component('el-table', { props: ['data'], setup(props, { slots }) {
    provide('config-rows', computed(() => props.data))
    return () => h('table', slots.default?.())
  } })
  app.component('el-table-column', { props: ['label'], setup(props, { slots }) {
    const rows = inject('config-rows')
    return () => h('div', { 'data-column': props.label }, rows.value.map(row => h('div', { 'data-camera': row.camera_id }, slots.default?.({ row }))))
  } })
  app.component('router-link', { setup: (_, { slots }) => () => h('a', slots.default?.()) })
  app.directive('loading', {})
  const root = node('root')
  app.mount(root)
  await settle()
  const nodes = target => [target, ...target.children.flatMap(nodes)]
  const text = target => String(target.text || '') + target.children.map(text).join('')
  return { app, store, calls,
    detector: () => nodes(root).find(target => target.props['data-detection']),
    button: label => nodes(root).find(target => target.type === 'button' && text(target) === label),
    control(column, device, type = 'select') {
      const col = nodes(root).find(target => target.props['data-column'] === column)
      const row = nodes(col).find(target => target.props['data-camera'] === device)
      return nodes(row).find(target => target.props['data-control'] === type)
    } }
}

test('device configuration detects Xiaozhi without selecting monitoring or discarding existing drafts', async () => {
  const view = await mountConfiguration()
  try {
    view.control('应用场景', 'local').props['onUpdate:modelValue']('值班室草稿')
    view.control('分析算法（可多选）', 'local').props['onUpdate:modelValue'](['fatigue'])
    await nextTick()
    assert.equal(view.detector(), undefined)
    view.button('检测设备').props.onClick()
    await nextTick()
    assert.ok(view.detector())
    view.detector().props.onDetected('new-device')
    await settle()
    assert.equal(view.detector(), undefined)
    assert.equal(view.calls.reads, 2)
    assert.equal(view.control('应用场景', 'local').props.modelValue, '值班室草稿')
    assert.deepEqual(view.control('分析算法（可多选）', 'local').props.modelValue, ['fatigue'])
    assert.equal(view.control('应用场景', 'xiaozhi:new-device').props.modelValue, '门岗')
    assert.deepEqual(view.calls.saves, [])
    assert.deepEqual(view.calls.selections, [])
    assert.deepEqual(view.calls.routes, [])
    assert.equal(view.store.cameraId, 'local')
    assert.equal(view.calls.successes.length, 1)
  } finally { view.app.unmount() }
})

test('configuration retains detection and edits when refresh fails or omits the detected device', async () => {
  for (const refresh of [async () => { throw new Error('offline') }, async () => {}]) {
    const view = await mountConfiguration(refresh)
    try {
      view.control('应用场景', 'local').props['onUpdate:modelValue']('未保存场景')
      view.button('检测设备').props.onClick()
      await nextTick()
      view.detector().props.onDetected('new-device')
      await settle()
      assert.ok(view.detector())
      assert.equal(view.control('应用场景', 'local').props.modelValue, '未保存场景')
      assert.equal(view.calls.successes.length, 0)
      assert.equal(view.calls.warnings.length, 1)
      assert.deepEqual(view.calls.routes, [])
      view.detector().props.onClose()
      await nextTick()
      assert.equal(view.detector(), undefined)
    } finally { view.app.unmount() }
  }
})
