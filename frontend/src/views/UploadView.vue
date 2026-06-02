<template>
  <div class="upload-container">
    <el-card class="upload-card" shadow="hover">
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <h2>项目学习助手</h2>
            <p>上传代码项目，AI 自动生成学习文档</p>
          </div>
          <el-button text @click="goBack">
            <el-icon><ArrowLeft /></el-icon>
            返回项目列表
          </el-button>
        </div>
      </template>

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
        <el-icon class="el-icon--upload"><upload-filled /></el-icon>
        <div class="el-upload__text">拖拽 ZIP 文件到此处，或 <em>点击上传</em></div>
        <template #tip>
          <div class="el-upload__tip">仅支持 .zip 文件，最大 50MB</div>
        </template>
      </el-upload>

      <el-button
        type="primary"
        size="large"
        class="submit-btn"
        :loading="uploading"
        :disabled="!selectedFile"
        @click="handleSubmit"
      >
        {{ uploading ? '上传中...' : '开始解析' }}
      </el-button>
    </el-card>

    <el-dialog
      v-model="duplicateDialogVisible"
      title="检测到重复项目"
      width="480px"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
    >
      <div class="duplicate-dialog-content">
        <el-alert
          v-if="duplicateInfo.historyStatus === 'SUCCESS'"
          type="success"
          :closable="false"
          show-icon
        >
          <template #title>该代码已存在完整文档</template>
          <template #default>
            项目「{{ duplicateInfo.projectName }}」已成功生成学习文档，无需重复解析。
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

        <el-alert
          v-else
          type="info"
          :closable="false"
          show-icon
        >
          <template #title>该项目已存在</template>
          <template #default>
            项目「{{ duplicateInfo.projectName }}」已有记录，请选择操作。
          </template>
        </el-alert>
      </div>

      <template #footer>
        <div class="dialog-footer">
          <template v-if="duplicateInfo.historyStatus === 'SUCCESS'">
            <el-button @click="goToDocs">直接查看文档</el-button>
            <el-button type="danger" @click="handleForceResubmit('force')">
              强制重新解析（消耗 Token）
            </el-button>
          </template>
          <template v-else-if="duplicateInfo.historyStatus === 'FAILED'">
            <el-button type="primary" @click="handleForceResubmit('resume')">
              从中断处继续
            </el-button>
            <el-button @click="handleForceResubmit('force')">
              强制重新开始
            </el-button>
          </template>
          <template v-else>
            <el-button @click="duplicateDialogVisible = false">取消</el-button>
            <el-button type="primary" @click="handleForceResubmit('force')">
              强制重新解析
            </el-button>
          </template>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive } from 'vue'
import { useRouter } from 'vue-router'
import { UploadFilled, ArrowLeft } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { uploadZip } from '../api/project'

const router = useRouter()

const uploadRef = ref(null)
const selectedFile = ref(null)
const uploading = ref(false)
const duplicateDialogVisible = ref(false)

const duplicateInfo = reactive({
  projectId: null,
  projectName: '',
  historyStatus: '',
})

function handleFileChange(file) {
  selectedFile.value = file.raw
}

function handleExceed() {
  ElMessage.warning('只能上传一个文件，请先移除已选文件')
}

async function handleSubmit() {
  if (!selectedFile.value) return
  uploading.value = true

  try {
    const result = await uploadZip(selectedFile.value, 'new')

    if (result.isDuplicate) {
      duplicateInfo.projectId = result.projectId
      duplicateInfo.projectName = result.projectName || '未知项目'
      duplicateInfo.historyStatus = result.historyStatus || 'UNKNOWN'
      duplicateDialogVisible.value = true
      return
    }

    navigateToProgress(result.projectId)
  } catch (err) {
    ElMessage.error(err.message || '上传失败，请重试')
  } finally {
    uploading.value = false
  }
}

async function handleForceResubmit(action) {
  duplicateDialogVisible.value = false
  uploading.value = true

  try {
    const result = await uploadZip(selectedFile.value, action)
    navigateToProgress(result.projectId)
  } catch (err) {
    ElMessage.error(err.message || '操作失败，请重试')
  } finally {
    uploading.value = false
  }
}

function goToDocs() {
  duplicateDialogVisible.value = false
  router.push({ name: 'Workspace', params: { projectId: duplicateInfo.projectId } })
}

function navigateToProgress(projectId) {
  router.push({ name: 'Progress', params: { projectId } })
}

function goBack() {
  router.push({ name: 'ProjectList' })
}
</script>

<style scoped>
.upload-container {
  display: flex;
  justify-content: center;
  align-items: center;
  min-height: 100vh;
  padding: 20px;
}

.upload-card {
  width: 560px;
}

.card-header h2 {
  margin: 0 0 8px 0;
  font-size: 24px;
  color: #303133;
}

.card-header p {
  margin: 0;
  color: #909399;
  font-size: 14px;
}

.upload-area {
  margin-bottom: 20px;
}

.submit-btn {
  width: 100%;
}

.duplicate-dialog-content {
  margin-bottom: 16px;
}

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}
</style>
