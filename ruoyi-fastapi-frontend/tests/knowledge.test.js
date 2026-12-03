import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { parse, compileScript } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick, reactive, provide, inject, toRef } from 'vue'
import { KNOWLEDGE_MAX_UPLOAD_BYTES, validateKnowledgeFile, validateKnowledgeMetadata, knowledgeError } from '../src/utils/knowledge.js'

test('knowledge files reject unsupported, empty and oversized uploads', () => {
  assert.match(validateKnowledgeFile(null), /选择/)
  assert.match(validateKnowledgeFile({ name:'document.exe', size:10 }), /TXT/)
  assert.match(validateKnowledgeFile({ name:'manual.pdf', size:0 }), /为空/)
  assert.match(validateKnowledgeFile({ name:'manual.pdf', size:KNOWLEDGE_MAX_UPLOAD_BYTES + 1 }), /10 MiB/)
  assert.equal(validateKnowledgeFile({ name:'手册.DOCX', size:KNOWLEDGE_MAX_UPLOAD_BYTES }), '')
  assert.equal(validateKnowledgeFile({ name:'规程.md', size:123 }), '')
})

test('document metadata requires explicit title, identity, revision and scope', () => {
  const metadata = { title:'巡检规程', doc_key:'SOP-01', revision:'V1', scope:'通用' }
  assert.equal(validateKnowledgeMetadata(metadata), '')
  for (const key of Object.keys(metadata)) assert.notEqual(validateKnowledgeMetadata({ ...metadata, [key]:'  ' }), '')
  assert.match(validateKnowledgeMetadata({ ...metadata, revision:'v'.repeat(41) }), /版本号/)
  assert.equal(knowledgeError({ response:{ data:{ detail:'资料已更新，请刷新' } } }), '资料已更新，请刷新')
})

const source = readFileSync(new URL('../src/views/knowledge/index.vue', import.meta.url), 'utf8')
const { descriptor, errors } = parse(source)
assert.deepEqual(errors, [])
const code = compileScript(descriptor, { id:'knowledge-page-tests', inlineTemplate:true }).content
  .replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
  .replace(/import \{ ElMessage, ElMessageBox \} from '[^']*'/, 'const ElMessage = { success: (...args) => globalThis.__knowledgeMessages.success(...args) }; const ElMessageBox = { confirm: (...args) => globalThis.__knowledgeMessages.confirm(...args) }')
  .replace(/import useUserStore from '[^']*'/, 'const useUserStore = () => globalThis.__knowledgeUser')
  .replace(/import \* as api from '[^']*'/, 'const api = new Proxy({}, { get: (_,key) => globalThis.__knowledgeApi[key] })')
  .replace("from '@/utils/knowledge'", `from '${new URL('../src/utils/knowledge.js', import.meta.url).href}'`)
const { default: Page } = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)

const draft = { id:3, title:'测试规程', doc_key:'TEST-01', revision:'V1', scope:'通用', filename:'test.txt', state:'draft', version:1, chunk_count:1, created_at:'2026-12-02T00:00:00Z' }
const chunks = [{ chunk_id:8, location:'第 1 段', text:'供测试的提取文本。<script>原文按文本显示</script>' }]

async function mountPage({ permissions=['*:*:*'], askResult, askFailure, publishFailure, documents=[] } = {}) {
  const calls = [], confirmations = []
  globalThis.__knowledgeUser = reactive({ permissions })
  globalThis.__knowledgeMessages = { success() {}, confirm:async (...args) => { confirmations.push(args) } }
  globalThis.__knowledgeApi = {
    getKnowledgeCatalog:async () => { calls.push(['catalog']); return { data:{ scopes:['通用','测试装置'],model_enabled:false,model_configured:false,formats:['.txt','.md','.pdf','.docx'],max_upload_bytes:KNOWLEDGE_MAX_UPLOAD_BYTES } } },
    listKnowledgeDocuments:async () => { calls.push(['documents']); return { data:documents } },
    askKnowledge:async data => { calls.push(['ask',data]); if (askFailure) throw { response:{ data:{ detail:askFailure } } }; return { data:askResult || { answer:'找到测试资料。',mode:'extractive',sources:[{ chunk_id:8,document_id:3,title:'测试规程',doc_key:'TEST-01',revision:'V1',scope:'通用',location:'第 1 段',text:chunks[0].text }] } } },
    uploadKnowledgeDocument:async data => { calls.push(['upload',data]); return { data:draft } },
    getKnowledgeDocument:async id => { calls.push(['preview',id]); return { data:{ ...draft, chunks } } },
    actOnKnowledgeDocument:async (id,data) => { calls.push(['action',id,data]); if (publishFailure) throw { response:{ data:{ detail:publishFailure } } }; return { data:{ ...draft,state:data.action === 'publish' ? 'published':'retired',version:2 } } }
  }
  const node = (type,text='') => ({ type,text,props:{},children:[],parent:null })
  const renderer = createRenderer({
    insertStaticContent(content,parent) { const target=node('static',content);target.parent=parent;parent.children.push(target);return [target,target] },
    createElement:node, createText:text => node('text',text), createComment:text => node('comment',text),
    setText:(target,text) => { target.text=text }, setElementText:(target,text) => { target.text=text;target.children=[] },
    patchProp:(target,key,old,value) => { target.props[key]=value },
    parentNode:target => target.parent, nextSibling:() => null,
    insert(target,parent) { target.parent=parent; const i=parent.children.indexOf(target);if(i>=0)parent.children.splice(i,1);parent.children.push(target) },
    remove(target) { if(target.parent)target.parent.children=target.parent.children.filter(child=>child!==target) }
  })
  const app=renderer.createApp(Page)
  app.directive('loading',{})
  for (const name of ['result','button','alert','tabs','tab-pane','tag','form','form-item','select','option','input','empty','table','table-column','dialog','drawer','descriptions','descriptions-item','checkbox']) {
    app.component('el-'+name,{ props:['modelValue','label','title','subTitle','description','data'],inheritAttrs:false,setup(props,{attrs,slots}) {
      if(name==='table')provide('knowledge-test-table',toRef(props,'data'))
      const rows=name==='table-column'?inject('knowledge-test-table',null):null
      return ()=>{
        if(['dialog','drawer'].includes(name)&&!props.modelValue)return null
        if(name==='table-column')return h('div',{},rows?.value?.map(row=>slots.default?.({row})))
        return h(name==='button'?'button':'div',{...attrs,modelValue:props.modelValue,label:props.label,'data-control':name},[props.label||'',props.title||'',props.subTitle||'',props.description||'',slots.default?.(),slots.footer?.()])
      }
    }})
  }
  const root=node('root');app.mount(root)
  const settle=async()=>{for(let i=0;i<8;i++){await Promise.resolve();await nextTick()}}
  await settle()
  const collect=current=>[current,...current.children.flatMap(collect)]
  const controls=name=>collect(root).filter(n=>n.props['data-control']===name)
  const text=current=>current.text+current.children.map(text).join('')
  const click=async label=>{
    const target=controls('button').filter(n=>text(n)===label).at(-1)
    assert.ok(target,`button ${label} exists`)
    await target.props.onClick();await settle()
  }
  const fill=async(label,value)=>{
    const field=controls('form-item').find(n=>n.props.label===label)
    assert.ok(field,`field ${label} exists`)
    const control=collect(field).find(n=>n.props['onUpdate:modelValue'])
    assert.ok(control,`field ${label} is editable`)
    control.props['onUpdate:modelValue'](value);await settle()
  }
  const chooseFile=async file=>{
    const input=collect(root).find(n=>n.type==='input'&&n.props.type==='file')
    assert.ok(input,'file chooser exists')
    await input.props.onChange({target:{files:[file],value:file.name}});await settle()
  }
  return {app,calls,confirmations,controls,click,fill,chooseFile,settle,text:()=>text(root),nodes:()=>collect(root)}
}

test('unauthorized users see access guidance without making knowledge requests',async()=>{
  const page=await mountPage({permissions:[]})
  try{assert.match(page.text(),/暂无知识库访问权限/);assert.equal(page.calls.length,0)}finally{page.app.unmount()}
})

test('device retrieval validation uses chosen scope and displays real citations as plain text',async()=>{
  const page=await mountPage({permissions:['knowledge:ask']})
  try{
    assert.equal(page.calls.filter(c=>c[0]==='documents').length,0)
    await page.fill('你的问题','  测试设备如何检查？  ');await page.fill('适用范围','测试装置');await page.click('验证检索')
    assert.deepEqual(page.calls.find(c=>c[0]==='ask'),['ask',{question:'测试设备如何检查？',scope:'测试装置'}])
    assert.match(page.text(),/找到测试资料/);assert.match(page.text(),/TEST-01 · V1 · 通用 · 第 1 段/)
    assert.match(page.text(),/<script>原文按文本显示<\/script>/)
    assert.equal(page.nodes().filter(n=>n.type==='script').length,0)
  }finally{page.app.unmount()}
})

test('empty questions do not query and insufficient evidence is explicitly shown',async()=>{
  const page=await mountPage({permissions:['knowledge:ask'],askResult:{answer:'未找到适用资料。',mode:'insufficient',sources:[]}})
  try{
    await page.click('验证检索');assert.equal(page.calls.filter(c=>c[0]==='ask').length,0);assert.match(page.text(),/请先输入工程问题/)
    await page.fill('你的问题','没有记录的设备问题');await page.click('验证检索')
    assert.match(page.text(),/尚未找到足够依据/);assert.match(page.text(),/未找到适用资料/)
    assert.equal(page.nodes().filter(n=>n.props.class==='source-card').length,0)
  }finally{page.app.unmount()}
})

test('failed questions retain the question and display the service error',async()=>{
  const page=await mountPage({permissions:['knowledge:ask'],askFailure:'知识服务暂不可用'})
  try{
    await page.fill('你的问题','过滤设备的检查规程');await page.click('验证检索')
    assert.match(page.text(),/知识服务暂不可用/)
    assert.ok(page.controls('input').some(n=>n.props.modelValue==='过滤设备的检查规程'))
  }finally{page.app.unmount()}
})

async function uploadDraft(page){
  await page.click('上传资料')
  await page.chooseFile(new File(['供测试的文档'],'test.txt',{type:'text/plain'}))
  await page.fill('文档标题',' 测试规程 ');await page.fill('文档编码',' TEST-01 ');await page.fill('版本号',' V1 ')
  await page.click('保存为草稿')
}

test('manager can upload a draft and must acknowledge the actual preview before publishing',async()=>{
  const page=await mountPage({permissions:['knowledge:manage']})
  try{
    assert.equal(page.controls('form-item').some(n=>n.props.label==='你的问题'),false)
    await uploadDraft(page)
    const data=page.calls.find(c=>c[0]==='upload')[1]
    assert.equal(data.get('title'),'测试规程');assert.equal(data.get('doc_key'),'TEST-01');assert.equal(data.get('revision'),'V1');assert.equal(data.get('file').name,'test.txt')
    assert.match(page.text(),/供测试的提取文本/)
    await page.click('确认发布');assert.equal(page.calls.filter(c=>c[0]==='action').length,0)
    page.controls('checkbox')[0].props['onUpdate:modelValue'](true);await page.settle();await page.click('确认发布')
    assert.deepEqual(page.calls.find(c=>c[0]==='action'),['action',3,{action:'publish',version:1}])
    assert.match(page.text(),/当前资料已发布/);assert.match(page.text(),/供测试的提取文本/)
  }finally{page.app.unmount()}
})

test('draft publish conflicts preserve the preview and report that refresh is required',async()=>{
  const page=await mountPage({permissions:['knowledge:manage'],publishFailure:'资料状态已变更，请刷新后重试'})
  try{
    await uploadDraft(page);page.controls('checkbox')[0].props['onUpdate:modelValue'](true);await page.settle();await page.click('确认发布')
    assert.match(page.text(),/资料状态已变更，请刷新后重试/);assert.match(page.text(),/供测试的提取文本/)
    assert.equal(page.controls('drawer').length,1)
  }finally{page.app.unmount()}
})

test('unsupported uploads never reach the API',async()=>{
  const page=await mountPage({permissions:['knowledge:manage']})
  try{
    await page.click('上传资料');await page.chooseFile(new File(['bad'],'test.exe'))
    await page.click('保存为草稿')
    assert.equal(page.calls.filter(c=>c[0]==='upload').length,0)
    assert.match(page.text(),/请选择 TXT|请填写文档标题/)
  }finally{page.app.unmount()}
})

test('retiring published knowledge confirms the impact and sends the current version',async()=>{
  const page=await mountPage({permissions:['knowledge:manage'],documents:[{...draft,state:'published',version:4}]})
  try{
    await page.click('停用')
    assert.match(page.confirmations[0][0],/不再用于知识问答/)
    assert.deepEqual(page.calls.find(c=>c[0]==='action'),['action',3,{action:'retire',version:4}])
  }finally{page.app.unmount()}
})
