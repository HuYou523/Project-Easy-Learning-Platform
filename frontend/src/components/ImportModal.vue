<template>
  <el-dialog
    :model-value="visible"
    @update:model-value="$emit('update:visible', $event)"
    title="导入新项目"
    width="560px"
    :close-on-click-modal="!uploading"
    destroy-on-close
  >
    <el-tabs v-model="activeTab" class="import-tabs">
      <el-tab-pane label="本地上传" name="local">
        <el-upload
          ref="uploadRef"
          class="upload-area"
          drag
          :auto-upload="false"
          :limit="1"
          accept=".zip"
          :on-change="handleFileChange"
          :on-exceed="handleExceed"
        >
          <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
          <div class="el-upload__text">拖拽 ZIP 文件到此处，或 <em>点击上传</em></div>
          <template #tip>
            <div class="el-upload__tip">仅支持 .zip 文件，最大 50MB</div>
          </template>
        </el-upload>
      </el-tab-pane>

      <el-tab-pane label="GitHub 导入" name="github">
        <el-input
          v-model="githubUrl"
          placeholder="输入 GitHub 仓库地址，如 https://github.com/user/repo"
          size="large"
          clearable
        >
          <template #prefix>
            <el-icon><Link /></el-icon>
          </template>
        </el-input>
        <p class="github-hint">支持公开仓库的 HTTPS 地址</p>
      </el-tab-pane>
    </el-tabs>

    <el-collapse v-model="advancedOpen" class="advanced-collapse">
      <el-collapse-item title="高级选项" name="advanced">
        <div class="advanced-content">
          <label class="option-label">执行模式 (action)</label>
          <el-radio-group v-model="action" class="action-radios">
            <el-radio value="new">
              <span class="radio-title">全新执行</span>
              <span class="radio-desc">从头开始完整分析</span>
            </el-radio>
            <el-radio value="force">
              <span class="radio-title">强制重跑</span>
              <span class="radio-desc">忽略所有缓存，重新执行</span>
            </el-radio>
            <el-radio value="resume">
              <span class="radio-title">断点续传</span>
              <span class="radio-desc">从上次中断处继续</span>
            </el-radio>
          </el-radio-group>
        </div>
      </el-collapse-item>
    </el-collapse>

    <el-button
      type="primary"
      size="large"
      class="submit-btn"
      :loading="uploading"
      :disabled="!canSubmit"
      @click="handleSubmit"
    >
      {{ uploading ? '上传中...' : '开始解析' }}
    </el-button>

    <el-dialog
      v-model="duplicateDialogVisible"
      title="检测到重复项目"
      width="480px"
      append-to-body
      :close-on-click-modal="false"
      :close-on-press-escape="false"
    >
      <div class="duplicate-content">
        <el-alert
          v-if="duplicateInfo.historyStatus === 'SUCCESS'"
          type="success"
          :closable="false"
          show-icon
        >
          <template #title>该代码已存在完整文档</template>
          <template #default>
            项目「{{ duplicateInfo.projectName }}」已成功生成学习文档。
          </template>
        </el-alert>
        <el-alert
          v-else-if="duplicateInfo.historyStatus === 'FAILED'"
          type="warning"
          :closable="false"
          show-icon
        >
          <template #title>该项目上次解析中断/失败</template>
          <template #default>
            项目「{{ duplicateInfo.projectName }}」上次解析未完成，可以从中断处继续。
          </template>
        </el-alert>
        <el-alert v-else type="info" :closable="false" show-icon>
          <template #title>该项目已存在</template>
          <template #default>项目「{{ duplicateInfo.projectName }}」已有记录，请选择操作。</template>
        </el-alert>
      </div>

      <template #footer>
        <div class="duplicate-footer">
          <template v-if="duplicateInfo.historyStatus === 'SUCCESS'">
            <el-button @click="goToDocs">直接查看文档</el-button>
            <el-button type="primary" @click="handleForceResubmit('resume')">从断点处继续</el-button>
            <el-button type="danger" @click="handleForceResubmit('force')">强制重新解析</el-button>
          </template>
          <template v-else-if="duplicateInfo.historyStatus === 'FAILED'">
            <el-button type="primary" @click="handleForceResubmit('resume')">从中断处继续</el-button>
            <el-button @click="handleForceResubmit('force')">强制重新开始</el-button>
          </template>
          <template v-else>
            <el-button @click="duplicateDialogVisible = false">取消</el-button>
            <el-button type="primary" @click="handleForceResubmit('force')">强制重新解析</el-button>
          </template>
        </div>
      </template>
    </el-dialog>
  </el-dialog>
</template>

<script setup>
import { ref, reactive, computed } from 'vue'
import { useRouter } from 'vue-router'
import { UploadFilled, Link } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { uploadZip, importFromGitHub } from '../api/project'

const props = defineProps({
  visible: Boolean,
})
const emit = defineEmits(['update:visible', 'success'])

const router = useRouter()
const activeTab = ref('local')
const selectedFile = ref(null)
const githubUrl = ref('')
const uploading = ref(false)
const action = ref('new')
const advancedOpen = ref([])
const duplicateDialogVisible = ref(false)

const duplicateInfo = reactive({
  projectId: null,
  projectName: '',
  historyStatus: '',
})

const canSubmit = computed(() => {
  if (uploading.value) return false
  return activeTab.value === 'local' ? !!selectedFile.value : !!githubUrl.value.trim()
})

function handleFileChange(file) {
  selectedFile.value = file.raw
}

function handleExceed() {
  ElMessage.warning('只能上传一个文件，请先移除已选文件')
}

async function handleSubmit() {
  uploading.value = true
  try {
    const result = activeTab.value === 'local'
      ? await uploadZip(selectedFile.value, action.value)
      : await importFromGitHub(githubUrl.value.trim(), action.value)

    if (result.isDuplicate) {
      duplicateInfo.projectId = result.projectId
      duplicateInfo.projectName = result.projectName || '未知项目'
      duplicateInfo.historyStatus = result.historyStatus || 'UNKNOWN'
      duplicateDialogVisible.value = true
      return
    }
    emit('success', result.projectId)
  } catch (err) {
    ElMessage.error(err.message || '上传失败，请重试')
  } finally {
    uploading.value = false
  }
}

async function handleForceResubmit(forceAction) {
  duplicateDialogVisible.value = false
  uploading.value = true
  try {
    const result = activeTab.value === 'local'
      ? await uploadZip(selectedFile.value, forceAction)
      : await importFromGitHub(githubUrl.value.trim(), forceAction)
    emit('success', result.projectId)
  } catch (err) {
    ElMessage.error(err.message || '操作失败，请重试')
  } finally {
    uploading.value = false
  }
}

function goToDocs() {
  duplicateDialogVisible.value = false
  emit('update:visible', false)
  router.push({ name: 'Workspace', params: { projectId: duplicateInfo.projectId } })
}
</script>

<style scoped>
.import-tabs {
  margin-bottom: 16px;
}

.upload-area {
  width: 100%;
}

.github-hint {
  margin: 8px 0 0;
  color: #909399;
  font-size: 12px;
}

.advanced-collapse {
  margin-bottom: 16px;
  border: none;
}

.advanced-collapse :deep(.el-collapse-item__header) {
  background: transparent;
  font-size: 13px;
  color: #909399;
  height: 36px;
  line-height: 36px;
  border: none;
  padding: 0;
}

.advanced-collapse :deep(.el-collapse-item__wrap) {
  border: none;
  background: #fafafa;
  border-radius: 8px;
  padding: 0;
}

.advanced-collapse :deep(.el-collapse-item__content) {
  padding: 16px;
}

.advanced-content {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.option-label {
  font-size: 13px;
  font-weight: 600;
  color: #606266;
}

.action-radios {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.action-radios :deep(.el-radio) {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  height: auto;
}

.radio-title {
  display: block;
  font-weight: 500;
  color: #303133;
}

.radio-desc {
  display: block;
  font-size: 12px;
  color: #909399;
  margin-top: 2px;
}

.submit-btn {
  width: 100%;
}

.duplicate-content {
  margin-bottom: 16px;
}

.duplicate-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}
</style>
