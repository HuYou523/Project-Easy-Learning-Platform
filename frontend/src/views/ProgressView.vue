<template>
  <div class="progress-page">
    <div class="progress-content">
      <div class="progress-top">
        <div class="circular-progress-wrapper">
          <svg class="circular-progress" viewBox="0 0 200 200">
            <circle
              class="progress-bg"
              cx="100" cy="100" r="85"
              fill="none"
              stroke="#e8e8e8"
              stroke-width="12"
            />
            <circle
              class="progress-bar"
              cx="100" cy="100" r="85"
              fill="none"
              :stroke="progressColor"
              stroke-width="12"
              stroke-linecap="round"
              :stroke-dasharray="circumference"
              :stroke-dashoffset="dashOffset"
              transform="rotate(-90 100 100)"
            />
          </svg>
          <div class="progress-center">
            <span class="progress-number">{{ progressData.progress }}</span>
            <span class="progress-unit">%</span>
          </div>
        </div>

        <div class="status-badge" :class="statusClass">
          <span v-if="progressData.status === 'PENDING'">⏳ 排队中</span>
          <span v-else-if="progressData.status === 'RUNNING'">⚡ 解析中</span>
          <span v-else-if="progressData.status === 'SUCCESS'">✅ 解析完成</span>
          <span v-else-if="progressData.status === 'FAILED'">❌ 解析失败</span>
          <span v-else>🔄 {{ progressData.status }}</span>
        </div>

        <p class="progress-message">{{ progressData.message || '准备开始解析...' }}</p>
        <p v-if="progressData.elapsedSeconds" class="elapsed-time">
          ⏱ 已耗时 {{ formatElapsed(progressData.elapsedSeconds) }}
        </p>
      </div>

      <div class="steps-section">
        <div
          v-for="(step, idx) in steps"
          :key="idx"
          class="step-item"
          :class="{
            active: currentStepIndex >= idx,
            current: currentStepIndex === idx && progressData.status === 'RUNNING',
            done: currentStepIndex > idx || progressData.status === 'SUCCESS',
          }"
        >
          <div class="step-connector" v-if="idx > 0"></div>
          <div class="step-node">
            <div class="step-icon">
              <span v-if="currentStepIndex > idx || progressData.status === 'SUCCESS'">✓</span>
              <span v-else-if="currentStepIndex === idx && progressData.status === 'RUNNING'">
                <span class="pulse-dot"></span>
              </span>
              <span v-else>{{ idx + 1 }}</span>
            </div>
          </div>
          <div class="step-info">
            <span class="step-title">{{ step.title }}</span>
            <span class="step-range">{{ step.range }}</span>
          </div>
        </div>
      </div>

      <el-card class="log-card" shadow="hover">
        <template #header>
          <div class="log-card-header">
            <div class="log-card-title">
              <el-icon><Document /></el-icon>
              <span>实时日志</span>
            </div>
            <el-button text size="small" @click="clearLogs">
              清空
            </el-button>
          </div>
        </template>
        <div class="log-body" ref="terminalRef">
          <div v-if="logs.length === 0" class="log-empty">等待日志输出...</div>
          <div
            v-for="(log, idx) in logs"
            :key="idx"
            class="log-line"
            :class="log.type"
          >
            <span class="log-time">{{ log.time }}</span>
            <span class="log-tag">{{ logTagLabel(log.type) }}</span>
            <span class="log-text">{{ log.text }}</span>
          </div>
        </div>
      </el-card>

      <div v-if="progressData.status === 'SUCCESS'" class="result-section success">
        <div class="result-icon">🎉</div>
        <h3>解析完成</h3>
        <p>文档已成功生成，可以开始沉浸式学习了</p>
        <el-button type="primary" size="large" @click="goToDocs">
          🚀 进入学习舱
        </el-button>
      </div>

      <div v-if="progressData.status === 'FAILED'" class="result-section failed">
        <div class="result-icon">⚠️</div>
        <h3>解析失败</h3>
        <p>{{ progressData.error || '未知错误，请重试或联系管理员' }}</p>
        <div class="failed-actions">
          <el-button @click="goHome">返回首页</el-button>
          <el-button type="primary" @click="retryConnect">重新连接</el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { Document } from '@element-plus/icons-vue'
import { queryProgress } from '../api/project'

const router = useRouter()
const route = useRoute()
const projectId = computed(() => route.params.projectId)

const progressData = reactive({
  status: 'PENDING',
  progress: 0,
  message: '准备开始解析...',
  error: null,
  elapsedSeconds: 0,
})

const logs = ref([])
const terminalRef = ref(null)
let eventSource = null
let reconnectAttempts = 0
const MAX_RECONNECT_ATTEMPTS = 5
const BASE_RECONNECT_DELAY = 1000
let reconnectTimer = null

const steps = [
  { title: '语义切片', range: '0-20%', min: 0, max: 20 },
  { title: '知识提炼', range: '20-60%', min: 20, max: 60 },
  { title: '结构化分析', range: '60-80%', min: 60, max: 80 },
  { title: '文档生成', range: '80-100%', min: 80, max: 100 },
]

const currentStepIndex = computed(() => {
  const p = progressData.progress
  for (let i = steps.length - 1; i >= 0; i--) {
    if (p >= steps[i].min) return i
  }
  return 0
})

const circumference = 2 * Math.PI * 85

const dashOffset = computed(() => {
  const pct = Math.min(Math.max(progressData.progress, 0), 100) / 100
  return circumference * (1 - pct)
})

const progressColor = computed(() => {
  if (progressData.status === 'SUCCESS') return '#67c23a'
  if (progressData.status === 'FAILED') return '#f56c6c'
  return '#409eff'
})

const statusClass = computed(() => {
  return {
    pending: progressData.status === 'PENDING',
    running: progressData.status === 'RUNNING',
    success: progressData.status === 'SUCCESS',
    failed: progressData.status === 'FAILED',
  }
})

function formatElapsed(seconds) {
  if (!seconds) return '-'
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return mins > 0 ? `${mins} 分 ${secs} 秒` : `${secs} 秒`
}

function logTagLabel(type) {
  const map = {
    info: 'INFO',
    progress: 'PROC',
    success: ' OK ',
    error: 'FAIL',
    warning: 'WARN',
    system: 'SYS ',
  }
  return map[type] || 'LOG '
}

function addLog(text, type = 'info') {
  const lastLog = logs.value.length > 0 ? logs.value[logs.value.length - 1] : null
  if (lastLog && lastLog.text === text && lastLog.type === type) {
    return
  }
  const now = new Date()
  const time = [now.getHours(), now.getMinutes(), now.getSeconds()]
    .map(n => String(n).padStart(2, '0'))
    .join(':')
  logs.value.push({ time, text, type })
  if (logs.value.length > 500) {
    logs.value = logs.value.slice(-300)
  }
}

watch(logs, () => {
  nextTick(() => {
    if (terminalRef.value) {
      terminalRef.value.scrollTop = terminalRef.value.scrollHeight
    }
  })
}, { deep: true })

function clearLogs() {
  logs.value = []
}

function closeEventSource() {
  if (eventSource) {
    eventSource.close()
    eventSource = null
    addLog('SSE 连接已关闭', 'system')
  }
}

function clearReconnectTimer() {
  if (reconnectTimer) {
    clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
}

function isTerminalStatus(status) {
  return status === 'SUCCESS' || status === 'FAILED'
}

function applyProgressData(data) {
  if (data.progress !== undefined && data.progress !== null) {
    progressData.progress = data.progress
  }
  if (data.status) {
    progressData.status = data.status
  }
  if (data.message) {
    progressData.message = data.message
    addLog(data.message, 'progress')
  }
  if (data.error) {
    progressData.error = data.error
    addLog(`错误: ${data.error}`, 'error')
  }
  if (data.elapsedSeconds !== undefined && data.elapsedSeconds !== null) {
    progressData.elapsedSeconds = data.elapsedSeconds
  }
}

function connectSSE() {
  closeEventSource()
  clearReconnectTimer()

  const sseUrl = `/api/v1/projects/${projectId.value}/progress/stream`

  addLog(`正在建立 SSE 连接（Java 端代理模式）...`, 'system')

  eventSource = new EventSource(sseUrl)

  eventSource.addEventListener('progress', (e) => {
    try {
      const data = JSON.parse(e.data)
      applyProgressData(data)

      if (isTerminalStatus(data.status)) {
        if (data.status === 'SUCCESS') {
          progressData.progress = 100
          addLog('✅ 解析完成！文档已成功生成', 'success')
        } else if (data.status === 'FAILED') {
          addLog(`❌ 解析失败: ${data.error || data.message || '未知错误'}`, 'error')
        }
        closeEventSource()
        reconnectAttempts = 0
      }
    } catch (err) {
      addLog(`SSE 数据解析异常: ${err.message}`, 'warning')
    }
  })

  eventSource.onerror = (event) => {
    const readyState = eventSource ? eventSource.readyState : 0

    if (isTerminalStatus(progressData.status)) {
      closeEventSource()
      return
    }

    closeEventSource()

    if (readyState === EventSource.CLOSED || event.status === 401 || event.status === 404) {
      addLog(`SSE 连接关闭，确认最终状态...`, 'system')
      fetchProgress().then(() => {
        if (!isTerminalStatus(progressData.status)) {
          startPolling()
        }
      })
      return
    }

    if (reconnectAttempts < MAX_RECONNECT_ATTEMPTS) {
      reconnectAttempts++
      const delay = BASE_RECONNECT_DELAY * Math.pow(2, reconnectAttempts - 1)
      addLog(`SSE 连接中断，${(delay / 1000).toFixed(1)}s 后第 ${reconnectAttempts} 次重连...`, 'warning')

      reconnectTimer = setTimeout(() => {
        connectSSE()
      }, delay)
    } else {
      addLog(`SSE 重连已达上限 (${MAX_RECONNECT_ATTEMPTS} 次)，切换到轮询模式`, 'warning')
      startPolling()
    }
  }

  eventSource.addEventListener('end', () => {
    if (!isTerminalStatus(progressData.status)) {
      addLog('SSE 流正常结束，确认最终状态...', 'system')
      fetchProgress()
    }
    closeEventSource()
  })

  addLog('SSE 连接已建立', 'system')
  reconnectAttempts = 0
}

let pollTimer = null

function startPolling() {
  stopPolling()
  closeEventSource()
  clearReconnectTimer()
  addLog('已切换到轮询模式 (3s 间隔)', 'system')
  fetchProgress()
  pollTimer = setInterval(fetchProgress, 3000)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

async function fetchProgress() {
  try {
    const data = await queryProgress(projectId.value)
    applyProgressData(data)

    if (progressData.status === 'SUCCESS') {
      stopPolling()
      progressData.progress = 100
      addLog('✅ 解析完成！', 'success')
    } else if (progressData.status === 'FAILED') {
      stopPolling()
      addLog(`❌ 解析失败: ${progressData.error || '未知错误'}`, 'error')
    } else if (progressData.progress >= 100) {
      stopPolling()
      progressData.status = 'SUCCESS'
      addLog('✅ 解析完成！', 'success')
    }
  } catch (err) {
    addLog(`进度查询失败: ${err.message}`, 'error')
  }
}

function goToDocs() {
  router.push({ name: 'Workspace', params: { projectId: projectId.value } })
}

function goHome() {
  router.push({ name: 'ProjectList' })
}

function retryConnect() {
  stopPolling()
  closeEventSource()
  clearReconnectTimer()
  progressData.status = 'PENDING'
  progressData.progress = 0
  progressData.error = null
  progressData.message = '准备重新连接...'
  reconnectAttempts = 0
  connectSSE()
}

onMounted(() => {
  addLog(`项目 ID: ${projectId.value}`, 'system')
  connectSSE()
})

onUnmounted(() => {
  closeEventSource()
  stopPolling()
  clearReconnectTimer()
})
</script>

<style scoped>
.progress-page {
  min-height: calc(100vh - 56px);
  background: linear-gradient(135deg, #f5f7fa 0%, #e4e9f2 100%);
  padding: 40px 24px;
}

.progress-content {
  max-width: 720px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.progress-top {
  background: #fff;
  border-radius: 16px;
  padding: 40px 32px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
}

.circular-progress-wrapper {
  position: relative;
  width: 180px;
  height: 180px;
}

.circular-progress {
  width: 100%;
  height: 100%;
}

.progress-bg {
  transition: stroke 0.3s;
}

.progress-bar {
  transition: stroke-dashoffset 0.6s ease, stroke 0.3s;
}

.progress-center {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  display: flex;
  align-items: baseline;
  gap: 2px;
}

.progress-number {
  font-size: 42px;
  font-weight: 700;
  color: #303133;
  line-height: 1;
}

.progress-unit {
  font-size: 18px;
  color: #909399;
  font-weight: 500;
}

.status-badge {
  display: inline-flex;
  align-items: center;
  padding: 6px 20px;
  border-radius: 20px;
  font-size: 14px;
  font-weight: 600;
}

.status-badge.pending {
  background: #f0f2f5;
  color: #909399;
}

.status-badge.running {
  background: #fdf6ec;
  color: #e6a23c;
  animation: pulse-bg 2s ease-in-out infinite;
}

.status-badge.success {
  background: #f0f9eb;
  color: #67c23a;
}

.status-badge.failed {
  background: #fef0f0;
  color: #f56c6c;
}

@keyframes pulse-bg {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.7; }
}

.progress-message {
  margin: 0;
  color: #606266;
  font-size: 14px;
  text-align: center;
}

.elapsed-time {
  margin: 0;
  color: #909399;
  font-size: 13px;
}

.steps-section {
  background: #fff;
  border-radius: 16px;
  padding: 28px 32px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
  display: flex;
  justify-content: space-between;
  position: relative;
}

.step-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  position: relative;
  flex: 1;
}

.step-connector {
  position: absolute;
  top: 16px;
  right: 50%;
  width: 100%;
  height: 2px;
  background: #e8e8e8;
  z-index: 0;
}

.step-item.done .step-connector {
  background: #67c23a;
}

.step-item.active .step-connector {
  background: linear-gradient(90deg, #67c23a, #409eff);
}

.step-node {
  position: relative;
  z-index: 1;
}

.step-icon {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
  font-weight: 600;
  background: #f0f2f5;
  color: #c0c4cc;
  transition: all 0.3s;
}

.step-item.active .step-icon {
  background: #ecf5ff;
  color: #409eff;
  border: 2px solid #409eff;
}

.step-item.current .step-icon {
  background: #409eff;
  color: #fff;
  border: 2px solid #409eff;
  box-shadow: 0 0 0 4px rgba(64, 158, 255, 0.2);
}

.step-item.done .step-icon {
  background: #67c23a;
  color: #fff;
}

.pulse-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #fff;
  animation: pulse 1.2s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { transform: scale(1); opacity: 1; }
  50% { transform: scale(1.5); opacity: 0.6; }
}

.step-info {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}

.step-title {
  font-size: 13px;
  font-weight: 600;
  color: #909399;
}

.step-item.active .step-title,
.step-item.done .step-title {
  color: #303133;
}

.step-range {
  font-size: 11px;
  color: #c0c4cc;
}

.log-card {
  border-radius: 12px;
  overflow: hidden;
}

.log-card :deep(.el-card__header) {
  padding: 0;
  border-bottom: 1px solid #f0f0f0;
}

.log-card :deep(.el-card__body) {
  padding: 0;
}

.log-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 20px;
}

.log-card-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: #303133;
}

.log-card-title .el-icon {
  color: #909399;
  font-size: 16px;
}

.log-body {
  padding: 16px 20px;
  height: 400px;
  overflow-y: auto;
  font-family: 'Cascadia Code', 'Fira Code', 'Consolas', 'Menlo', monospace;
  font-size: 12.5px;
  line-height: 2;
  background: #fafbfc;
}

.log-body::-webkit-scrollbar {
  width: 6px;
}

.log-body::-webkit-scrollbar-track {
  background: transparent;
}

.log-body::-webkit-scrollbar-thumb {
  background: #d0d0d0;
  border-radius: 3px;
}

.log-body::-webkit-scrollbar-thumb:hover {
  background: #b0b0b0;
}

.log-empty {
  color: #c0c4cc;
  font-style: italic;
  text-align: center;
  padding: 40px 0;
}

.log-line {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 1px 0;
  border-radius: 3px;
  transition: background 0.15s;
}

.log-line:hover {
  background: rgba(0, 0, 0, 0.02);
}

.log-time {
  color: #b0b0b0;
  flex-shrink: 0;
  font-size: 11px;
  min-width: 60px;
}

.log-tag {
  flex-shrink: 0;
  font-size: 10px;
  font-weight: 700;
  padding: 0 4px;
  border-radius: 3px;
  line-height: 2;
  min-width: 40px;
  text-align: center;
}

.log-line.info .log-tag {
  background: #ecf5ff;
  color: #409eff;
}

.log-line.progress .log-tag {
  background: #fdf6ec;
  color: #e6a23c;
}

.log-line.success .log-tag {
  background: #f0f9eb;
  color: #67c23a;
}

.log-line.error .log-tag {
  background: #fef0f0;
  color: #f56c6c;
}

.log-line.warning .log-tag {
  background: #fdf6ec;
  color: #e6a23c;
}

.log-line.system .log-tag {
  background: #f4f4f5;
  color: #909399;
}

.log-text {
  color: #333;
  word-break: break-all;
}

.log-line.progress .log-text {
  color: #8b6914;
}

.log-line.success .log-text {
  color: #529b2e;
}

.log-line.error .log-text {
  color: #c45656;
}

.log-line.warning .log-text {
  color: #b88230;
}

.log-line.system .log-text {
  color: #909399;
}

.result-section {
  background: #fff;
  border-radius: 16px;
  padding: 40px 32px;
  text-align: center;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
}

.result-icon {
  font-size: 48px;
  margin-bottom: 16px;
}

.result-section h3 {
  margin: 0 0 8px;
  font-size: 22px;
  font-weight: 700;
}

.result-section.success h3 {
  color: #67c23a;
}

.result-section.failed h3 {
  color: #f56c6c;
}

.result-section p {
  color: #606266;
  margin: 0 0 24px;
  font-size: 14px;
}

.failed-actions {
  display: flex;
  gap: 12px;
  justify-content: center;
}
</style>
