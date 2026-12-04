<template>
  <div class="app-container camera-page">
    <header class="page-heading">
      <div><h2>摄像头列表</h2><p>为每个摄像头配置应用场景和一种或多种算法，同时监测并显示各自指标。</p></div>
      <div class="page-actions">
        <el-button type="primary" :disabled="loading || Boolean(saving)" @click="detectDevices = true">检测设备</el-button>
        <el-button :loading="loading" :disabled="Boolean(saving)" @click="load()">刷新列表</el-button>
      </div>
    </header>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <el-alert v-if="cameraStore.deviceError" :title="cameraStore.deviceError" type="warning" show-icon :closable="false" />
    <el-dialog v-model="detectDevices" title="检测小智设备" width="min(720px, calc(100vw - 24px))" top="8vh" destroy-on-close :close-on-click-modal="false">
      <p class="detection-hint">连接小智 USB 设备后进行检测。检测成功后会更新下方列表，可继续配置应用场景和分析算法。</p>
      <XiaozhiWorkspace v-if="detectDevices" detect-devices @detected="deviceDetected" @close="detectDevices = false" />
    </el-dialog>
    <el-card v-loading="loading">
      <el-table :data="cameraStore.cameraCatalog" row-key="camera_id" style="width:100%">
        <el-table-column label="摄像头" min-width="175">
          <template #default="{ row }"><strong>{{ row.name }}</strong><small>{{ row.camera_id }}</small></template>
        </el-table-column>
        <el-table-column label="来源 / 状态" min-width="135">
          <template #default="{ row }">
            <div>{{ sourceLabels[row.source] }}</div>
            <el-tag :type="row.configured === false ? 'warning' : row.online === false ? 'info' : 'success'" size="small">
              {{ row.source === 'xiaozhi' ? (row.online ? '在线' : '未出图') : row.detail }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="应用场景" min-width="200">
          <template #default="{ row }">
            <el-select v-if="drafts[row.camera_id]" v-model="drafts[row.camera_id].scene" filterable allow-create default-first-option placeholder="选择或输入场景" style="width:100%" :disabled="saving === row.camera_id">
              <el-option v-for="scene in sceneOptions" :key="scene" :label="scene" :value="scene" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column label="分析算法（可多选）" min-width="280">
          <template #default="{ row }">
            <el-select v-if="drafts[row.camera_id]" v-model="drafts[row.camera_id].algorithm_ids" multiple style="width:100%" :disabled="saving === row.camera_id">
              <el-option v-for="algorithm in selectableAlgorithms" :key="algorithm.id" :label="algorithm.name" :value="algorithm.id" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column label="检测线框" width="120">
          <template #default="{ row }">
            <el-switch v-if="drafts[row.camera_id]" v-model="drafts[row.camera_id].show_overlay" :disabled="!drafts[row.camera_id].algorithm_ids.includes('fatigue') || saving === row.camera_id" active-text="显示" />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" size="small" :loading="saving === row.camera_id" :disabled="loading || Boolean(saving)" @click="save(row)">保存</el-button>
            <el-button size="small" :disabled="Boolean(saving)" @click="monitor(row)">监测</el-button>
          </template>
        </el-table-column>
      </el-table>
      <p class="hint">修改后点击“保存”生效。“监测”使用已保存配置。疲劳检测线框默认隐藏，关闭线框不影响算法计算。</p>
      <router-link to="/algorithms">查看所有算法及输出指标 →</router-link>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import useCameraStore from '@/store/modules/camera'
import XiaozhiWorkspace from '@/views/xiaozhi/index.vue'

const cameraStore = useCameraStore()
const router = useRouter()
const loading = ref(false)
const saving = ref('')
const error = ref('')
const detectDevices = ref(false)
const drafts = reactive({})
let disposed = false
const sourceLabels = { local: '本地摄像头', rtsp: 'RTSP 网络摄像头', xiaozhi: '小智 Watcher' }
const selectableAlgorithms = computed(() => cameraStore.algorithms.filter(a => a.selectable))
const sceneOptions = computed(() => [...new Set(selectableAlgorithms.value.flatMap(a => a.scenes))])

async function load(preserveDrafts = false) {
  loading.value = true
  error.value = ''
  try {
    await Promise.all([cameraStore.loadXiaozhiDevices(true), cameraStore.loadAlgorithms()])
    if (disposed) return false
    for (const camera of cameraStore.cameraCatalog) {
      if (preserveDrafts && drafts[camera.camera_id]) continue
      drafts[camera.camera_id] = {
        ...camera.analysis,
        algorithm_ids: [...(camera.analysis.algorithm_ids || [camera.analysis.algorithm_id || 'vibration'])]
      }
    }
    return true
  } catch {
    if (!disposed) error.value = '摄像头或算法列表读取失败，请点击刷新重试。'
    return false
  }
  finally { loading.value = false }
}
async function deviceDetected(deviceId) {
  const loaded = await load(true)
  if (disposed || !detectDevices.value) return
  if (!loaded || !cameraStore.cameraCatalog.some(camera => camera.camera_id === `xiaozhi:${deviceId}`)) {
    ElMessage.warning(cameraStore.deviceError || '检测已完成，设备列表尚未更新，请稍后刷新列表。')
    return
  }
  detectDevices.value = false
  ElMessage.success('设备检测成功，已更新设备列表，可继续配置场景与算法')
}
async function save(camera) {
  const config = drafts[camera.camera_id]
  if (!config?.algorithm_ids?.length) {
    ElMessage.warning('请至少选择一种分析算法')
    return
  }
  if (!config?.scene?.trim() || config.scene.trim().length > 80) {
    ElMessage.warning('应用场景须为 1–80 个字符')
    return
  }
  saving.value = camera.camera_id
  try {
    const saved = await cameraStore.configureCamera(camera.camera_id, { ...config, scene: config.scene.trim() })
    drafts[camera.camera_id] = { ...saved }
    ElMessage.success('场景与算法已保存')
  } catch { ElMessage.error('配置保存失败，原配置已保留，请重试。') }
  finally { saving.value = '' }
}
function monitor(camera) {
  cameraStore.selectCamera(camera.camera_id)
  router.push('/camera/live')
}
onMounted(() => load())
onBeforeUnmount(() => { disposed = true })
</script>

<style scoped>
.page-heading { display:flex; justify-content:space-between; align-items:center; gap:20px; margin-bottom:22px; }
.page-actions { display:flex; flex-wrap:wrap; gap:12px; }
.page-actions .el-button + .el-button { margin-left:0; }
.detection-hint { margin:0 0 14px; line-height:1.6; }
h2 { margin:0 0 10px; color:#253b53; }
p, small { color:#718197; }
small { display:block; font-size:12px; overflow-wrap:anywhere; }
.el-alert { margin-bottom:16px; }
.hint { margin-top:22px; line-height:1.7; }
a { color:#287baf; }
@media (max-width:700px) { .page-heading { align-items:flex-start; flex-direction:column; } }
</style>
