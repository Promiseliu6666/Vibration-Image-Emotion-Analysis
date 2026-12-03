<template>
  <div class="knowledge-page">
    <el-result v-if="!canAsk && !canManage" icon="warning" title="暂无知识库访问权限" sub-title="请管理员分配知识问答或知识库管理权限后重新登录。" />
    <template v-else>
      <header class="page-heading">
        <div class="heading-copy"><div class="eyebrow"><span class="brand-mark">知</span> KNOWLEDGE CENTER <span class="eyebrow-divider">/</span> 小智工程助手</div><h1>让工程经验，成为随时可问的知识</h1><p>集中管理规程、手册与故障记录，让小智的每一次回答都有据可查。</p></div>
        <div class="heading-actions"><el-button :loading="loading" @click="refresh">刷新资料</el-button><el-button v-if="canManage" type="primary" @click="openUpload">上传资料</el-button></div>
      </header>
      <div v-if="canManage" class="metrics" aria-label="知识资料概览">
        <button v-for="metric in metrics" :key="metric.state" class="metric-card" :class="{selected:activeTab === 'manage' && documentState === metric.state}" type="button" @click="focusDocuments(metric.state)"><span class="metric-label">{{ metric.label }}<span class="metric-symbol" :class="metric.tone">{{ metric.symbol }}</span></span><strong>{{ catalogReady ? metric.count : '—' }}<small>份</small></strong><span class="metric-caption">{{ metric.caption }}</span></button>
      </div>
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="notice" />
      <div class="knowledge-layout"><el-tabs v-model="activeTab" class="workspace">
        <el-tab-pane v-if="canManage" label="资料管理" name="manage">
          <div class="documents-summary"><div><h2>知识资料</h2><p>管理每一份可供小智取用的工程依据。</p></div><span class="library-count">共 {{ filteredDocuments.length }} 份资料</span></div>
          <div v-if="documentCounts.draft > 0" class="review-banner"><span class="review-dot"></span><p><strong>{{ documentCounts.draft }} 份资料等待审核</strong><span>核对提取文本后发布，即可参与知识检索。</span></p><el-button link type="primary" @click="focusDocuments('draft')">去审核 →</el-button></div>
          <div class="document-filters"><el-input v-model="documentSearch" clearable placeholder="搜索资料名称、编码或版本" /><el-select v-model="documentState" clearable placeholder="全部状态"><el-option v-for="(label, value) in stateLabels" :key="value" :label="label" :value="value" /></el-select></div>
          <el-table v-if="filteredDocuments.length > 0" v-loading="loading" :data="filteredDocuments" row-key="id" empty-text="暂无符合条件的资料">
            <el-table-column label="资料名称" min-width="240"><template #default="{ row }"><div class="document-name"><span class="file-badge" :class="fileType(row.filename).toLowerCase()">{{ fileType(row.filename) }}</span><div><strong>{{ row.title }}</strong><div class="subtext">{{ row.doc_key }} <span>· {{ row.revision }}</span></div></div></div></template></el-table-column>
            <el-table-column prop="scope" label="适用范围" min-width="140" />
            <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="stateTypes[row.state] || 'info'">{{ stateLabels[row.state] || row.state }}</el-tag></template></el-table-column>
            <el-table-column label="上传时间" min-width="165"><template #default="{ row }">{{ formatKnowledgeTime(row.created_at) }}</template></el-table-column>
            <el-table-column label="操作" width="160" fixed="right"><template #default="{ row }"><el-button type="primary" link @click="previewDocument(row.id)">{{ row.state === 'draft' ? '预览 / 审核' : '查看文本' }}</el-button><el-button v-if="row.state === 'published'" type="danger" link :disabled="acting" @click="retireDocument(row)">停用</el-button></template></el-table-column>
          </el-table>
          <div v-else v-loading="loading" class="library-empty"><div class="empty-document" aria-hidden="true">▤</div><h3>{{ documents.length ? '没有找到匹配的资料' : '从第一份工程资料开始' }}</h3><p>{{ documents.length ? '试试其他关键词，或清除状态筛选。' : '上传一份规程或设备手册，审核发布后即可用于知识问答。' }}</p><el-button v-if="!documents.length && canManage" type="primary" @click="openUpload">上传资料</el-button><el-button v-else @click="documentSearch = ''; documentState = ''">清除筛选</el-button><small>支持 PDF、DOCX、TXT、Markdown · 单份不超过 10 MiB</small></div>
          <div class="library-footer"><span><i></i>仅已发布资料参与知识问答</span><span>更新资料时，请上传新的修订版本</span></div>
        </el-tab-pane>
        <el-tab-pane v-if="canAsk" label="检索验证" name="ask">
          <div class="ask-layout">
            <section class="question-panel" aria-label="工程问题">
              <div class="section-heading"><h2>检索验证</h2><el-tag type="info">来源可追溯</el-tag></div>
              <p class="muted">先在这里试问，核对小智能检索到哪些资料。</p>
              <el-form label-position="top" @submit.prevent="submitQuestion">
                <el-form-item label="适用范围"><el-select v-model="questionScope" :disabled="asking" filterable><el-option v-for="scope in scopes" :key="scope" :label="scope" :value="scope" /></el-select></el-form-item>
                <el-form-item label="你的问题"><el-input v-model="question" type="textarea" :rows="6" maxlength="2000" show-word-limit :disabled="asking" placeholder="请描述设备、工序和遇到的问题" /></el-form-item>
                <el-button type="primary" :loading="asking" :disabled="!catalogReady" @click="submitQuestion">{{ asking ? '正在查找资料…' : '验证检索' }}</el-button>
              </el-form>
              <p v-if="askError" class="inline-error" role="alert">{{ askError }}</p>
              <div class="scope-note"><strong>设备取用资料</strong><p>仅使用已发布、适用范围匹配的资料。选择具体范围时同时检索“通用”资料。</p><p>资料中没有依据时显示未找到，不生成现场工艺参数。</p></div>
            </section>
            <section class="answer-panel" aria-label="检索结果与资料来源" aria-live="polite">
              <template v-if="answer">
                <div class="section-heading"><h2>{{ answer.mode === 'insufficient' ? '尚未找到足够依据' : '检索结果' }}</h2><el-tag :type="answer.mode === 'insufficient' ? 'warning' : 'success'">{{ modeLabels[answer.mode] || '检索结果' }}</el-tag></div>
                <p class="answered-question">{{ answeredQuestion }} <span>· {{ answeredScope }}</span></p>
                <p v-if="answer.notice" class="answer-notice">{{ answer.notice }}</p>
                <div class="answer-text">{{ answer.answer }}</div>
                <div v-if="answer.sources?.length" class="sources">
                  <h3>资料来源 <span>{{ answer.sources.length }}</span></h3>
                  <article v-for="(source, index) in answer.sources" :key="source.chunk_id" class="source-card">
                    <div class="source-heading"><span class="source-number">{{ index + 1 }}</span><strong>{{ source.title }}</strong></div>
                    <p class="source-meta">{{ source.doc_key }} · {{ source.revision }} · {{ source.scope }} · {{ source.location }}</p>
                    <p class="source-excerpt">{{ source.text }}</p>
                  </article>
                </div>
                <p v-if="answer.mode === 'insufficient'" class="muted no-evidence">可补充设备位号、规程名称或具体工序；也可请知识库维护人员上传并发布相关资料。</p>
              </template>
              <el-empty v-else :description="asking ? '正在检索已发布资料…' : '验证后，这里将显示资料原文和出处。'" />
            </section>
          </div>
        </el-tab-pane>
      </el-tabs>
      <aside class="connection-panel" aria-label="实体小智接入情况">
        <div class="assistant-visual"><span class="visual-orbit orbit-one"></span><span class="visual-orbit orbit-two"></span><svg viewBox="0 0 100 100" aria-hidden="true"><rect x="20" y="29" width="60" height="51" rx="17"/><path d="M50 29V19M35 87h30M13 46v18M87 46v18"/><circle cx="50" cy="14" r="5"/><rect class="robot-face" x="30" y="39" width="40" height="25" rx="9"/><path class="robot-eyes" d="M41 49v5M59 49v5M45 70h10"/></svg><span class="visual-caption">小智 · 现场工程伙伴</span></div>
        <div class="connection-body"><div class="section-heading"><h2>把知识带到现场</h2><span class="connection-status"><i></i>待联调</span></div><p class="muted">工程师开口提问，小智查找适用资料并语音回答。</p>
          <ol class="connection-steps"><li><span>01</span><div><strong>整理工程资料</strong><p>上传规程、手册与故障经验</p></div></li><li><span>02</span><div><strong>审核并发布</strong><p>核对版本、内容与适用工序</p></div></li><li><span>03</span><div><strong>接入实体小智</strong><p>完成服务配置与语音联调</p></div></li></ol>
          <div class="connection-note"><strong>接入状态尚未验证</strong><p>资料发布后可在本页验证检索。实体设备能否调用和播报，需完成联调确认。</p></div>
          <el-button v-if="canAsk" class="validate-link" @click="activeTab = 'ask'">验证资料检索 <span aria-hidden="true">↗</span></el-button>
        </div>
      </aside></div>
    </template>

    <el-dialog v-model="uploadOpen" title="上传知识资料" width="min(680px, 94vw)" :close-on-click-modal="false" :close-on-press-escape="!uploading" :show-close="!uploading">
      <el-form label-position="top">
        <div class="form-grid">
          <el-form-item label="文档标题"><el-input v-model="uploadForm.title" maxlength="160" placeholder="规程、手册或记录名称" :disabled="uploading" /></el-form-item>
          <el-form-item label="文档编码"><el-input v-model="uploadForm.doc_key" maxlength="80" placeholder="同一份资料的不同版本使用相同编码" :disabled="uploading" /></el-form-item>
          <el-form-item label="版本号"><el-input v-model="uploadForm.revision" maxlength="40" placeholder="填写资料上的版本标识" :disabled="uploading" /></el-form-item>
          <el-form-item label="适用范围"><el-input v-model="uploadForm.scope" maxlength="120" placeholder="通用，或具体装置 / 工序范围" :disabled="uploading" /></el-form-item>
        </div>
        <el-form-item label="资料文件"><div class="file-select"><span class="upload-symbol" aria-hidden="true">↑</span><strong>选择一份工程资料</strong><input ref="fileInput" type="file" :accept="acceptedFormats.join(',')" :disabled="uploading" aria-label="选择知识资料文件" @change="chooseFile" /><p>{{ uploadFile ? uploadFile.name : '支持 TXT、Markdown、PDF、DOCX，单份不超过 10 MiB。' }}</p></div></el-form-item>
      </el-form>
      <p class="muted">PDF 需要可提取文本；扫描图片文档需先完成文字识别。上传后请在预览中核对提取结果。</p>
      <p v-if="uploadError" class="inline-error" role="alert">{{ uploadError }}</p>
      <template #footer><el-button :disabled="uploading" @click="uploadOpen = false">取消</el-button><el-button type="primary" :loading="uploading" @click="submitUpload">保存为草稿</el-button></template>
    </el-dialog>

    <el-drawer v-model="previewOpen" title="知识资料预览" size="min(760px, 96vw)" :close-on-click-modal="!acting" :close-on-press-escape="!acting" :show-close="!acting">
      <template v-if="preview">
        <div class="section-heading"><h2>{{ preview.title }}</h2><el-tag :type="stateTypes[preview.state] || 'info'">{{ stateLabels[preview.state] || preview.state }}</el-tag></div>
        <el-descriptions :column="1" border><el-descriptions-item label="文档编码">{{ preview.doc_key }}</el-descriptions-item><el-descriptions-item label="版本">{{ preview.revision }}</el-descriptions-item><el-descriptions-item label="适用范围">{{ preview.scope }}</el-descriptions-item><el-descriptions-item label="文件名">{{ preview.filename }}</el-descriptions-item></el-descriptions>
        <div class="review-actions" v-if="preview.state === 'draft'">
          <p>发布后可用于工程问答；同编码、同适用范围的旧发布版本将被替代。</p>
          <el-checkbox v-model="reviewChecked" :disabled="acting">已核对提取文本、版本与适用范围</el-checkbox>
          <el-button type="primary" :loading="acting" :disabled="!reviewChecked" @click="publishDocument">确认发布</el-button>
        </div>
        <p v-else-if="preview.state === 'published'" class="muted preview-note">当前资料已发布，可参与适用范围内的知识检索。</p>
        <p v-else class="muted preview-note">当前资料不参与知识检索。更新内容时，请使用相同文档编码和适用范围上传新版本。</p>
        <p v-if="previewError" class="inline-error" role="alert">{{ previewError }}</p>
        <h3 class="extraction-heading">提取文本 · {{ preview.chunks?.length || 0 }} 个片段</h3>
        <div v-if="!preview.chunks?.length" class="muted">没有可预览的文本片段。</div>
        <article v-for="(chunk, index) in preview.chunks || []" :key="chunk.chunk_id || chunk.id || index" class="preview-chunk"><strong>{{ chunk.location || `片段 ${index + 1}` }}</strong><p>{{ chunk.text }}</p></article>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import useUserStore from '@/store/modules/user'
import * as api from '@/api/knowledge'
import { KNOWLEDGE_FORMATS, KNOWLEDGE_MAX_UPLOAD_BYTES, validateKnowledgeFile, validateKnowledgeMetadata, knowledgeError, formatKnowledgeTime } from '@/utils/knowledge'

const user = useUserStore()
const can = permission => user.permissions.includes('*:*:*') || user.permissions.includes(permission)
const canAsk = computed(() => can('knowledge:ask'))
const canManage = computed(() => can('knowledge:manage'))
const activeTab = ref(canManage.value ? 'manage' : 'ask')
const loading = ref(false), error = ref(''), catalogReady = ref(false)
const catalog = ref({ scopes: ['通用'], model_enabled: false, model_configured: false, formats: KNOWLEDGE_FORMATS, max_upload_bytes: KNOWLEDGE_MAX_UPLOAD_BYTES })
const scopes = computed(() => [...new Set(['通用', ...(catalog.value.scopes || [])])])
const acceptedFormats = computed(() => catalog.value.formats || KNOWLEDGE_FORMATS)
const question = ref(''), questionScope = ref('通用'), asking = ref(false), askError = ref(''), answer = ref(null), answeredQuestion = ref(''), answeredScope = ref('')
const modeLabels = { extractive: '资料原文', insufficient: '依据不足' }
const documents = ref([]), documentSearch = ref(''), documentState = ref('')
const stateLabels = { draft: '草稿', published: '已发布', retired: '已停用', superseded: '已替代' }
const stateTypes = { draft: 'info', published: 'success', retired: 'info', superseded: 'info' }
const filteredDocuments = computed(() => documents.value.filter(doc => (!documentState.value || doc.state === documentState.value || (documentState.value === 'retired' && doc.state === 'superseded')) && [doc.title, doc.doc_key, doc.revision, doc.scope].join(' ').toLowerCase().includes(documentSearch.value.trim().toLowerCase())))
const documentCounts = computed(() => ({ draft:documents.value.filter(d => d.state === 'draft').length, published:documents.value.filter(d => d.state === 'published').length, retired:documents.value.filter(d => ['retired','superseded'].includes(d.state)).length }))
const metrics = computed(() => [
  { state:'', label:'全部资料',count:documents.value.length,caption:'工程知识的统一归档',symbol:'▤',tone:'blue' },
  { state:'published',label:'已发布',count:documentCounts.value.published,caption:'可供小智检索使用',symbol:'✓',tone:'green' },
  { state:'draft',label:'待审核',count:documentCounts.value.draft,caption:'核对正文后即可发布',symbol:'◷',tone:'amber' },
  { state:'retired',label:'已停用',count:documentCounts.value.retired,caption:'保留记录，不参与问答',symbol:'−',tone:'slate' }
])
function focusDocuments(state) { activeTab.value = 'manage'; documentState.value = state; documentSearch.value = '' }
function fileType(filename) { const extension = String(filename || '').split('.').pop().toUpperCase(); return ['PDF','DOCX','TXT','MD'].includes(extension) ? extension : 'DOC' }
const uploadOpen = ref(false), uploading = ref(false), uploadError = ref(''), uploadFile = ref(null), fileInput = ref()
const uploadForm = reactive({ title: '', doc_key: '', revision: '', scope: '通用' })
const previewOpen = ref(false), preview = ref(null), previewError = ref(''), reviewChecked = ref(false), acting = ref(false)

async function refresh() {
  if (!canAsk.value && !canManage.value) return
  if (loading.value) return
  loading.value = true; error.value = ''
  try {
    const tasks = [api.getKnowledgeCatalog()]
    if (canManage.value) tasks.push(api.listKnowledgeDocuments())
    const [metadata, library] = await Promise.all(tasks)
    catalog.value = metadata.data; catalogReady.value = true
    if (!scopes.value.includes(questionScope.value)) questionScope.value = '通用'
    if (library) documents.value = library.data
  } catch (exception) { error.value = knowledgeError(exception) } finally { loading.value = false }
}

async function submitQuestion() {
  if (!canAsk.value || asking.value || !catalogReady.value) return
  askError.value = ''
  const text = question.value.trim()
  if (!text) { askError.value = '请先输入工程问题'; return }
  if (text.length > 2000) { askError.value = '问题不能超过 2000 字'; return }
  asking.value = true; answer.value = null
  answeredQuestion.value = text; answeredScope.value = questionScope.value
  try { answer.value = (await api.askKnowledge({ question: text, scope: questionScope.value })).data }
  catch (exception) { askError.value = knowledgeError(exception) } finally { asking.value = false }
}

function openUpload() {
  if (!canManage.value) return
  uploadError.value = ''; uploadFile.value = null
  Object.assign(uploadForm, { title: '', doc_key: '', revision: '', scope: '通用' })
  if (fileInput.value) fileInput.value.value = ''
  uploadOpen.value = true
}

function chooseFile(event) {
  const file = event.target.files?.[0] || null
  const validation = validateKnowledgeFile(file, catalog.value.max_upload_bytes || KNOWLEDGE_MAX_UPLOAD_BYTES, acceptedFormats.value)
  uploadError.value = validation; uploadFile.value = validation ? null : file
  if (validation) { event.target.value = ''; return }
  if (!uploadForm.title.trim()) uploadForm.title = file.name.replace(/\.[^.]+$/, '').slice(0, 160)
}

async function submitUpload() {
  if (!canManage.value || uploading.value) return
  uploadError.value = validateKnowledgeMetadata(uploadForm) || validateKnowledgeFile(uploadFile.value, catalog.value.max_upload_bytes || KNOWLEDGE_MAX_UPLOAD_BYTES, acceptedFormats.value)
  if (uploadError.value) return
  const data = new FormData()
  for (const [key, value] of Object.entries(uploadForm)) data.append(key, value.trim())
  data.append('file', uploadFile.value)
  uploading.value = true
  try {
    const result = await api.uploadKnowledgeDocument(data)
    uploadOpen.value = false; ElMessage.success('资料已保存为草稿，请核对提取文本后发布')
    await refresh(); await previewDocument(result.data.id)
  } catch (exception) { uploadError.value = knowledgeError(exception) } finally { uploading.value = false }
}

async function previewDocument(id) {
  if (!canManage.value) return
  previewError.value = ''; reviewChecked.value = false
  try { preview.value = (await api.getKnowledgeDocument(id)).data; previewOpen.value = true }
  catch (exception) { error.value = knowledgeError(exception) }
}

async function publishDocument() {
  if (!canManage.value || acting.value || !reviewChecked.value || preview.value?.state !== 'draft') return
  acting.value = true; previewError.value = ''
  try {
    preview.value = { ...preview.value, ...(await api.actOnKnowledgeDocument(preview.value.id, { action: 'publish', version: preview.value.version })).data }
    reviewChecked.value = false; answer.value = null
    ElMessage.success('资料已发布'); await refresh()
  } catch (exception) { previewError.value = knowledgeError(exception) } finally { acting.value = false }
}

async function retireDocument(document) {
  if (!canManage.value || acting.value) return
  try { await ElMessageBox.confirm(`确认停用“${document.title}”（${document.revision}）？停用后不再用于知识问答。`, '停用知识资料', { type: 'warning' }) }
  catch { return }
  acting.value = true; error.value = ''
  try {
    await api.actOnKnowledgeDocument(document.id, { action: 'retire', version: document.version })
    answer.value = null; ElMessage.success('资料已停用'); await refresh()
  } catch (exception) { error.value = knowledgeError(exception) } finally { acting.value = false }
}

onMounted(refresh)
</script>

<style scoped>
.knowledge-page{min-height:calc(100vh - 84px);padding:28px;background:#f5f7fa;color:#26364b}.page-heading{display:flex;justify-content:space-between;align-items:center;gap:20px;margin-bottom:24px}.eyebrow{font-size:12px;letter-spacing:1px;color:#557794}.page-heading h1{font-size:26px;font-weight:600;margin:8px 0 10px}.page-heading p,.muted{font-size:13px;line-height:1.8;color:#748196;margin:0}.notice{margin-bottom:18px}.workspace{padding:8px 22px 22px;background:#fff;border:1px solid #e3e9ef;border-radius:10px}.ask-layout{display:grid;grid-template-columns:minmax(280px,.85fr) minmax(0,1.6fr);gap:26px;padding-top:18px;align-items:start}.question-panel{padding:20px;background:#f7f9fc;border:1px solid #e6ecf3;border-radius:8px}.section-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:12px}.section-heading h2{font-size:18px;font-weight:600;line-height:1.6;margin:0;overflow-wrap:anywhere}.question-panel .muted{margin-bottom:20px}.el-select{width:100%}.question-panel .el-button{width:100%}.scope-note{margin-top:24px;border-top:1px solid #e1e7ef;padding-top:17px}.scope-note strong{font-size:13px;font-weight:500}.scope-note p{font-size:12px;color:#7e8c9f;line-height:1.8;margin:8px 0 0}.answer-panel{padding:5px 4px;min-width:0}.answered-question{font-size:13px;line-height:1.7;color:#718399;padding-bottom:15px;border-bottom:1px solid #e9edf3;margin:10px 0 18px;overflow-wrap:anywhere}.answered-question span{color:#8e9aaa}.answer-text{font-size:14px;line-height:1.95;white-space:pre-wrap;overflow-wrap:anywhere;color:#34485f}.answer-notice{background:#fff8eb;color:#9d7138;padding:10px 13px;border-radius:6px;font-size:12px;line-height:1.7}.sources{margin-top:28px}.sources h3,.extraction-heading{font-size:14px;font-weight:600;margin:0 0 15px}.sources h3 span{margin-left:6px;color:#8b99aa;font-size:12px;font-weight:400}.source-card{border:1px solid #e2e9f1;border-radius:7px;padding:15px 17px;margin-top:12px}.source-heading{display:flex;align-items:flex-start;gap:9px;font-size:13px;line-height:1.7}.source-heading strong{overflow-wrap:anywhere;font-weight:500}.source-number{min-width:22px;height:22px;text-align:center;background:#edf3fb;color:#4b77aa;border-radius:4px;font-size:12px}.source-meta{font-size:11px;line-height:1.8;color:#8a97a6;margin:8px 0 10px;overflow-wrap:anywhere}.source-excerpt{font-size:12px;color:#60748b;line-height:1.9;white-space:pre-wrap;overflow-wrap:anywhere;margin:0}.no-evidence{margin-top:20px}.inline-error{font-size:13px;line-height:1.8;color:#bd4343;margin:12px 0;overflow-wrap:anywhere}.documents-summary{display:flex;justify-content:space-between;align-items:center;gap:22px;margin:16px 0 22px}.documents-summary p{font-size:13px;line-height:1.8;color:#748196;margin:0}.document-filters{display:flex;gap:12px;margin-bottom:20px}.document-filters>.el-input{max-width:380px}.document-filters>.el-select{width:160px}.subtext{font-size:12px;color:#8a97a6;margin-top:6px}.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:0 18px}.file-select{width:100%;padding:15px;border:1px dashed #cbd7e6;border-radius:6px;background:#f8fafd}.file-select input{max-width:100%;font-size:12px;color:#60748b}.file-select p{font-size:12px;line-height:1.8;color:#8190a3;margin:10px 0 0;overflow-wrap:anywhere}.review-actions{display:flex;flex-direction:column;align-items:flex-start;gap:12px;background:#f2f7fc;border:1px solid #dce7f4;border-radius:7px;padding:16px;margin-top:20px}.review-actions p{font-size:12px;line-height:1.8;color:#60748b;margin:0}.review-actions .el-checkbox{height:auto;white-space:normal;line-height:1.7}.preview-note{margin-top:18px}.extraction-heading{margin-top:26px}.preview-chunk{background:#fafbfd;border:1px solid #e7edf4;border-radius:6px;padding:14px 16px;margin-top:12px}.preview-chunk strong{font-size:12px;font-weight:500;color:#647b96}.preview-chunk p{font-size:13px;line-height:1.9;color:#40576f;white-space:pre-wrap;overflow-wrap:anywhere;margin:9px 0 0}@media(min-width:1500px){.ask-layout{grid-template-columns:minmax(320px,.7fr) minmax(0,1.6fr);gap:35px}.answer-panel{padding:5px 14px}}@media(max-width:1000px){.ask-layout{grid-template-columns:1fr;gap:25px}.question-panel .el-button{width:auto;min-width:160px}.question-panel .el-form{display:block}.answer-panel{border-top:1px solid #e8edf3;padding-top:24px}.documents-summary{align-items:flex-start}}@media(max-width:600px){.knowledge-page{padding:16px 10px}.workspace{padding:8px 12px 18px}.page-heading{align-items:flex-start}.page-heading h1{font-size:23px}.page-heading p{font-size:12px}.question-panel{padding:16px 13px}.section-heading{align-items:flex-start;flex-wrap:wrap}.form-grid{grid-template-columns:1fr}.documents-summary{flex-direction:column;gap:13px}.document-filters{flex-direction:column}.document-filters>.el-select{width:100%}.source-card{padding:13px}.ask-layout{padding-top:10px}.review-actions .el-checkbox{align-items:flex-start}}
.workspace :deep(.el-table__empty-text){width:100%;line-height:normal}.workspace :deep(.el-table__empty-block){width:100%!important}
/* Knowledge workspace: calm industrial blue, clear review states and document hierarchy. */
.knowledge-page{--kb-blue:#3165d2;--kb-ink:#21334d;--kb-muted:#7a8799;--el-color-primary:#3165d2;background:#f4f6f9;padding:30px 28px 40px;font-family:"Microsoft YaHei","PingFang SC",sans-serif;color:var(--kb-ink)}
.page-heading{margin-bottom:26px;align-items:center}.heading-copy{min-width:0}.eyebrow{display:flex;align-items:center;gap:9px;font-size:10px;letter-spacing:1.1px;font-weight:600;color:#7e8da3}.brand-mark{display:grid;place-items:center;width:23px;height:23px;border-radius:6px;background:#e6edfc;color:var(--kb-blue);font-size:12px;letter-spacing:0}.eyebrow-divider{color:#c5cddb;margin:0 2px}.page-heading h1{font-size:26px;letter-spacing:.2px;margin:13px 0 10px;line-height:1.45;font-weight:600}.page-heading p{font-size:13px;color:var(--kb-muted)}.heading-actions{display:flex;gap:10px;flex-shrink:0}.heading-actions .el-button+.el-button{margin-left:0}.heading-actions .el-button{height:38px;border-radius:7px;padding:0 17px}
.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin:0 0 24px}.metric-card{font:inherit;cursor:pointer;text-align:left;padding:18px 20px;background:#fff;border:1px solid #e4e9f1;border-radius:10px;transition:border-color .18s,box-shadow .18s;color:inherit;min-width:0}.metric-card:hover{border-color:#a8bff1;box-shadow:0 3px 10px #26467d09}.metric-card.selected{border-color:#c3d3f5}.metric-label{display:flex;align-items:center;justify-content:space-between;font-size:12px;color:#66768c}.metric-symbol{display:grid;place-items:center;width:28px;height:28px;border-radius:7px;font-size:16px;background:#eef3fc;color:#4270cc}.metric-symbol.green{background:#eaf6f0;color:#409778}.metric-symbol.amber{background:#fff5e5;color:#bf8a3c}.metric-symbol.slate{background:#f0f2f6;color:#8b98ac}.metric-card>strong{display:block;font-size:29px;font-weight:600;margin:8px 0 10px;line-height:1.2;font-variant-numeric:tabular-nums}.metric-card small{font-weight:400;font-size:11px;color:#98a3b3;margin-left:8px}.metric-caption{font-size:11px;color:#919bac}
.knowledge-layout{display:grid;grid-template-columns:minmax(0,1fr) 276px;gap:20px;align-items:start}.workspace{min-width:0;border-radius:11px;padding:7px 20px 0;overflow:hidden;box-shadow:0 2px 6px #1d355004}.workspace :deep(.el-tabs__header){margin-bottom:0}.workspace :deep(.el-tabs__nav-wrap:after){height:1px;background:#e9edf4}.workspace :deep(.el-tabs__item){font-size:13px;height:52px;color:#8390a3;font-weight:500}.workspace :deep(.el-tabs__item.is-active){color:var(--kb-blue);font-weight:600}.workspace :deep(.el-tabs__active-bar){height:3px;border-radius:3px}.documents-summary{margin:25px 0 18px}.documents-summary h2{font-size:17px;font-weight:600;margin:0 0 8px}.documents-summary p{font-size:12px}.library-count{font-size:11px;color:#919cad}.document-filters{gap:10px;margin:17px 0}.document-filters>.el-input{max-width:none;flex:1}.document-filters>.el-select{width:130px;flex-shrink:0}.document-filters :deep(.el-input__wrapper),.document-filters :deep(.el-select__wrapper){box-shadow:0 0 0 1px #e3e8f0 inset;min-height:36px;border-radius:6px;font-size:12px}.review-banner{display:flex;align-items:center;gap:10px;padding:12px 14px;background:#fff9ef;border:1px solid #f6ead1;border-radius:7px}.review-dot{width:6px;height:6px;background:#d9a34a;border-radius:50%;flex-shrink:0}.review-banner p{margin:0;flex:1;line-height:1.8}.review-banner strong{font-size:12px;font-weight:500;color:#a87d36}.review-banner p>span{font-size:11px;color:#ad9773;margin-left:12px}.review-banner .el-button{font-size:12px}.workspace :deep(.el-table){--el-table-header-bg-color:#f7f9fc;--el-table-header-text-color:#8290a3;--el-table-border-color:#edf0f5;font-size:12px;--el-table-row-hover-bg-color:#f7faff}.workspace :deep(.el-table th.el-table__cell){height:42px;font-weight:400}.workspace :deep(.el-table td.el-table__cell){padding:18px 0}.workspace :deep(.el-table .el-button){font-size:12px}.document-name{display:flex;gap:11px;align-items:center}.document-name strong{font-weight:500;color:#35465f;font-size:12px}.file-badge{width:34px;height:40px;background:#edf3ff;color:#527cc9;font-size:8px;font-weight:700;border:1px solid #dde7fa;border-radius:5px;display:grid;place-items:center;flex-shrink:0}.file-badge.pdf{background:#fff0ed;color:#d27a68;border-color:#f5e1db}.file-badge.txt,.file-badge.md{background:#edf7f1;color:#659580;border-color:#deeee5}.subtext{font-size:10px;margin-top:7px;letter-spacing:.1px;color:#98a2b1}.subtext span{margin-left:4px}.workspace :deep(.el-tag){font-size:10px;height:23px;padding:0 7px;border-radius:4px;border-color:transparent}.library-footer{margin:0 -20px;padding:17px 20px;border-top:1px solid #edf0f5;display:flex;justify-content:space-between;gap:12px;font-size:10px;color:#99a3b2}.library-footer>span:first-child{display:flex;align-items:center;gap:6px}.library-footer i{width:5px;height:5px;background:#69a892;border-radius:50%}.library-empty{padding:40px 20px 48px;line-height:1.6;text-align:center}.empty-document{width:62px;height:64px;display:grid;place-items:center;margin:0 auto 18px;background:#eff4ff;color:#7c9bd4;font-size:33px;border-radius:14px}.library-empty h3{font-size:16px;margin:0 0 10px;color:#4f627f;font-weight:500}.library-empty p{font-size:12px;color:#929eb0;margin:0 0 20px}.library-empty small{display:block;color:#a7b0bd;font-size:10px;margin-top:14px}
.connection-panel{border:1px solid #e3e9f2;border-radius:11px;overflow:hidden;background:#fff}.assistant-visual{height:177px;background:#edf3fd;position:relative;display:flex;align-items:center;justify-content:center;flex-direction:column;overflow:hidden}.assistant-visual svg{width:90px;height:90px;fill:#fff;stroke:#7195cf;stroke-width:2.5;stroke-linecap:round;stroke-linejoin:round;z-index:1;filter:drop-shadow(0 6px 6px #6489c01a)}.assistant-visual .robot-face{fill:#e3edfc;stroke:none}.assistant-visual .robot-eyes{stroke:#6c8fbf;stroke-width:3}.visual-orbit{position:absolute;border:1px solid #dce6f7;border-radius:50%;width:160px;height:160px;top:-4px}.orbit-two{width:235px;height:235px;top:-41px}.visual-caption{color:#7992b7;font-size:10px;margin-top:7px;letter-spacing:1px;z-index:1}.connection-body{padding:22px 19px}.connection-body .section-heading{gap:5px;margin-bottom:10px}.connection-body h2{font-size:15px;white-space:nowrap}.connection-status{font-size:9px;white-space:nowrap;color:#a58b60;background:#fff7e9;border:1px solid #f5ead5;border-radius:4px;display:flex;align-items:center;gap:4px;padding:4px 5px}.connection-status i{width:4px;height:4px;background:#c8a365;border-radius:50%}.connection-body .muted{font-size:11px;line-height:1.9}.connection-steps{list-style:none;margin:23px 0;padding:0}.connection-steps li{display:flex;gap:11px;position:relative;padding-bottom:22px}.connection-steps li:last-child{padding-bottom:0}.connection-steps li:not(:last-child):after{content:'';position:absolute;height:22px;width:1px;background:#e6edf6;left:13px;top:30px}.connection-steps li>span{width:27px;height:27px;background:#f1f5fc;color:#829bc4;font-size:9px;display:grid;place-items:center;border-radius:50%;flex-shrink:0}.connection-steps strong{font-size:11px;font-weight:500;color:#53647e}.connection-steps p{font-size:10px;color:#97a2b3;margin:5px 0 0;line-height:1.6}.connection-note{border:1px solid #e8edf4;background:#f8fafc;border-radius:6px;padding:12px}.connection-note strong{font-size:10px;color:#77889f;font-weight:500}.connection-note p{font-size:10px;line-height:1.8;color:#99a4b4;margin:6px 0 0}.validate-link{width:100%;margin-top:15px;height:34px;border-color:#dbe5f6;background:#f8faff;color:#6889be;font-size:11px}.validate-link span{margin-left:8px}.ask-layout{grid-template-columns:1fr;padding:22px 0;gap:23px}.question-panel{background:#f8fafd;padding:19px;border-color:#e5ecf7}.question-panel .el-button{width:auto;min-width:138px}.question-panel .muted{font-size:12px;margin-bottom:17px}.question-panel :deep(.el-textarea__inner){font-size:12px;line-height:1.8}.scope-note{margin-top:18px;padding-top:14px}.scope-note p{font-size:11px}.scope-note strong{font-size:12px}.answer-panel{border-top:1px solid #e8edf4;padding:22px 0 0}.answer-panel :deep(.el-empty){padding:25px 0}.section-heading h2{font-size:16px}.file-select{display:flex;align-items:center;flex-direction:column;padding:24px 16px;border-color:#cbd9ef;background:#f7faff}.upload-symbol{font-size:28px;color:#7a99ca;margin-bottom:6px}.file-select>strong{font-size:13px;font-weight:500;color:#607897;margin-bottom:13px}.file-select input::file-selector-button{border:1px solid #ccd9ef;border-radius:5px;background:white;padding:6px 12px;color:#6688bf;font-family:inherit;cursor:pointer;margin-right:10px}
.metric-card:focus-visible{outline:3px solid #a8bfed;outline-offset:3px}@media(min-width:1600px){.knowledge-page{padding:34px 36px 48px}.knowledge-layout{grid-template-columns:minmax(0,1fr) 300px;gap:24px}.ask-layout{grid-template-columns:minmax(260px,.85fr) minmax(0,1.2fr)}}@media(max-width:1200px){.knowledge-layout{grid-template-columns:minmax(0,1fr) 244px;gap:16px}.connection-body{padding:20px 15px}.metrics{gap:12px}.metric-card{padding:16px}.page-heading h1{font-size:23px}.review-banner p>span{display:block;margin-left:0}.heading-actions{gap:7px}.heading-actions .el-button{padding:0 11px}}@media(max-width:1000px){.knowledge-layout{grid-template-columns:1fr}.connection-panel{display:grid;grid-template-columns:200px minmax(0,1fr)}.assistant-visual{height:100%;min-height:210px}.connection-steps{display:flex;gap:15px;margin:20px 0}.connection-steps li{padding:0;flex:1}.connection-steps li:after{display:none}.connection-note{display:none}.validate-link{width:auto;margin-top:0}.page-heading{align-items:flex-start}.heading-actions{padding-top:32px}.library-footer{font-size:10px}}@media(max-width:600px){.knowledge-page{padding:20px 12px 28px}.page-heading{display:block;margin-bottom:20px}.page-heading h1{font-size:21px;line-height:1.6;margin-top:13px}.page-heading p{font-size:12px}.eyebrow{font-size:9px;gap:7px}.heading-actions{padding-top:16px}.metrics{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-bottom:18px}.metric-card{padding:14px}.metric-card>strong{font-size:25px}.metric-caption{font-size:10px}.workspace{padding:4px 14px 0}.documents-summary{margin-top:21px}.document-filters{flex-direction:row}.document-filters>.el-select{width:108px}.review-banner{padding:10px}.review-banner .el-button{font-size:11px}.library-footer{margin:0 -14px;padding:14px;flex-wrap:wrap}.library-footer>span:last-child{display:none}.connection-panel{grid-template-columns:110px minmax(0,1fr)}.assistant-visual{min-height:180px}.assistant-visual svg{width:74px;height:74px}.visual-caption{font-size:8px;letter-spacing:0}.connection-body{padding:17px 13px}.connection-steps{display:block;margin:14px 0}.connection-steps li{margin-bottom:10px;align-items:center}.connection-steps p{display:none}.connection-steps li>span{width:20px;height:20px;font-size:8px}.connection-body .muted{font-size:10px}.connection-status{font-size:8px}.connection-body h2{font-size:13px}.library-empty{padding:30px 12px}.library-empty p{line-height:1.9}.question-panel{padding:15px}.ask-layout{padding-top:17px}.form-grid{grid-template-columns:1fr}}
</style>
