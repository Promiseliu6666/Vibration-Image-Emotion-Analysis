<template>
  <el-dialog :model-value="true" title="工艺文档" width="min(1100px, 96vw)" :close-on-click-modal="false" :close-on-press-escape="!busy" :show-close="!busy" :before-close="closeDialog" class="process-document-dialog">
    <el-result v-if="!canRead" icon="warning" title="暂无工艺文档访问权限" sub-title="需要工业工序查看和知识库管理权限。" />
    <div v-else v-loading="loading" class="document-workspace">
      <header class="document-heading"><div><h2>{{ process.unit }} / {{ process.name }}</h2><p>{{ process.code }} · {{ process.station }}</p></div><el-tag :type="mode === 'model' ? 'primary' : 'info'">{{ modeLabels[mode] || '读取生成方式…' }}</el-tag></header>
      <p class="workflow">选择已发布资料 → 审核大纲 → 生成并编辑正文 → 保存为知识库草稿</p>
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon class="notice" />
      <el-alert v-if="staleTask" title="任务已由其他请求更新。当前保留的是本地未保存草稿，请先下载留存，再刷新当前任务查看服务器版本。" type="warning" :closable="false" show-icon class="notice" />
      <el-alert v-if="config.configuration_error" :title="config.configuration_error" type="warning" :closable="false" class="notice" />
      <p v-if="configReady && mode === 'template'" class="mode-note">当前使用资料模板整理：按章节整理已发布原文，未覆盖内容保留为 [待确认]。</p>
      <p v-if="!canWrite" class="mode-note">当前可查看历史文档；新建、生成和保存还需要工序编辑权限。</p>

      <section class="history-panel" aria-label="文档生成历史">
        <el-form label-position="top" class="history-form"><el-form-item label="历史任务"><el-select :model-value="selectedId" placeholder="选择任务，继续审核或编辑" clearable :disabled="busy" @change="selectJob"><el-option v-for="item in jobs" :key="item.id" :value="item.id" :label="`#${item.id} ${item.title} · ${statusLabels[item.status] || item.status}`" /></el-select></el-form-item></el-form>
        <el-button :disabled="busy" @click="refreshHistory">刷新任务列表</el-button>
        <el-button v-if="job" :disabled="busy" @click="reloadJob">刷新当前任务</el-button>
      </section>

      <section v-if="canWrite" class="new-document" aria-label="新建工艺文档">
        <el-form label-position="top" class="new-form">
          <el-form-item label="文档类型"><el-select v-model="createForm.document_type" :disabled="busy"><el-option v-for="(label, value) in typeLabels" :key="value" :value="value" :label="label" /></el-select></el-form-item>
          <el-form-item label="检索适用范围"><el-select v-model="createForm.scope" filterable allow-create default-first-option :disabled="busy" placeholder="选择或输入适用范围"><el-option v-for="scope in scopes" :key="scope" :label="scope" :value="scope" /></el-select></el-form-item>
        </el-form>
        <el-button type="primary" :loading="creating" :disabled="busy || !configReady || !!config.configuration_error || !process.enabled" @click="createDocument">新建文档大纲</el-button>
        <p v-if="!process.enabled" class="muted">工序已停用，可查看历史任务，无法新建文档。</p>
      </section>

      <template v-if="job">
        <div class="task-heading"><h3>#{{ job.id }} {{ job.title }}</h3><el-tag :type="job.status === 'saved' ? 'success' : job.status === 'failed' ? 'danger' : 'warning'">{{ statusLabels[job.status] || job.status }}</el-tag></div>
        <p class="muted">{{ job.scope }} · {{ typeLabels[job.document_type] }} · {{ formatTime(job.updated_at) }} · {{ modeLabels[job.mode] }}</p>
        <p class="muted snapshot">生成时工序：{{ job.process_snapshot?.unit }} / {{ job.process_snapshot?.name }} / {{ job.process_snapshot?.station }}；关联设备：{{ job.process_snapshot?.equipment || '待确认' }}</p>
        <el-alert v-if="job.error" :title="job.error" type="error" :closable="false" class="notice" />
        <el-alert v-if="job.status === 'generating'" :title="job.can_retry ? '任务生成已超时，可确认大纲后重试。' : '该任务正在生成，请稍后刷新当前任务查看结果。'" type="info" :closable="false" class="notice" />

        <section class="evidence-panel" aria-label="生成资料依据">
          <h3>资料依据 <span>{{ job.sources?.length || 0 }} 个片段</span></h3>
          <p v-if="!job.sources?.length" class="no-sources">未检索到适用的已发布资料。本任务仅提供待补充模板，具体步骤与参数均需补充依据后核对。</p>
          <el-collapse v-else><el-collapse-item v-for="(source, index) in job.sources" :key="source.chunk_id" :title="`[${index + 1}] ${source.title} · ${source.doc_key} · ${source.revision} · ${source.location}`" :name="source.chunk_id"><p class="source-meta">适用范围：{{ source.scope }} · 资料 #{{ source.document_id }} · 片段 #{{ source.chunk_id }}</p><pre class="source-text">{{ source.text }}</pre></el-collapse-item></el-collapse>
        </section>

        <section class="outline-panel" aria-label="审核文档大纲">
          <h3>审核大纲</h3>
          <el-form label-position="top"><el-form-item label="章节大纲（每行一章）"><el-input v-model="outlineText" type="textarea" :rows="7" :maxlength="1451" :disabled="busy || !canWrite || !canGenerate" placeholder="每行填写一个章节标题，最多12章，每章不超过120字" /></el-form-item></el-form>
          <div class="outline-actions"><el-button v-if="canWrite && canGenerate" type="primary" :loading="generating" :disabled="busy || staleTask || !!config.configuration_error" @click="generateDocument">{{ job.status === 'failed' || job.status === 'generating' ? '确认大纲并重试生成' : '确认大纲并生成正文' }}</el-button><span class="muted">确认章节顺序和覆盖范围后生成正文。</span></div>
        </section>

        <section v-if="job.status === 'draft_ready' || job.status === 'saved'" class="content-panel" aria-label="编辑文档正文">
          <div class="content-heading"><h3>{{ job.status === 'saved' ? '已保存正文' : '编辑文档草稿' }}</h3><el-button :disabled="busy || !editor.content.trim()" @click="downloadMarkdown">下载 Markdown</el-button></div>
          <p class="muted">逐章核对来源、工序适用性和 [待确认] 项。正文按纯文本显示。</p>
          <el-form label-position="top">
            <el-form-item label="文档正文"><el-input v-model="editor.content" type="textarea" :rows="18" :maxlength="100000" show-word-limit :readonly="!canWrite || job.status === 'saved'" :disabled="busy" /></el-form-item>
            <div v-if="job.status !== 'saved'" class="metadata-grid">
              <el-form-item label="文档标题"><el-input v-model="editor.title" maxlength="160" :disabled="busy || !canWrite" /></el-form-item>
              <el-form-item label="文档编码"><el-input v-model="editor.doc_key" maxlength="80" :disabled="busy || !canWrite" /></el-form-item>
              <el-form-item label="版本号"><el-input v-model="editor.revision" maxlength="40" :disabled="busy || !canWrite" /></el-form-item>
            </div>
          </el-form>
          <template v-if="job.status === 'draft_ready' && canWrite"><el-checkbox v-model="reviewChecked" :disabled="busy || staleTask">已核对正文、资料来源与待确认项</el-checkbox><div class="save-actions"><el-button type="primary" :loading="saving" :disabled="busy || staleTask || !reviewChecked" @click="saveDocument">保存为知识库草稿</el-button><span class="muted">保存后请到工程知识库审核发布，发布前不会用于知识问答。</span></div></template>
          <el-alert v-if="job.status === 'saved'" :title="`已保存为知识库草稿 #${job.knowledge_document_id}，请到工程知识库核对并发布。`" type="success" :closable="false" show-icon class="notice" />
          <router-link v-if="job.status === 'saved'" class="knowledge-link" to="/xiaozhi/knowledge">前往工程知识库审核 →</router-link>
        </section>
      </template>
      <el-empty v-else description="新建大纲，或选择历史任务继续编辑。" />
    </div>
    <template #footer><el-button :disabled="busy" @click="closeDialog">关闭</el-button></template>
  </el-dialog>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import useUserStore from '@/store/modules/user'
import * as api from '@/api/processDocument'
import { getKnowledgeCatalog } from '@/api/knowledge'
import { knowledgeError, formatKnowledgeTime, validateKnowledgeMetadata } from '@/utils/knowledge'

const props = defineProps({ process: { type: Object, required: true } })
const emit = defineEmits(['close'])
const user = useUserStore()
const can = permission => user.permissions.includes('*:*:*') || user.permissions.includes(permission)
const canRead = computed(() => can('industrial:process:list') && can('knowledge:manage'))
const canWrite = computed(() => canRead.value && can('industrial:process:edit'))
const typeLabels = { sop: '操作规程', inspection: '巡检清单', training: '培训材料' }
const statusLabels = { outline_review: '待审核大纲', generating: '正在生成', draft_ready: '待编辑正文', saved: '已存知识库草稿', failed: '生成失败' }
const modeLabels = { template: '资料模板整理', model: '模型生成' }
const formatTime = formatKnowledgeTime
const config = ref({ mode: '', configuration_error: '' }), configReady = ref(false)
const scopes = ref([...new Set([props.process.unit, '通用'].filter(Boolean))])
const createForm = reactive({ scope: props.process.unit || '通用', document_type: 'sop' })
const job = ref(null), jobs = ref([]), selectedId = ref(null), outlineText = ref(''), error = ref('')
const editor = reactive({ title: '', doc_key: '', revision: 'V1', content: '' })
const baselineEditor = ref(''), reviewChecked = ref(false), staleTask = ref(false)
const loading = ref(false), creating = ref(false), generating = ref(false), saving = ref(false)
const busy = computed(() => loading.value || creating.value || generating.value || saving.value)
const mode = computed(() => job.value?.mode || config.value.mode)
const canGenerate = computed(() => ['outline_review', 'failed'].includes(job.value?.status) || (job.value?.status === 'generating' && job.value.can_retry === true))
const dirty = computed(() => staleTask.value || (job.value && job.value.status !== 'saved' && (
  outlineText.value !== (job.value.outline || []).join('\n') ||
  (job.value.status === 'draft_ready' && JSON.stringify(editor) !== baselineEditor.value)
)))
watch(editor, () => { reviewChecked.value = false })

async function confirmDiscard() {
  if (!dirty.value) return true
  try { await ElMessageBox.confirm('当前编辑尚未保存，继续会丢弃这些修改。可先下载正文留存。', '离开当前草稿', { type: 'warning', confirmButtonText: '继续', cancelButtonText: '继续编辑' }); return true }
  catch { return false }
}
async function closeDialog(done) {
  if (busy.value || !await confirmDiscard()) return
  if (typeof done === 'function') done()
  emit('close')
}
function rememberJob(value) {
  jobs.value = [value, ...jobs.value.filter(item => item.id !== value.id)].sort((a, b) => b.id - a.id)
}
function applyJob(value) {
  job.value = value; selectedId.value = value.id; outlineText.value = (value.outline || []).join('\n')
  Object.assign(editor, { title: value.title, doc_key: `${value.process_snapshot?.code || 'PROCESS'}-${value.document_type.toUpperCase()}`.slice(0, 80), revision: 'V1', content: value.content || '' })
  baselineEditor.value = JSON.stringify(editor); reviewChecked.value = false; staleTask.value = false
  rememberJob(value)
}
async function refreshHistory() {
  if (busy.value || !canRead.value) return
  loading.value = true; error.value = ''
  const results = await Promise.allSettled([api.getConfig(), api.listJobs(props.process.id), getKnowledgeCatalog()])
  if (results[0].status === 'fulfilled') { config.value = results[0].value.data; configReady.value = true }
  else configReady.value = false
  if (results[1].status === 'fulfilled') jobs.value = results[1].value.data
  if (results[2].status === 'fulfilled') scopes.value = [...new Set([...scopes.value, ...(results[2].value.data.scopes || [])])]
  error.value = results.filter(result => result.status === 'rejected').map(result => knowledgeError(result.reason)).join('；')
  loading.value = false
}
async function selectJob(id) {
  if (busy.value || !canRead.value || !await confirmDiscard()) return
  if (!id) { job.value = null; selectedId.value = null; error.value = ''; staleTask.value = false; return }
  loading.value = true; error.value = ''
  try { applyJob((await api.getJob(id)).data) }
  catch (e) { error.value = knowledgeError(e) }
  finally { loading.value = false }
}
async function reloadJob() { if (job.value) await selectJob(job.value.id) }
async function createDocument() {
  if (busy.value || !canWrite.value || !props.process.enabled || !configReady.value || config.value.configuration_error) return
  const scope = typeof createForm.scope === 'string' ? createForm.scope.trim() : ''
  if (!scope || scope.length > 120) { error.value = '请填写不超过120字的适用范围'; return }
  if (!await confirmDiscard()) return
  creating.value = true; error.value = ''
  try { applyJob((await api.createJob({ process_id: props.process.id, scope, document_type: createForm.document_type })).data) }
  catch (e) { error.value = knowledgeError(e) }
  finally { creating.value = false }
}
async function syncFailureState() {
  // Only failed generation can adopt a refreshed version automatically for retry.
  // Other concurrent updates require an explicit reload, preserving the local draft.
  try {
    const value = (await api.getJob(job.value.id)).data
    rememberJob(value)
    if (value.status === 'failed' && ['outline_review', 'generating', 'failed'].includes(job.value.status)) job.value = value
    else if (value.version !== job.value.version || value.status !== job.value.status) staleTask.value = true
  }
  catch { /* Keep the original operation error and the editable local draft. */ }
}
async function generateDocument() {
  if (busy.value || staleTask.value || !canWrite.value || !canGenerate.value || config.value.configuration_error) return
  const outline = outlineText.value.split(/\r?\n/).map(value => value.trim()).filter(Boolean)
  if (!outline.length || outline.length > 12 || outline.some(value => value.length > 120)) { error.value = '大纲需包含1至12章，每章标题不超过120字'; return }
  generating.value = true; error.value = ''
  try { applyJob((await api.generateJob(job.value.id, { version: job.value.version, outline })).data) }
  catch (e) { error.value = knowledgeError(e); await syncFailureState() }
  finally { generating.value = false }
}
async function saveDocument() {
  if (busy.value || staleTask.value || !canWrite.value || job.value?.status !== 'draft_ready' || !reviewChecked.value) return
  const validation = validateKnowledgeMetadata({ ...editor, scope: job.value.scope })
  if (validation || !editor.content.trim() || editor.content.length > 100000) { error.value = validation || (editor.content.length > 100000 ? '文档正文不能超过10万字' : '请填写文档正文'); return }
  saving.value = true; error.value = ''
  try {
    const { data } = await api.saveJob(job.value.id, { version: job.value.version, title: editor.title.trim(), doc_key: editor.doc_key.trim(), revision: editor.revision.trim(), content: editor.content })
    applyJob(data); ElMessage.success('已保存为知识库草稿，请审核后发布')
  } catch (e) { error.value = knowledgeError(e); await syncFailureState() }
  finally { saving.value = false }
}
function downloadMarkdown() {
  if (busy.value || !canRead.value || !editor.content.trim()) return
  try {
    const blob = new Blob([editor.content], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob), link = document.createElement('a')
    link.href = url; link.download = `${editor.title.replace(/[\\/:*?"<>|]/g, '_') || '工艺文档草稿'}.md`
    document.body.appendChild(link); link.click(); link.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch { error.value = '下载失败，请重试或复制正文留存' }
}
onMounted(refreshHistory)
</script>

<style scoped>
.document-workspace{color:#26364b}.document-heading,.task-heading,.content-heading{display:flex;align-items:center;justify-content:space-between;gap:16px}.document-heading h2{font-size:20px;margin:0 0 8px;overflow-wrap:anywhere}.document-heading p,.muted{color:#748196;font-size:13px;line-height:1.7;margin:0}.workflow{font-size:13px;color:#557794;background:#f1f6fb;padding:12px 16px;border-radius:8px;line-height:1.8}.notice{margin:14px 0}.mode-note{font-size:13px;color:#64758b;line-height:1.8}.history-panel{display:flex;align-items:center;gap:12px;flex-wrap:wrap;border-top:1px solid #e3e9ef;padding-top:18px;margin-top:18px}.history-form{flex:1;min-width:240px}.history-form .el-form-item{margin-bottom:0}.history-panel>.el-button{margin-top:24px}.new-document{margin:20px 0;padding:18px;background:#f7f9fc;border:1px solid #e3e9ef;border-radius:8px}.new-form{display:grid;grid-template-columns:1fr 1.4fr;gap:18px}.new-document>.muted{margin-top:8px}.el-select{width:100%}.task-heading{margin-top:26px}.task-heading h3{font-size:17px;overflow-wrap:anywhere}.snapshot{margin:8px 0 18px}.evidence-panel,.outline-panel,.content-panel{margin-top:22px;border-top:1px solid #e3e9ef;padding-top:20px}h3{font-size:15px;margin:0 0 14px}h3 span{font-weight:400;color:#8a97a6;font-size:12px;margin-left:8px}.no-sources{padding:12px 16px;border-left:3px solid #dca34e;background:#fff9ee;color:#8b6b37;font-size:13px;line-height:1.9}.source-meta{color:#8a97a6;font-size:12px}.source-text{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.8;font-family:inherit;font-size:13px;max-height:280px;overflow:auto}.outline-actions,.save-actions{display:flex;align-items:center;gap:14px;flex-wrap:wrap}.content-heading{margin-bottom:12px}.metadata-grid{display:grid;grid-template-columns:1.5fr 1fr 0.65fr;gap:16px}.save-actions{margin-top:16px}.knowledge-link{color:#3979b9;display:inline-block;margin-top:6px;font-size:14px}@media(max-width:680px){.new-form,.metadata-grid{grid-template-columns:1fr;gap:0}.document-heading,.task-heading{align-items:flex-start}.history-panel{gap:10px}.history-form{flex-basis:100%}.history-panel>.el-button{margin-top:0}.workflow{padding:10px}.document-heading h2{font-size:17px}.outline-actions>.el-button,.save-actions>.el-button{width:100%}}
</style>
