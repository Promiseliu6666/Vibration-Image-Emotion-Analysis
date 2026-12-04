import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { parse, compileScript } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick, reactive } from 'vue'

const componentUrl = new URL('../src/views/industrial/components/ProcessDocumentDialog.vue', import.meta.url)
const { descriptor, errors } = parse(readFileSync(componentUrl, 'utf8'))
assert.deepEqual(errors, [])
const code = compileScript(descriptor, { id: 'process-document-tests', inlineTemplate: true }).content
  .replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
  .replace(/import \{ ElMessage, ElMessageBox \} from '[^']*'/, 'const ElMessage = { success: (...args) => globalThis.__processDocMessages.success(...args) }; const ElMessageBox = { confirm: (...args) => globalThis.__processDocMessages.confirm(...args) }')
  .replace(/import useUserStore from '[^']*'/, 'const useUserStore = () => globalThis.__processDocUser')
  .replace(/import \* as api from '[^']*'/, 'const api = new Proxy({}, { get: (_, key) => globalThis.__processDocApi[key] })')
  .replace(/import \{ getKnowledgeCatalog \} from '[^']*'/, 'const getKnowledgeCatalog = () => globalThis.__processDocCatalog()')
  .replace("from '@/utils/knowledge'", `from '${new URL('../src/utils/knowledge.js', import.meta.url).href}'`)
const { default: Dialog } = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)

const process = { id: 7, code: 'PA-07', unit: '试点装置', name: '过滤工序', station: '巡检点', equipment: 'P-07', enabled: true }
const evidence = { chunk_id: 11, document_id: 2, title: '过滤操作要求', doc_key: 'SOURCE-01', revision: 'R2', scope: '试点装置', location: '第2节', text: '检查设备标识并记录情况。<script>原文只作为文本显示</script>' }
const job = (extra = {}) => ({ id: 3, process_id: 7, process_snapshot: process, scope: '试点装置', document_type: 'sop', title: '过滤工序操作规程草稿', status: 'outline_review', version: 1, outline: ['适用范围', '操作步骤'], sources: [evidence], content: '', error: '', mode: 'template', knowledge_document_id: null, created_at: '2026-12-03T00:00:00Z', updated_at: '2026-12-03T00:00:00Z', ...extra })
const clone = value => structuredClone(value)

async function mountDialog(options = {}) {
  const calls = [], confirmations = [], messages = []
  let closed = 0
  const state = { remote: clone(options.history?.[0] || job()), generateFailure: options.generateFailure, saveFailure: options.saveFailure, rejectDiscard: options.rejectDiscard }
  globalThis.__processDocUser = reactive({ permissions: options.permissions || ['*:*:*'] })
  globalThis.__processDocMessages = { success: text => messages.push(text), confirm: async (...args) => { confirmations.push(args); if (state.rejectDiscard) throw new Error('cancel') } }
  globalThis.__processDocCatalog = async () => { calls.push(['catalog']); return { data: { scopes: ['通用', '试点装置'] } } }
  globalThis.__processDocApi = {
    getConfig: async () => { calls.push(['config']); return { data: options.config || { mode: 'template', model_configured: false, configuration_error: '' } } },
    listJobs: async id => { calls.push(['list', id]); return { data: clone(options.history || []) } },
    getJob: async id => { calls.push(['get', id]); return { data: clone(state.remote) } },
    createJob: async data => { calls.push(['create', clone(data)]); state.remote = job({ ...data, sources: options.sources || [evidence] }); return { data: clone(state.remote) } },
    generateJob: async (id, data) => {
      calls.push(['generate', id, clone(data)])
      if (state.generateFailure) { state.remote = { ...state.remote, status: 'failed', version: state.remote.version + 2, error: state.generateFailure }; throw { response: { data: { detail: state.generateFailure } } } }
      state.remote = { ...state.remote, outline: data.outline, status: 'draft_ready', version: state.remote.version + 2, content: '# 操作规程草稿\n\n[待确认] 核对操作步骤。', error: '' }
      return { data: clone(state.remote) }
    },
    saveJob: async (id, data) => {
      calls.push(['save', id, clone(data)])
      if (state.saveFailure) throw { response: { data: { detail: state.saveFailure } } }
      state.remote = { ...state.remote, title: data.title, content: data.content, status: 'saved', version: state.remote.version + 1, knowledge_document_id: 15 }
      return { data: clone(state.remote) }
    }
  }
  const node = (type, text = '') => ({ type, text, props: {}, children: [], parent: null })
  const renderer = createRenderer({
    insertStaticContent(content, parent, anchor) {
      const target = node('static', content)
      target.parent = parent
      const index = anchor ? parent.children.indexOf(anchor) : -1
      parent.children.splice(index < 0 ? parent.children.length : index, 0, target)
      return [target, target]
    },
    createElement: node, createText: text => node('text', text), createComment: text => node('comment', text),
    setText: (target, text) => { target.text = text }, setElementText: (target, text) => { target.text = text; target.children = [] },
    patchProp: (target, key, old, value) => { target.props[key] = value },
    parentNode: target => target?.parent || null,
    nextSibling: target => target?.parent?.children[target.parent.children.indexOf(target) + 1] || null,
    insert(target, parent, anchor) {
      if (target.parent) target.parent.children = target.parent.children.filter(child => child !== target)
      target.parent = parent
      const index = anchor ? parent.children.indexOf(anchor) : -1
      parent.children.splice(index < 0 ? parent.children.length : index, 0, target)
    },
    remove(target) { if (target.parent) target.parent.children = target.parent.children.filter(child => child !== target) }
  })
  const app = renderer.createApp(options.component || Dialog, options.component ? {} : { process: options.process || process, onClose: () => { closed++ } })
  app.directive('loading', {})
  app.component('router-link', { setup(_, { attrs, slots }) { return () => h('a', attrs, slots.default?.()) } })
  for (const name of ['dialog', 'result', 'button', 'tag', 'alert', 'form', 'form-item', 'select', 'option', 'input', 'checkbox', 'collapse', 'collapse-item', 'empty']) {
    app.component('el-' + name, {
      props: ['modelValue', 'label', 'title', 'subTitle', 'description'], inheritAttrs: false,
      setup(props, { attrs, slots }) {
        return () => h(name === 'button' ? 'button' : 'div', {
          ...attrs, modelValue: props.modelValue, label: props.label, 'data-control': name
        }, [props.label || '', props.title || '', props.subTitle || '', props.description || '', slots.default?.(), slots.footer?.()])
      }
    })
  }
  const root = node('root')
  app.mount(root)
  const settle = async () => { for (let i = 0; i < 10; i++) { await Promise.resolve(); await nextTick() } }
  await settle()
  const collect = current => [current, ...current.children.flatMap(collect)]
  const controls = name => collect(root).filter(target => target.props['data-control'] === name)
  const text = current => current.text + current.children.map(text).join('')
  const button = label => controls('button').filter(target => text(target) === label).at(-1)
  const click = async label => { const target = button(label); assert.ok(target, label); await target.props.onClick(); await settle() }
  const field = label => {
    const item = controls('form-item').find(target => target.props.label === label)
    assert.ok(item, label)
    return collect(item).find(target => target.props['onUpdate:modelValue'] || target.props.onChange)
  }
  const fill = async (label, value) => { field(label).props['onUpdate:modelValue'](value); await settle() }
  const chooseHistory = async id => { await field('历史任务').props.onChange(id); await settle() }
  const review = async () => { controls('checkbox')[0].props['onUpdate:modelValue'](true); await settle() }
  return { app, state, calls, confirmations, messages, closed: () => closed, settle, controls, button, click, field, fill, chooseHistory, review, nodes: () => collect(root), text: () => text(root) }
}

test('unauthorized document users make no requests', async () => {
  for (const permissions of [[], ['knowledge:manage'], ['industrial:process:list']]) {
    const page = await mountDialog({ permissions })
    try {
      assert.match(page.text(), /暂无工艺文档访问权限/)
      assert.equal(page.calls.length, 0)
    } finally { page.app.unmount() }
  }
})

test('outline approval, editable text and explicit knowledge draft save', async () => {
  const page = await mountDialog()
  try {
    await page.fill('文档类型', 'inspection')
    await page.click('新建文档大纲')
    assert.deepEqual(page.calls.find(call => call[0] === 'create')[1], { process_id: 7, scope: '试点装置', document_type: 'inspection' })
    assert.match(page.text(), /SOURCE-01.*R2.*第2节/)
    assert.match(page.text(), /<script>原文只作为文本显示/)
    assert.equal(page.nodes().some(item => item.type === 'script' || item.props.innerHTML), false)
    await page.fill('章节大纲（每行一章）', '准备核对\n巡检记录')
    await page.click('确认大纲并生成正文')
    assert.deepEqual(page.calls.find(call => call[0] === 'generate'), ['generate', 3, { version: 1, outline: ['准备核对', '巡检记录'] }])
    await page.fill('文档正文', '人工核对正文')
    assert.equal(page.button('保存为知识库草稿').props.disabled, true)
    await page.review()
    await page.click('保存为知识库草稿')
    assert.equal(page.calls.find(call => call[0] === 'save')[2].content, '人工核对正文')
    assert.match(page.text(), /已保存为知识库草稿 #15/)
  } finally { page.app.unmount() }
})

test('read-only users can restore content but cannot mutate documents', async () => {
  const page = await mountDialog({ permissions: ['industrial:process:list', 'knowledge:manage'], history: [job({ status: 'draft_ready', version: 3, content: '历史正文' })] })
  try {
    await page.chooseHistory(3)
    assert.equal(page.field('文档正文').props.modelValue, '历史正文')
    assert.equal(page.field('文档正文').props.readonly, true)
    assert.equal(page.button('保存为知识库草稿'), undefined)
    assert.equal(page.button('新建文档大纲'), undefined)
  } finally { page.app.unmount() }
})

test('remote saved conflict preserves local unsaved text and close protection', async () => {
  const previous = job({ status: 'draft_ready', version: 3, content: '旧正文' })
  const page = await mountDialog({ history: [previous], saveFailure: '任务已更新', rejectDiscard: true })
  try {
    await page.chooseHistory(3)
    await page.fill('文档正文', 'B本地未保存正文')
    await page.review()
    page.state.remote = { ...previous, status: 'saved', version: 4, content: 'A已保存正文', knowledge_document_id: 18 }
    await page.click('保存为知识库草稿')
    assert.equal(page.field('文档正文').props.modelValue, 'B本地未保存正文')
    assert.match(page.text(), /本地未保存草稿/)
    assert.equal(page.text().includes('已保存正文'), false)
    assert.equal(page.button('保存为知识库草稿').props.disabled, true)
    await page.click('关闭')
    assert.equal(page.closed(), 0)
    assert.equal(page.confirmations.length, 1)
    await page.click('刷新当前任务')
    assert.equal(page.field('文档正文').props.modelValue, 'B本地未保存正文')
    page.state.rejectDiscard = false
    await page.click('刷新当前任务')
    assert.equal(page.field('文档正文').props.modelValue, 'A已保存正文')
    assert.match(page.text(), /已保存为知识库草稿 #18/)
  } finally { page.app.unmount() }
})

test('failed generation keeps edited headings and retries with refreshed version', async () => {
  const page = await mountDialog({ generateFailure: '生成服务暂不可用' })
  try {
    await page.click('新建文档大纲')
    await page.fill('章节大纲（每行一章）', '人工编辑章节')
    await page.click('确认大纲并生成正文')
    assert.match(page.text(), /生成服务暂不可用/)
    assert.equal(page.field('章节大纲（每行一章）').props.modelValue, '人工编辑章节')
    page.state.generateFailure = ''
    await page.click('确认大纲并重试生成')
    assert.equal(page.calls.filter(call => call[0] === 'generate')[1][2].version, 3)
  } finally { page.app.unmount() }
})

test('no evidence and invalid headings are explicit', async () => {
  const page = await mountDialog({ sources: [] })
  try {
    await page.click('新建文档大纲')
    assert.match(page.text(), /未检索到适用的已发布资料/)
    await page.fill('章节大纲（每行一章）', ' ')
    await page.click('确认大纲并生成正文')
    assert.equal(page.calls.some(call => call[0] === 'generate'), false)
  } finally { page.app.unmount() }
})

test('running jobs only allow retry after the server lease expires', async () => {
  for (const canRetry of [false, true]) {
    const page = await mountDialog({ history: [job({ status: 'generating', can_retry: canRetry })] })
    try {
      await page.chooseHistory(3)
      assert.equal(Boolean(page.button('确认大纲并重试生成')), canRetry)
    } finally { page.app.unmount() }
  }
})

test('save failures retain edits and oversized bodies are rejected locally', async () => {
  const page = await mountDialog({ history: [job({ status: 'draft_ready', version: 3, content: '历史正文' })], saveFailure: '修订号重复' })
  try {
    await page.chooseHistory(3)
    await page.fill('文档正文', '人工编辑后保留的正文')
    await page.review()
    await page.click('保存为知识库草稿')
    assert.match(page.text(), /修订号重复/)
    assert.equal(page.field('文档正文').props.modelValue, '人工编辑后保留的正文')
    const requests = page.calls.filter(call => call[0] === 'save').length
    await page.fill('文档正文', '字'.repeat(100001))
    await page.review()
    await page.click('保存为知识库草稿')
    assert.match(page.text(), /不能超过10万字/)
    assert.equal(page.calls.filter(call => call[0] === 'save').length, requests)
  } finally { page.app.unmount() }
})
