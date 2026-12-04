<template>
  <div class="industrial-page">
    <el-result v-if="!can('industrial:process:list')" icon="warning" title="暂无工业工序查看权限" sub-title="请管理员分配工序查看权限后重新登录。" />
    <template v-else>
      <header class="page-heading">
        <div><span class="eyebrow">磷化工 · 工序协同</span><h1>工业工序</h1><p>把工序、摄像头与异常处置关联在一起。</p></div>
        <el-button :loading="loading" @click="loadAll">刷新数据</el-button>
      </header>
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="notice" />
      <div class="summary-grid">
        <div class="summary-card"><span>工序台账</span><strong>{{ processes.length }}</strong><small>{{ processes.filter(p => p.enabled).length }} 个已启用</small></div>
        <div class="summary-card"><span>已绑定摄像头</span><strong>{{ bindings.length }}</strong><small>在线状态以实时监测为准</small></div>
        <div class="summary-card attention"><span>待确认 / 处理中</span><strong>{{ (counts.pending || 0) + (counts.processing || 0) }}</strong><small>全部工序事件</small></div>
        <div class="summary-card"><span>待复核</span><strong>{{ counts.review || 0 }}</strong><small>由其他有权限的人员复核</small></div>
      </div>
      <el-tabs v-model="tab" class="workspace">
        <el-tab-pane label="工序台账" name="processes">
          <div class="toolbar"><el-input v-model="search" placeholder="搜索装置、工序、工位或责任人" clearable class="search" /><el-button v-if="can('industrial:process:edit')" type="primary" @click="openProcess()">新增工序</el-button></div>
          <el-table v-loading="loading" :data="filteredProcesses" empty-text="尚无工序，请先新增装置下的工序与工位。" row-key="id">
            <el-table-column label="工序 / 编码" min-width="180"><template #default="{ row }"><strong>{{ row.name }}</strong><div class="subtext">{{ row.code }}</div></template></el-table-column>
            <el-table-column prop="unit" label="装置" min-width="130" />
            <el-table-column prop="station" label="工位" min-width="120" />
            <el-table-column label="生产路线" min-width="130"><template #default="{ row }">{{ routeLabels[row.route] }}</template></el-table-column>
            <el-table-column prop="owner" label="责任人" width="110" />
            <el-table-column prop="camera_count" label="摄像头" width="90" />
            <el-table-column label="状态" width="90"><template #default="{ row }"><el-tag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? '启用' : '停用' }}</el-tag></template></el-table-column>
            <el-table-column label="操作" min-width="290" fixed="right"><template #default="{ row }">
              <el-button v-if="can('industrial:process:edit')" link type="primary" @click="openProcess(row)">编辑</el-button>
              <el-button link type="primary" @click="showBindings(row)">摄像头</el-button>
              <el-button link type="primary" @click="filterEvents(row.id)">事件</el-button>
              <el-button v-if="can('knowledge:manage')" link type="primary" @click="documentProcess = row">工艺文档</el-button>
            </template></el-table-column>
          </el-table>
        </el-tab-pane>
        <el-tab-pane label="摄像头绑定" name="bindings">
          <div class="toolbar"><div class="binding-filter"><el-select v-model="bindingProcessId" clearable placeholder="全部工序"><el-option v-for="p in processes" :key="p.id" :value="p.id" :label="`${p.unit} / ${p.name} / ${p.station}`" /></el-select><p class="muted">每台摄像头绑定一个工序；工序停用后保留历史关联。</p></div><el-button v-if="can('industrial:process:edit')" type="primary" :loading="cameraLoading" @click="openBinding()">绑定摄像头</el-button></div>
          <el-table :data="filteredBindings" empty-text="尚未绑定摄像头。请先建立工序，再选择已登记设备。">
            <el-table-column label="摄像头" min-width="190"><template #default="{ row }">{{ row.camera_name }}<div class="subtext">{{ row.camera_id }}</div></template></el-table-column>
            <el-table-column prop="unit" label="装置" min-width="120" /><el-table-column prop="process_name" label="工序" min-width="150" /><el-table-column prop="station" label="工位" min-width="120" />
            <el-table-column label="更新时间" min-width="180"><template #default="{ row }">{{ formatTime(row.updated_at) }}</template></el-table-column>
            <el-table-column label="操作" width="100"><template #default="{ row }"><el-button v-if="can('industrial:process:edit')" link type="danger" @click="removeBinding(row)">解绑</el-button></template></el-table-column>
          </el-table>
        </el-tab-pane>
        <el-tab-pane label="事件处置" name="events">
          <div class="toolbar event-toolbar">
            <div class="filters"><el-select v-model="eventFilter.process_id" placeholder="全部工序" clearable @change="reloadEvents"><el-option v-for="p in processes" :key="p.id" :value="p.id" :label="`${p.unit} / ${p.name} / ${p.station}`" /></el-select>
            <el-select v-model="eventFilter.status" placeholder="全部状态" clearable @change="reloadEvents"><el-option v-for="(label, value) in statusLabels" :key="value" :value="value" :label="label" /></el-select></div>
            <div class="buttons" v-if="can('industrial:event:handle')"><el-button @click="openEvent(true)">转入已有告警</el-button><el-button type="primary" @click="openEvent(false)">登记事件</el-button></div>
          </div>
          <el-table v-loading="eventLoading" :data="events" empty-text="暂无符合条件的事件。可登记现场异常，或转入已有视频告警。" row-key="id">
            <el-table-column label="事件" min-width="210"><template #default="{ row }"><el-button link type="primary" @click="showEvent(row.id)">{{ row.title }}</el-button><div class="subtext">#{{ row.id }} · {{ formatTime(row.created_at) }}</div></template></el-table-column>
            <el-table-column label="所属工序（登记时）" min-width="180"><template #default="{ row }">{{ row.process_snapshot.unit }} / {{ row.process_snapshot.name }}<div class="subtext">{{ row.process_snapshot.station }}</div></template></el-table-column>
            <el-table-column label="来源" width="130"><template #default="{ row }">{{ row.source === 'manual' ? '人工登记' : '视频告警转入' }}</template></el-table-column>
            <el-table-column label="等级" width="120"><template #default="{ row }"><el-tag :type="severityTypes[row.severity]">{{ row.source === 'video_alarm' ? '待核实原等级' : severityLabels[row.severity] }}</el-tag></template></el-table-column>
            <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="statusTypes[row.status]">{{ statusLabels[row.status] }}</el-tag></template></el-table-column>
            <el-table-column label="处理人" width="110"><template #default="{ row }">{{ row.assignee_name || '待认领' }}</template></el-table-column>
            <el-table-column width="90" label="操作" fixed="right"><template #default="{ row }"><el-button link type="primary" @click="showEvent(row.id)">详情</el-button></template></el-table-column>
          </el-table>
          <el-pagination v-model:current-page="eventFilter.page" :page-size="20" :total="eventTotal" layout="total, prev, pager, next" @current-change="loadEvents" class="pagination" />
        </el-tab-pane>
      </el-tabs>
    </template>

    <ProcessDocumentDialog v-if="documentProcess && can('industrial:process:list') && can('knowledge:manage')" :process="documentProcess" @close="documentProcess = null" />

    <el-dialog v-model="processDialog" :title="processId ? '编辑工序' : '新增工序'" width="min(720px, 94vw)" :close-on-click-modal="false">
      <el-form ref="processFormRef" :model="processForm" :rules="processRules" label-position="top">
        <div class="form-grid">
          <el-form-item label="工序编码" prop="code"><el-input v-model="processForm.code" maxlength="40" placeholder="如 PA-FILTER-01" /></el-form-item>
          <el-form-item label="工序名称" prop="name"><el-input v-model="processForm.name" maxlength="80" placeholder="填写现场工序名称" /></el-form-item>
          <el-form-item label="所属装置" prop="unit"><el-input v-model="processForm.unit" maxlength="80" /></el-form-item>
          <el-form-item label="工位 / 巡检点" prop="station"><el-input v-model="processForm.station" maxlength="80" /></el-form-item>
          <el-form-item label="生产路线"><el-select v-model="processForm.route"><el-option v-for="(label, value) in routeLabels" :key="value" :value="value" :label="label" /></el-select></el-form-item>
          <el-form-item label="责任人 / 责任岗位" prop="owner"><el-input v-model="processForm.owner" maxlength="80" /></el-form-item>
          <el-form-item label="关联设备"><el-input v-model="processForm.equipment" maxlength="200" placeholder="设备位号或名称" /></el-form-item>
          <el-form-item label="规程编号或名称"><el-input v-model="processForm.sop" maxlength="200" /></el-form-item>
        </div>
        <el-form-item label="备注"><el-input v-model="processForm.notes" type="textarea" :rows="3" maxlength="2000" show-word-limit /></el-form-item>
        <el-form-item label="状态"><el-switch v-model="processForm.enabled" active-text="启用" inactive-text="停用" /></el-form-item>
      </el-form>
      <p v-if="dialogError" class="dialog-error" role="alert">{{ dialogError }}</p>
      <template #footer><el-button @click="processDialog = false">取消</el-button><el-button type="primary" :loading="saving" @click="submitProcess">保存工序</el-button></template>
    </el-dialog>

    <el-dialog v-model="bindingDialog" title="绑定摄像头" width="min(560px, 94vw)" :close-on-click-modal="false">
      <el-form label-position="top"><el-form-item label="所属工序"><el-select v-model="bindingForm.process_id" filterable placeholder="选择已启用工序"><el-option v-for="p in activeProcesses" :key="p.id" :label="`${p.unit} / ${p.name} / ${p.station}`" :value="p.id" /></el-select></el-form-item>
        <el-form-item label="已登记摄像头"><el-select v-model="bindingForm.camera_id" filterable placeholder="选择摄像头"><el-option v-for="c in cameras" :key="c.camera_id" :value="c.camera_id" :disabled="isBoundElsewhere(c.camera_id)" :label="`${c.name}（${c.camera_id}）${isBoundElsewhere(c.camera_id) ? ' · 已绑定其他工序' : ''}`" /></el-select></el-form-item>
      </el-form><p class="muted">本机 / RTSP / 小智用于现有实时监测；video: 开头的设备对应视频管理与历史告警。两类登记不会自动合并。</p>
      <el-alert v-if="cameraNotice" :title="cameraNotice" type="warning" :closable="false" />
      <p v-if="dialogError" class="dialog-error" role="alert">{{ dialogError }}</p>
      <template #footer><el-button @click="bindingDialog = false">取消</el-button><el-button type="primary" :loading="saving" @click="submitBinding">保存绑定</el-button></template>
    </el-dialog>

    <el-dialog v-model="eventDialog" :title="importing ? '转入已有视频告警' : '登记工序事件'" width="min(620px, 94vw)" :close-on-click-modal="false">
      <el-form label-position="top"><el-form-item label="所属工序"><el-select v-model="eventForm.process_id" filterable @change="eventForm.camera_id = ''"><el-option v-for="p in activeProcesses" :key="p.id" :value="p.id" :label="`${p.unit} / ${p.name} / ${p.station}`" /></el-select></el-form-item>
        <template v-if="importing"><el-form-item label="原始告警 ID"><el-input-number v-model="eventForm.alarm_id" :min="1" :precision="0" /></el-form-item><el-alert title="请先将该告警对应的视频管理设备绑定到所选工序。重复转入会返回原有事件。原始告警内容保留，工作流不会解除原系统报警。" type="info" :closable="false" /></template>
        <template v-else>
          <el-form-item label="关联摄像头（可选）"><el-select v-model="eventForm.camera_id" clearable><el-option v-for="b in eventBindings" :key="b.camera_id" :value="b.camera_id" :label="b.camera_name" /></el-select></el-form-item>
          <el-form-item label="事件标题"><el-input v-model="eventForm.title" maxlength="160" /></el-form-item>
          <el-form-item label="事件等级"><el-select v-model="eventForm.severity"><el-option v-for="(label, value) in severityLabels" :key="value" :value="value" :label="label" /></el-select></el-form-item>
          <el-form-item label="现场情况"><el-input v-model="eventForm.description" type="textarea" :rows="4" maxlength="4000" show-word-limit /></el-form-item>
        </template>
      </el-form><p v-if="dialogError" class="dialog-error" role="alert">{{ dialogError }}</p>
      <template #footer><el-button @click="eventDialog = false">取消</el-button><el-button type="primary" :loading="saving" @click="submitEvent">{{ importing ? '转入处置' : '登记事件' }}</el-button></template>
    </el-dialog>

    <el-drawer v-model="detailOpen" title="事件详情与处置记录" size="min(680px, 96vw)">
      <template v-if="detail">
        <div class="detail-title"><el-tag :type="statusTypes[detail.status]">{{ statusLabels[detail.status] }}</el-tag><span>#{{ detail.id }}</span></div>
        <h2>{{ detail.title }}</h2><p class="description">{{ detail.description }}</p>
        <el-descriptions :column="1" border>
          <el-descriptions-item label="登记时工序">{{ detail.process_snapshot.unit }} / {{ detail.process_snapshot.name }} / {{ detail.process_snapshot.station }}</el-descriptions-item>
          <el-descriptions-item label="责任岗位">{{ detail.process_snapshot.owner }}</el-descriptions-item>
          <el-descriptions-item label="关联摄像头">{{ detail.camera_id || '未关联' }}</el-descriptions-item>
          <el-descriptions-item label="处理人">{{ detail.assignee_name || '待认领' }}</el-descriptions-item>
          <el-descriptions-item label="处置结果">{{ detail.resolution || '尚未提交' }}</el-descriptions-item>
        </el-descriptions>
        <el-collapse v-if="detail.source === 'video_alarm'" class="source-record"><el-collapse-item title="原始告警信息（保留原内容与等级）"><pre>{{ JSON.stringify(detail.source_snapshot, null, 2) }}</pre></el-collapse-item></el-collapse>
        <div v-if="availableActions.length" class="action-panel">
          <h3>处理本事件</h3><el-input v-model="actionNote" type="textarea" :rows="3" maxlength="2000" placeholder="填写确认、处置或复核说明（必填）" />
          <div class="buttons"><el-button v-for="action in availableActions" :key="action" :type="action === 'return' ? 'warning' : 'primary'" :loading="saving" @click="submitAction(action)">{{ actionLabels[action] }}</el-button></div>
        </div>
        <p v-else-if="detail.status === 'review'" class="muted">请由处理人以外、具有复核权限的人员完成复核。</p>
        <p v-if="detailError" class="dialog-error" role="alert">{{ detailError }}</p>
        <div class="detail-toolbar"><h3>操作记录</h3><el-button link type="primary" @click="showEvent(detail.id)">刷新详情</el-button></div>
        <el-timeline><el-timeline-item v-for="item in detail.history" :key="item.id" :timestamp="formatTime(item.created_at)"><strong>{{ item.actor_name }} · {{ actionLabels[item.action] || item.action }}</strong><p class="description">{{ item.note }}</p></el-timeline-item></el-timeline>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import useUserStore from '@/store/modules/user'
import * as api from '@/api/industrial'
import { eventActions, formatIndustrialTime } from '@/utils/industrial'

const ProcessDocumentDialog = defineAsyncComponent(() => import('./components/ProcessDocumentDialog.vue'))
const documentProcess = ref(null)

const user = useUserStore()
const can = permission => user.permissions.includes('*:*:*') || user.permissions.includes(permission)
const routeLabels = { undetermined: '待确认', wet_acid: '湿法磷酸', phosphate_fertilizer: '磷铵 / 磷肥', yellow_phosphorus: '黄磷 / 热法磷酸', other: '其他' }
const statusLabels = { pending: '待确认', processing: '处理中', review: '待复核', closed: '已关闭' }
const statusTypes = { pending: 'warning', processing: 'primary', review: 'warning', closed: 'success' }
const severityLabels = { info: '提示', warning: '预警', critical: '紧急' }
const severityTypes = { info: 'info', warning: 'warning', critical: 'danger' }
const actionLabels = { create: '登记事件', claim: '确认并认领', resolve: '提交处置结果', close: '复核关闭', return: '退回处理' }
const formatTime = formatIndustrialTime
const processes = ref([]), bindings = ref([]), events = ref([]), counts = ref({}), eventTotal = ref(0)
const bindingProcessId = ref('')
const tab = ref('processes'), search = ref(''), error = ref(''), loading = ref(false), eventLoading = ref(false), saving = ref(false)
const processDialog = ref(false), bindingDialog = ref(false), eventDialog = ref(false), detailOpen = ref(false)
const dialogError = ref(''), detailError = ref(''), processId = ref(null), processFormRef = ref()
const cameras = ref([]), cameraNotice = ref(''), cameraLoading = ref(false)
const detail = ref(null), actionNote = ref(''), importing = ref(false)
const eventFilter = reactive({ process_id: '', status: '', page: 1 })
const processForm = reactive({})
const bindingForm = reactive({ process_id: null, camera_id: '' })
const eventForm = reactive({ process_id: null, title: '', description: '', severity: 'warning', camera_id: '', alarm_id: 1 })
const processRules = Object.fromEntries(['code', 'name', 'unit', 'station', 'owner'].map(key => [key, [{ required: true, whitespace: true, message: '请填写此项', trigger: 'blur' }]]))
const activeProcesses = computed(() => processes.value.filter(p => p.enabled))
const filteredProcesses = computed(() => processes.value.filter(p => [p.code, p.unit, p.name, p.station, p.owner].join(' ').toLowerCase().includes(search.value.trim().toLowerCase())))
const filteredBindings = computed(() => bindings.value.filter(b => !bindingProcessId.value || b.process_id === bindingProcessId.value))
const eventBindings = computed(() => bindings.value.filter(b => b.process_id === eventForm.process_id))
const availableActions = computed(() => eventActions(detail.value, user.id, user.permissions))
const message = e => typeof e?.response?.data?.detail === 'string' ? e.response.data.detail : e?.message || '请求失败，请重试'

async function loadEvents() {
  eventLoading.value = true
  try {
    const { data } = await api.listEvents({ page: eventFilter.page, page_size: 20, ...(eventFilter.process_id ? { process_id: eventFilter.process_id } : {}), ...(eventFilter.status ? { status: eventFilter.status } : {}) })
    events.value = data.rows; eventTotal.value = data.total; counts.value = data.counts
  } catch (e) { error.value = message(e) } finally { eventLoading.value = false }
}
async function loadAll() {
  if (!can('industrial:process:list')) return
  loading.value = true; error.value = ''
  try {
    const [p, b] = await Promise.all([api.listProcesses(), api.listBindings()])
    processes.value = p.data; bindings.value = b.data
    await loadEvents()
  } catch (e) { error.value = message(e) } finally { loading.value = false }
}
function reloadEvents() { eventFilter.page = 1; loadEvents() }
function filterEvents(id) { eventFilter.process_id = id; tab.value = 'events'; reloadEvents() }
function showBindings(row) { bindingProcessId.value = row.id; tab.value = 'bindings' }
function openProcess(row) {
  processId.value = row?.id || null; dialogError.value = ''
  Object.assign(processForm, { code: '', unit: '', name: '', station: '', equipment: '', owner: '', route: 'undetermined', enabled: true, sop: '', notes: '', version: null })
  if (row) for (const key of Object.keys(processForm)) processForm[key] = key === 'enabled' ? Boolean(row[key]) : row[key]
  processFormRef.value?.clearValidate(); processDialog.value = true
}
async function submitProcess() {
  if (saving.value) return
  if (!await processFormRef.value.validate().catch(() => false)) return
  saving.value = true; dialogError.value = ''
  try { await api.saveProcess(processId.value, { ...processForm }); processDialog.value = false; ElMessage.success('工序已保存'); await loadAll() }
  catch (e) { dialogError.value = message(e) } finally { saving.value = false }
}
async function openBinding() {
  dialogError.value = ''; cameraNotice.value = ''; cameraLoading.value = true
  Object.assign(bindingForm, { process_id: activeProcesses.value.find(p => p.id === bindingProcessId.value)?.id || activeProcesses.value[0]?.id || null, camera_id: '' })
  try { const { data } = await api.listIndustrialCameras(); cameras.value = data.cameras; cameraNotice.value = data.notice; bindingDialog.value = true }
  catch (e) { error.value = message(e) } finally { cameraLoading.value = false }
}
function isBoundElsewhere(cameraId) { return bindings.value.some(b => b.camera_id === cameraId && b.process_id !== bindingForm.process_id) }
async function submitBinding() {
  if (saving.value) return
  if (!bindingForm.process_id || !bindingForm.camera_id) { dialogError.value = '请选择工序和摄像头'; return }
  saving.value = true; dialogError.value = ''
  try { await api.bindCamera(bindingForm.process_id, bindingForm.camera_id); bindingDialog.value = false; ElMessage.success('绑定已保存'); await loadAll() }
  catch (e) { dialogError.value = message(e) } finally { saving.value = false }
}
async function removeBinding(row) {
  try { await ElMessageBox.confirm(`确认解除“${row.camera_name}”与“${row.process_name}”的绑定？历史事件仍保留。`, '解除绑定', { type: 'warning' }) }
  catch { return }
  try { await api.unbindCamera(row.process_id, row.camera_id); await loadAll() } catch (e) { error.value = message(e) }
}
function openEvent(isImport) {
  dialogError.value = ''; importing.value = isImport
  Object.assign(eventForm, { process_id: activeProcesses.value.find(p => p.id === eventFilter.process_id)?.id || activeProcesses.value[0]?.id || null, title: '', description: '', severity: 'warning', camera_id: '', alarm_id: 1 })
  eventDialog.value = true
}
async function submitEvent() {
  if (saving.value) return
  if (!eventForm.process_id || (!importing.value && (!eventForm.title.trim() || !eventForm.description.trim()))) { dialogError.value = '请选择工序并填写完整事件信息'; return }
  saving.value = true; dialogError.value = ''
  try {
    const result = importing.value ? await api.importAlarm({ process_id: eventForm.process_id, alarm_id: eventForm.alarm_id }) : await api.createEvent({ process_id: eventForm.process_id, title: eventForm.title, description: eventForm.description, severity: eventForm.severity, camera_id: eventForm.camera_id || null })
    eventDialog.value = false; tab.value = 'events'; await loadAll(); await showEvent(result.data.id)
  } catch (e) { dialogError.value = message(e) } finally { saving.value = false }
}
async function showEvent(id) {
  detailError.value = ''; actionNote.value = ''
  try { detail.value = (await api.getEvent(id)).data; detailOpen.value = true } catch (e) { error.value = message(e) }
}
async function submitAction(action) {
  if (saving.value) return
  if (!actionNote.value.trim()) { detailError.value = '请填写处理说明'; return }
  saving.value = true; detailError.value = ''
  try { detail.value = (await api.actOnEvent(detail.value.id, { action, version: detail.value.version, note: actionNote.value })).data; actionNote.value = ''; await loadAll() }
  catch (e) { detailError.value = message(e) } finally { saving.value = false }
}
onMounted(loadAll)
</script>

<style scoped>
.industrial-page{padding:28px;background:#f5f7fa;min-height:calc(100vh - 84px);color:#26364b}.page-heading{display:flex;justify-content:space-between;align-items:center;gap:20px;margin-bottom:24px}.eyebrow{font-size:12px;color:#557794;letter-spacing:1px}.page-heading h1{font-size:26px;margin:8px 0 10px;font-weight:600}.page-heading p,.muted{font-size:13px;color:#748196;line-height:1.7;margin:0}.notice{margin-bottom:18px}.summary-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-bottom:24px}.summary-card{background:#fff;border:1px solid #e3e9ef;border-radius:10px;padding:20px;display:flex;flex-direction:column;gap:12px}.summary-card>span{font-size:13px;color:#64758b}.summary-card strong{font-size:30px;font-weight:600;line-height:1}.summary-card small{font-size:12px;color:#8a97a6}.summary-card.attention strong{color:#bd7519}.workspace{background:#fff;border:1px solid #e3e9ef;border-radius:10px;padding:10px 20px 20px}.toolbar{display:flex;justify-content:space-between;align-items:center;gap:16px;margin:14px 0 22px}.search{max-width:360px}.subtext{font-size:12px;color:#8a97a6;margin-top:6px}.binding-filter{display:flex;gap:14px;align-items:center;flex-wrap:wrap}.binding-filter .el-select{width:260px}.filters,.buttons{display:flex;gap:10px;align-items:center}.filters .el-select{width:210px}.pagination{margin-top:22px;justify-content:flex-end}.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:0 20px}.el-select{width:100%}.dialog-error{color:#c43f3f;font-size:13px;line-height:1.7}.detail-title{display:flex;align-items:center;gap:10px;color:#8a97a6}.description{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.8;color:#5b6c80}.action-panel{padding:16px;background:#f4f7fb;border-radius:8px;margin:24px 0}.action-panel .buttons{margin-top:14px;flex-wrap:wrap}.detail-toolbar{display:flex;justify-content:space-between;align-items:center;margin:18px 0}.source-record{margin-top:20px}pre{font-size:12px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:360px;overflow:auto}h2{font-size:21px;line-height:1.6;overflow-wrap:anywhere}h3{font-size:15px;margin:0 0 14px}.el-timeline{padding-left:6px}@media(max-width:1000px){.summary-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.event-toolbar{align-items:flex-start;flex-direction:column}}@media(max-width:600px){.industrial-page{padding:16px 10px}.summary-grid{gap:10px}.summary-card{padding:15px}.workspace{padding:8px 10px 16px}.toolbar{align-items:stretch;flex-direction:column}.form-grid{grid-template-columns:1fr}.filters{flex-direction:column;align-items:stretch;width:100%}.filters .el-select{width:100%}.page-heading h1{font-size:23px}.summary-card small{line-height:1.5}}
</style>
