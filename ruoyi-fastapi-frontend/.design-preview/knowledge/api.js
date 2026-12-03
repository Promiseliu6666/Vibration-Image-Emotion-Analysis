const empty = new URLSearchParams(location.search).has('empty')
let documents = empty ? [] : [
 {id:1,title:'磷酸装置巡检规程（示例）',doc_key:'DEMO-SOP-001',revision:'V2.0',scope:'磷酸装置',filename:'巡检规程.pdf',state:'published',version:2,chunk_count:12,created_at:'2026-12-03T01:20:00Z'},
 {id:2,title:'过滤设备维护手册（示例）',doc_key:'DEMO-MAN-002',revision:'V1.2',scope:'过滤工序',filename:'维护手册.docx',state:'published',version:2,chunk_count:18,created_at:'2026-12-02T03:30:00Z'},
 {id:3,title:'储运岗位交接记录（示例）',doc_key:'DEMO-LOG-003',revision:'V1.0',scope:'储运工序',filename:'交接记录.pdf',state:'draft',version:1,chunk_count:6,created_at:'2026-12-02T01:00:00Z'},
 {id:4,title:'常见设备故障案例（示例）',doc_key:'DEMO-CASE-004',revision:'V1.0',scope:'通用',filename:'故障案例.md',state:'draft',version:1,chunk_count:9,created_at:'2026-12-01T06:20:00Z'},
 {id:5,title:'旧版巡检记录说明（示例）',doc_key:'DEMO-SOP-000',revision:'V1.0',scope:'通用',filename:'巡检说明.txt',state:'retired',version:3,chunk_count:4,created_at:'2026-11-28T02:00:00Z'}
]
const chunks = [{chunk_id:1,location:'第 1 页 · 示例',text:'这是用于页面设计验证的示例资料，不是现场操作规程。正式使用时应上传本厂经过审核的现行文件。'}]
export const getKnowledgeCatalog = async () => ({data:{scopes:['通用','磷酸装置','过滤工序','储运工序'],formats:['.pdf','.docx','.txt','.md'],max_upload_bytes:10485760}})
export const listKnowledgeDocuments = async () => ({data:documents.map(d=>({...d}))})
export const getKnowledgeDocument = async id => ({data:{...documents.find(d=>d.id===id),chunks}})
export const uploadKnowledgeDocument = async data => {const doc={id:Date.now(),title:data.get('title'),doc_key:data.get('doc_key'),revision:data.get('revision'),scope:data.get('scope'),filename:data.get('file').name,state:'draft',version:1,chunk_count:1,created_at:new Date().toISOString()};documents.unshift(doc);return {data:doc}}
export const actOnKnowledgeDocument = async (id,body) => {const doc=documents.find(d=>d.id===id);doc.state=body.action==='publish'?'published':'retired';doc.version++;return {data:{...doc}}}
export const askKnowledge = async () => ({data:{mode:'extractive',answer:'这是页面设计中的检索示例。正式检索会展示已发布资料的原文，供核对后用于工程问答。',sources:[{...documents[0],...chunks[0],document_id:1,text:chunks[0].text}],notice:'设计预览 · 演示结果，不是现场操作建议。'}})
