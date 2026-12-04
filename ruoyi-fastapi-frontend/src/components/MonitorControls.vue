<template>
  <div class="monitor-controls" aria-label="监测运行管理">
    <span class="monitor-status" role="status">{{ statusText }}</span>
    <el-button v-if="!stopped" :disabled="!ready || busy || !canStart" @click="togglePreview">{{ previewPaused ? '恢复预览' : '暂离预览' }}</el-button>
    <el-button v-if="stopped" type="primary" :loading="busy" :disabled="!canStart" @click="start(true)">开始监测</el-button>
    <el-button v-else type="danger" plain :loading="busy" :disabled="!ready" @click="closeAll">关闭全部</el-button>
    <el-button v-if="error" text @click="refresh">重试连接</el-button>
    <el-button v-if="stopped && warnings.length" :loading="busy" @click="closeAll">重试关闭</el-button>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import request from '@/utils/request'

const props = defineProps({ cameraId: { type: String, default: '' }, canStart: Boolean, backgroundMonitor: { type: Boolean, default: true } })
const emit = defineEmits(['state-change'])
const ready = ref(false), stopped = ref(false), previewPaused = ref(false), busy = ref(false), error = ref('')
const warnings = ref([])
let disposed = false
const statusText = computed(() => error.value || warnings.value.join('；') || (!ready.value ? '正在读取监测状态…' : stopped.value
  ? '全部摄像头已关闭' : previewPaused.value ? '已暂离预览 · 后台继续监测' : '离开页面后，后台继续监测'))
function publish() { emit('state-change', { ready: ready.value, stopped: stopped.value, previewPaused: previewPaused.value }) }
function reportWarnings(data) {
  if (data.warnings?.length) ElMessage.warning(data.warnings.join('；'))
}
async function refresh() {
  try {
    const data = await request({ url: '/video/monitor/status', silent: true })
    if (disposed) return
    stopped.value = data.stopped
    warnings.value = data.warnings || []
    ready.value = true
    error.value = ''
    publish()
    if (!stopped.value && props.backgroundMonitor) await start(false)
  } catch { if (!disposed) error.value = '无法读取监测状态，请重试' }
}
async function start(resume = false) {
  if (busy.value || !props.canStart || !props.cameraId || (stopped.value && !resume)) return
  busy.value = true
  const requestedCamera = props.cameraId
  try {
    const data = await request({ url: '/video/monitor/start', method: 'post',
      data: { camera_id: props.cameraId, resume, ...(!props.backgroundMonitor ? { background: false } : {}) }, timeout: 45000, silent: true })
    if (disposed) return
    stopped.value = data.stopped
    ready.value = true
    previewPaused.value = false
    warnings.value = []
    error.value = ''
    publish()
    reportWarnings(data)
  } catch { if (!disposed) { error.value = '后台监测启动失败，请重试'; ElMessage.warning(error.value) } }
  finally {
    busy.value = false
    if (!disposed && !stopped.value && requestedCamera !== props.cameraId) void start(false)
  }
}
async function closeAll() {
  if (busy.value) return
  busy.value = true
  previewPaused.value = true
  publish()
  try {
    const data = await request({ url: '/video/monitor/stop-all', method: 'post', timeout: 45000, silent: true })
    if (disposed) return
    stopped.value = data.stopped
    warnings.value = data.warnings || []
    error.value = ''
    publish()
    reportWarnings(data)
    if (!data.warnings?.length) ElMessage.success('全部摄像头已关闭')
  } catch {
    if (!disposed) { error.value = '未确认全部关闭，请重试'; ElMessage.warning(error.value) }
  } finally { busy.value = false }
}
function togglePreview() { previewPaused.value = !previewPaused.value; publish() }
watch(() => [props.cameraId, props.canStart], () => { if (ready.value && !stopped.value && props.backgroundMonitor) void start(false) })
function visibilityChanged() { if (!document.hidden) void refresh() }
onMounted(() => {
  void refresh()
  if (typeof document !== 'undefined') document.addEventListener('visibilitychange', visibilityChanged)
})
onBeforeUnmount(() => {
  disposed = true
  if (typeof document !== 'undefined') document.removeEventListener('visibilitychange', visibilityChanged)
})
</script>

<style scoped>
.monitor-controls { display:flex;align-items:center;flex-wrap:wrap;gap:8px; }
.monitor-controls .el-button + .el-button { margin-left:0; }
.monitor-status { font-size:12px;color:var(--el-text-color-secondary);line-height:1.6; }
</style>
