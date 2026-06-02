<template>
  <div class="dashboard-container">
    <div class="dashboard-header">
      <div class="header-left">
        <h1 class="app-title">📚 项目学习助手</h1>
        <p class="app-subtitle">上传代码项目，AI 自动生成沉浸式学习文档</p>
      </div>
      <el-button type="primary" size="large" @click="showImportModal = true">
        <el-icon><Plus /></el-icon>
        导入新项目
      </el-button>
    </div>

    <div v-loading="loading" class="project-grid">
      <div v-if="!loading && projects.length === 0" class="empty-dashboard">
        <div class="empty-illustration">
          <svg width="200" height="160" viewBox="0 0 200 160" fill="none">
            <rect x="40" y="20" width="120" height="90" rx="8" fill="#E8F4FD" stroke="#409EFF" stroke-width="2"/>
            <path d="M70 55 L100 75 L130 55" stroke="#409EFF" stroke-width="2" fill="none"/>
            <rect x="55" y="120" width="90" height="30" rx="6" fill="#409EFF" opacity="0.15"/>
            <text x="100" y="140" text-anchor="middle" fill="#409EFF" font-size="13">点击上方按钮导入</text>
          </svg>
        </div>
        <h3>还没有任何项目</h3>
        <p>导入一个代码项目，AI 将为你生成专业的学习文档</p>
        <el-button type="primary" @click="showImportModal = true">
          <el-icon><Plus /></el-icon>
          立即导入
        </el-button>
      </div>

      <div v-else class="card-grid">
        <div
          v-for="project in projects"
          :key="project.id"
          class="project-card"
          :class="{ 'status-success': project.status === 3, 'status-failed': project.status === 4, 'status-running': project.status === 2 }"
          @click="handleCardClick(project)"
        >
          <div class="card-top">
            <div class="card-title-row">
              <h3 class="card-title">{{ project.projectName }}</h3>
              <el-tag :type="statusMap[project.status]?.type" size="small" effect="dark">
                {{ statusMap[project.status]?.label }}
              </el-tag>
            </div>
            <div class="card-meta">
              <span class="meta-tag">
                <el-icon><Folder /></el-icon>
                {{ project.sourceType === 'github' ? 'GitHub' : '本地上传' }}
              </span>
              <span v-if="project.techStack" class="meta-tag tech-tag">
                {{ project.techStack }}
              </span>
              <span class="meta-tag">
                <el-icon><Clock /></el-icon>
                {{ formatDate(project.createdAt) }}
              </span>
            </div>
          </div>

          <p v-if="project.summary" class="card-summary">{{ project.summary }}</p>

          <div class="card-actions" @click.stop>
            <el-button
              v-if="project.status === 3"
              type="primary"
              size="small"
              @click="goToDocs(project.id)"
            >
              📖 阅读文档
            </el-button>
            <el-button
              v-if="project.status === 3"
              size="small"
              @click="goToChat(project.id)"
            >
              💬 智能问答
            </el-button>
            <el-button
              v-if="project.status === 2"
              type="warning"
              size="small"
              @click="goToProgress(project.id)"
            >
              ⏳ 查看进度
            </el-button>
            <el-button
              v-if="project.status === 4"
              type="danger"
              size="small"
              @click="goToUpload(project.id)"
            >
              🔄 重新解析
            </el-button>
            <el-popconfirm
              title="确定要删除此项目吗？此操作不可恢复。"
              confirm-button-text="删除"
              cancel-button-text="取消"
              confirm-button-type="danger"
              @confirm="handleDelete(project.id)"
            >
              <template #reference>
                <el-button size="small" text type="danger">
                  <el-icon><Delete /></el-icon>
                </el-button>
              </template>
            </el-popconfirm>
          </div>
        </div>
      </div>
    </div>

    <ImportModal v-model:visible="showImportModal" @success="onImportSuccess" />
  </div>
</template>

<script setup>
import { ref, onMounted, onActivated } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Plus, Folder, Clock, Delete } from '@element-plus/icons-vue'
import { getProjectList, deleteProject } from '../api/project'
import ImportModal from '../components/ImportModal.vue'

const router = useRouter()
const loading = ref(false)
const projects = ref([])
const showImportModal = ref(false)

const statusMap = {
  0: { label: '排队中', type: 'info' },
  1: { label: '拉取中', type: 'info' },
  2: { label: '解析中', type: 'warning' },
  3: { label: '已完成', type: 'success' },
  4: { label: '失败', type: 'danger' },
}

function formatDate(dateStr) {
  if (!dateStr) return '-'
  return new Date(dateStr).toLocaleDateString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
  })
}

async function loadProjects() {
  loading.value = true
  try {
    projects.value = await getProjectList()
  } catch (err) {
    ElMessage.error('加载项目列表失败')
  } finally {
    loading.value = false
  }
}

function handleCardClick(project) {
  if (project.status === 3) goToDocs(project.id)
  else if (project.status === 2) goToProgress(project.id)
}

function goToDocs(id) { router.push({ name: 'Workspace', params: { projectId: id } }) }
function goToProgress(id) { router.push({ name: 'Progress', params: { projectId: id } }) }
function goToChat(id) { router.push({ name: 'Chat', params: { projectId: id } }) }
function goToUpload() { showImportModal.value = true }

async function handleDelete(id) {
  try {
    await deleteProject(id)
    ElMessage.success('项目已删除')
    loadProjects()
  } catch (err) {
    ElMessage.error('删除失败: ' + (err.message || '未知错误'))
  }
}

function onImportSuccess(projectId) {
  showImportModal.value = false
  goToProgress(projectId)
}

onMounted(() => { loadProjects() })
onActivated(() => { loadProjects() })
</script>

<style scoped>
.dashboard-container {
  max-width: 1200px;
  margin: 0 auto;
  padding: 32px 24px;
}

.dashboard-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 32px;
}

.app-title {
  margin: 0;
  font-size: 28px;
  color: #1a1a2e;
  font-weight: 700;
}

.app-subtitle {
  margin: 4px 0 0;
  color: #8c8c8c;
  font-size: 14px;
}

.empty-dashboard {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 80px 0;
  text-align: center;
}

.empty-dashboard h3 {
  margin: 24px 0 8px;
  color: #303133;
  font-size: 18px;
}

.empty-dashboard p {
  color: #909399;
  margin: 0 0 24px;
}

.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 20px;
}

.project-card {
  background: #fff;
  border-radius: 12px;
  padding: 20px;
  border: 1px solid #e8e8e8;
  cursor: pointer;
  transition: all 0.25s ease;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.project-card:hover {
  transform: translateY(-3px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.08);
  border-color: transparent;
}

.project-card.status-success:hover { border-left: 3px solid #67c23a; }
.project-card.status-running:hover { border-left: 3px solid #e6a23c; }
.project-card.status-failed:hover { border-left: 3px solid #f56c6c; }

.card-title-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.card-title {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  color: #1a1a2e;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
  margin-right: 8px;
}

.card-meta {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}

.meta-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: #8c8c8c;
  background: #f5f7fa;
  padding: 2px 8px;
  border-radius: 4px;
}

.meta-tag.tech-tag {
  background: #ecf5ff;
  color: #409eff;
}

.card-summary {
  margin: 0;
  color: #606266;
  font-size: 13px;
  line-height: 1.6;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.card-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px solid #f0f0f0;
}
</style>
