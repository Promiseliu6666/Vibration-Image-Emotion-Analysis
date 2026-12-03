import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { parse, compileScript } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick, reactive } from 'vue'
import { eventActions, formatIndustrialTime } from '../src/utils/industrial.js'

test('workflow actions honor permissions, ownership and independent review', () => {
  const permissions = ['industrial:process:list', 'industrial:event:handle']
  assert.deepEqual(eventActions({ status: 'pending' }, 1, []), [])
  assert.deepEqual(eventActions({ status: 'pending' }, 1, permissions), ['claim'])
  assert.deepEqual(eventActions({ status: 'processing', assignee_id: 2 }, 1, permissions), [])
  assert.deepEqual(eventActions({ status: 'processing', assignee_id: 1 }, '1', permissions), ['resolve'])
  assert.deepEqual(eventActions({ status: 'review', assignee_id: 1 }, 1, ['*:*:*']), [])
  assert.deepEqual(eventActions({ status: 'review', assignee_id: 1 }, 2, ['*:*:*']), ['close', 'return'])
  assert.deepEqual(eventActions({ status: 'closed', assignee_id: 1 }, 2, ['*:*:*']), [])
})

test('timestamps use the plant timezone and handle missing or invalid values', () => {
  assert.equal(formatIndustrialTime(null), '—')
  assert.equal(formatIndustrialTime('invalid'), '时间无效')
  assert.match(formatIndustrialTime('2026-12-02T00:00:00Z'), /2026\/12\/02 08:00:00/)
})

const source = readFileSync(new URL('../src/views/industrial/index.vue', import.meta.url), 'utf8')
const { descriptor, errors } = parse(source)
assert.deepEqual(errors, [])
const code = compileScript(descriptor, { id: 'industrial-page-tests', inlineTemplate: true }).content
  .replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
  .replace(/import \{ ElMessage, ElMessageBox \} from '[^']*'/, 'const ElMessage = { success: (...args) => globalThis.__industrialMessages.ElMessage.success(...args) }; const ElMessageBox = { confirm: (...args) => globalThis.__industrialMessages.ElMessageBox.confirm(...args) }')
  .replace(/import useUserStore from '[^']*'/, 'const useUserStore = () => globalThis.__industrialUser')
  .replace(/import \* as api from '[^']*'/, 'const api = new Proxy({}, { get: (_, key) => globalThis.__industrialApi[key] })')
  .replace("from '@/utils/industrial'", `from '${new URL('../src/utils/industrial.js', import.meta.url).href}'`)
const { default: Page } = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)

async function mountPage({ permissions = ['*:*:*'], failSave = false, initialProcesses = [] } = {}) {
  const calls = []
  globalThis.__industrialUser = reactive({ id: 10, permissions })
  globalThis.__industrialMessages = { ElMessage: { success() {} }, ElMessageBox: { confirm: async () => {} } }
  globalThis.__industrialApi = {
    listProcesses: async () => { calls.push(['list']); return { data: initialProcesses } },
    listBindings: async () => ({ data: [] }),
    listEvents: async () => ({ data: { rows: [], total: 0, counts: {} } }),
    saveProcess: async (id, data) => { calls.push(['save', id, data]); if (failSave) throw { response: { data: { detail: '工序编码重复' } } }; return { data: { id: 1 } } },
    listIndustrialCameras: async () => ({ data: { cameras: [{ camera_id:'local',name:'本机' }], notice: '' } }),
    bindCamera: async (...args) => { calls.push(['bind', ...args]); return { data: null } },
    createEvent: async data => { calls.push(['event', data]); return { data: { id: 5 } } },
    importAlarm: async data => { calls.push(['import', data]); return { data: { id: 5 } } },
    getEvent: async id => ({ data: { id, title:'现场异常', description:'记录', status:'pending', version:1, process_snapshot:{}, source_snapshot:{}, history:[] } }),
    actOnEvent: async (id, data) => { calls.push(['action', id, data]); return { data: { id, status:'processing', process_snapshot:{}, history:[] } } }
  }
  const node = (type, text = '') => ({ type, text, props:{}, children:[], parent:null })
  const renderer = createRenderer({
    createElement: node, createText: text => node('text', text), createComment: text => node('comment', text),
    setText: (target, text) => { target.text = text }, setElementText: (target, text) => { target.text = text; target.children = [] },
    patchProp: (target, key, old, value) => { target.props[key] = value },
    parentNode: target => target.parent, nextSibling: () => null,
    insert(target, parent) { target.parent = parent; const index = parent.children.indexOf(target); if (index >= 0) parent.children.splice(index,1); parent.children.push(target) },
    remove(target) { if (target.parent) target.parent.children = target.parent.children.filter(child => child !== target) }
  })
  const app = renderer.createApp(Page)
  app.directive('loading', {})
  for (const name of ['result','button','alert','tabs','tab-pane','input','select','option','table','table-column','tag','pagination','dialog','form','form-item','switch','input-number','drawer','descriptions','descriptions-item','collapse','collapse-item','timeline','timeline-item']) {
    app.component('el-'+name, { props:['modelValue','label','title','subTitle'], inheritAttrs:false, setup(props,{ attrs, slots, expose }) {
      if (name === 'form') expose({ validate: async () => true, clearValidate() {} })
      return () => {
        if (['dialog','drawer'].includes(name) && !props.modelValue) return null
        if (name === 'table-column') return null
        return h(name === 'button' ? 'button' : 'div', { ...attrs, modelValue:props.modelValue, label:props.label, 'data-control':name }, [props.label || '', props.title || '', props.subTitle || '', slots.default?.(), slots.footer?.()])
      }
    } })
  }
  const root = node('root'); app.mount(root)
  const settle = async () => { for (let i=0;i<6;i++) { await Promise.resolve(); await nextTick() } }
  await settle()
  const collect = current => [current, ...current.children.flatMap(collect)]
  const controls = name => collect(root).filter(target => target.props['data-control'] === name)
  const text = current => current.text + current.children.map(text).join('')
  const click = async label => {
    const target = controls('button').filter(n => text(n) === label).at(-1)
    assert.ok(target, `button ${label} exists`)
    await target.props.onClick(); await settle()
  }
  const fillField = async (label, value) => {
    const field = controls('form-item').find(n => n.props.label === label)
    assert.ok(field, `field ${label} exists`)
    const control = collect(field).find(n => n.props['onUpdate:modelValue'])
    assert.ok(control, `field ${label} is editable`)
    control.props['onUpdate:modelValue'](value); await settle()
  }
  return { app, calls, controls, click, fillField, text: () => text(root) }
}

test('unauthorized page shows permission guidance and never requests data', async () => {
  const page = await mountPage({ permissions:[] })
  try { assert.match(page.text(), /暂无工业工序查看权限/); assert.equal(page.calls.length,0) }
  finally { page.app.unmount() }
})

test('new process saves the user-entered registry without generated production data', async () => {
  const page = await mountPage()
  try {
    assert.match(page.text(), /工业工序/)
    await page.click('新增工序')
    for (const [label,value] of [['工序编码','PA-01'],['工序名称','过滤'],['所属装置','试点装置'],['工位 / 巡检点','巡检一'],['责任人 / 责任岗位','当班班长']]) await page.fillField(label,value)
    await page.click('保存工序')
    const saved = page.calls.find(c => c[0] === 'save')
    assert.equal(saved[1],null)
    assert.equal(saved[2].code,'PA-01'); assert.equal(saved[2].unit,'试点装置')
    assert.equal(saved[2].route,'undetermined')
    assert.equal(page.controls('dialog').length,0)
  } finally { page.app.unmount() }
})

test('save failures retain the draft and show the actual conflict message', async () => {
  const page = await mountPage({ failSave:true })
  try {
    await page.click('新增工序'); await page.fillField('工序编码','PA-01'); await page.click('保存工序')
    assert.match(page.text(), /工序编码重复/)
    assert.equal(page.controls('dialog').length,1)
    assert.ok(page.controls('input').some(n => n.props.modelValue === 'PA-01'))
  } finally { page.app.unmount() }
})

test('camera binding submits canonical identity and selected process', async () => {
  const page = await mountPage({ initialProcesses:[{ id:1, enabled:true, unit:'装置', name:'工序', station:'工位', code:'P1', owner:'班长' }] })
  try {
    await page.click('绑定摄像头'); await page.fillField('已登记摄像头','local'); await page.click('保存绑定')
    assert.deepEqual(page.calls.find(c => c[0] === 'bind'), ['bind',1,'local'])
  } finally { page.app.unmount() }
})

test('event form requires a description and sends manual evidence separately from imports', async () => {
  const page = await mountPage({ initialProcesses:[{ id:1, enabled:true, unit:'装置', name:'工序', station:'工位', code:'P1', owner:'班长' }] })
  try {
    await page.click('登记事件'); await page.click('登记事件')
    assert.equal(page.calls.filter(c => c[0] === 'event').length,0)
    assert.match(page.text(), /请选择工序并填写完整事件信息/)
    await page.fillField('事件标题','现场异常'); await page.fillField('现场情况','巡检发现，等待复核')
    // The dialog's submit button is the final occurrence of this label.
    await page.click('登记事件')
    assert.equal(page.calls.find(c => c[0] === 'event')[1].description,'巡检发现，等待复核')
    await page.click('确认并认领')
    assert.equal(page.calls.filter(c => c[0] === 'action').length,0)
    assert.match(page.text(), /请填写处理说明/)
    const note = page.controls('input').find(n => n.props.placeholder === '填写确认、处置或复核说明（必填）')
    note.props['onUpdate:modelValue']('确认并到现场核实')
    await page.click('确认并认领')
    assert.deepEqual(page.calls.find(c => c[0] === 'action'), ['action',5,{ action:'claim', version:1, note:'确认并到现场核实' }])
  } finally { page.app.unmount() }
})
