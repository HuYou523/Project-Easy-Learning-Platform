<template>
  <div class="workspace">
    <div class="ws-sidebar">
      <div class="sidebar-header">
        <span class="sidebar-title">📂 项目工作区</span>
        <el-button text size="small" @click="goBack">
          <el-icon><ArrowLeft /></el-icon>
        </el-button>
      </div>

      <div
        class="overview-node"
        :class="{ active: activeView === 'OVERVIEW' }"
        @click="selectOverview"
      >
        <span class="overview-icon">📖</span>
        <span class="overview-label">项目全局总览</span>
      </div>

      <div class="tree-section">
        <div class="tree-section-title">源码文件</div>
        <div class="tree-wrapper">
          <el-tree
            v-if="fileTreeData.length"
            ref="treeRef"
            :data="fileTreeData"
            :props="treeProps"
            highlight-current
            default-expand-all
            :expand-on-click-node="false"
            @node-click="handleFileNodeClick"
          >
            <template #default="{ node, data }">
              <span class="tree-node" :class="{ 'is-file': data.isLeaf }">
                <el-icon v-if="!data.isLeaf" class="node-icon folder-icon"><Folder /></el-icon>
                <el-icon v-else class="node-icon file-icon"><Document /></el-icon>
                <span class="node-label">{{ data.label }}</span>
                <el-tag
                  v-if="data.importanceLevel"
                  :type="importanceType(data.importanceLevel)"
                  size="small"
                  effect="plain"
                  class="node-tag"
                >
                  {{ data.importanceLevel }}
                </el-tag>
              </span>
            </template>
          </el-tree>
          <el-empty v-else description="暂无文件" :image-size="60" />
        </div>
      </div>
    </div>

    <div class="ws-main">
      <div v-if="activeView === 'OVERVIEW'" class="overview-main">
        <div class="overview-toolbar">
          <span class="toolbar-title">📖 项目全局总览</span>
        </div>
        <div class="overview-content">
          <div v-if="overviewLoading" class="loading-state">
            <el-skeleton :rows="12" animated />
          </div>
          <MarkdownRenderer v-else-if="overviewContent" ref="overviewRendererRef" :content="overviewContent" />
          <div v-else class="empty-state">
            <el-empty description="暂无项目总览文档" />
          </div>
        </div>
      </div>

      <div v-else class="file-main">
        <div class="file-toolbar">
          <span class="toolbar-file-name">{{ currentFilePath || '' }}</span>
          <div class="toolbar-actions">
            <el-tag v-if="currentFileSummary?.moduleName" effect="plain" size="small">
              {{ currentFileSummary.moduleName }}
            </el-tag>
          </div>
        </div>
        <div class="editor-wrapper" ref="editorWrapperRef">
          <div v-if="fileLoading" class="loading-state">
            <el-skeleton :rows="8" animated />
          </div>
          <div v-else-if="!fileDetail" class="empty-state">
            <el-empty description="选择文件查看源码" :image-size="80" />
          </div>
          <div v-else class="editor-area">
            <div v-if="monacoLoading" class="monaco-loading">
              <el-skeleton :rows="8" animated />
            </div>
            <div ref="monacoContainerRef" class="monaco-container"></div>
          </div>
        </div>
      </div>
    </div>

    <div class="ws-aside" :class="{ hidden: activeView === 'OVERVIEW' && !globalFaqs.length }">
      <template v-if="activeView === 'OVERVIEW'">
        <div class="aside-header">
          <span class="aside-title">❓ 全局 FAQ</span>
        </div>
        <div class="aside-body">
          <div v-if="globalFaqs.length === 0" class="aside-empty">
            <el-empty description="暂无全局 FAQ" :image-size="60" />
          </div>
          <el-collapse v-else v-model="activeGlobalFaqNames" class="faq-collapse">
            <el-collapse-item
              v-for="(faq, fi) in globalFaqs"
              :key="fi"
              :name="fi"
            >
              <template #title>
                <span class="faq-question">Q：{{ faq.question }}</span>
              </template>
              <div class="faq-answer" v-html="renderWithTerms(faq.answer)"></div>
            </el-collapse-item>
          </el-collapse>
        </div>
      </template>

      <template v-else>
        <div class="aside-header">
          <span class="aside-title">🧠 AI 解析</span>
        </div>
        <div class="aside-body" ref="asideBodyRef">
          <div v-if="fileLoading" class="loading-state">
            <el-skeleton :rows="6" animated />
          </div>
          <template v-else-if="fileDetail">
            <div v-if="currentFileSummary" class="summary-section">
              <div class="summary-hero">
                <div class="summary-module">{{ currentFileSummary.moduleName }}</div>
                <div class="summary-one-line">{{ currentFileSummary.oneLineSummary }}</div>
                <div v-if="currentFileSummary.lifeAnalogy" class="summary-analogy">
                  <span class="analogy-icon">💡</span>
                  <span>{{ currentFileSummary.lifeAnalogy }}</span>
                </div>
              </div>
            </div>

            <div v-if="fileDetail.chunks && fileDetail.chunks.length" class="chunks-section">
              <div class="section-label">🧩 逻辑块解析</div>
              <div
                v-for="(chunk, index) in fileDetail.chunks"
                :key="chunk.id || index"
                :id="`chunk-${index}`"
                class="chunk-card"
                :class="{
                  'is-active': activeChunkIndex === index,
                  'is-core': chunk.isCoreLogic,
                  'is-non-core': !chunk.isCoreLogic,
                }"
                @click="handleChunkClick(index)"
              >
                <div class="chunk-header">
                  <span class="chunk-badge" :class="chunk.isCoreLogic ? 'badge-core' : 'badge-aux'">
                    {{ chunk.isCoreLogic ? '🔥 核心' : '📎 辅助' }}
                  </span>
                  <h4 class="chunk-title">{{ chunk.chunkTitle }}</h4>
                  <span class="chunk-lines">L{{ chunk.startLine }}-L{{ chunk.endLine }}</span>
                </div>
                <div class="chunk-explanation" v-html="renderWithTerms(chunk.explanation)"></div>
                <div v-if="chunk.beginnerTrap" class="chunk-trap">
                  <span class="trap-icon">⚠️</span>
                  <span>{{ chunk.beginnerTrap }}</span>
                </div>
              </div>
            </div>

            <div v-if="fileDetail.faqs && fileDetail.faqs.length" class="faqs-section">
              <div class="section-label">❓ 小白常见疑问</div>
              <el-collapse v-model="activeFaqNames" class="faq-collapse">
                <el-collapse-item
                  v-for="(faq, fi) in fileDetail.faqs"
                  :key="fi"
                  :name="fi"
                >
                  <template #title>
                    <span class="faq-question">Q：{{ faq.question }}</span>
                  </template>
                  <div class="faq-answer" v-html="renderWithTerms(faq.answer)"></div>
                </el-collapse-item>
              </el-collapse>
            </div>
          </template>
          <div v-else class="aside-empty">
            <el-empty description="选择文件查看解析" :image-size="60" />
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  getDocTree,
  getDocContent,
  getProjectFiles,
  getFileDetail,
} from '../api/project'
import { buildFileTree } from '../utils/treeBuilder'
import { ArrowLeft, Folder, Document } from '@element-plus/icons-vue'
import editorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker'
import jsonWorker from 'monaco-editor/esm/vs/language/json/json.worker?worker'
import cssWorker from 'monaco-editor/esm/vs/language/css/css.worker?worker'
import htmlWorker from 'monaco-editor/esm/vs/language/html/html.worker?worker'
import tsWorker from 'monaco-editor/esm/vs/language/typescript/ts.worker?worker'
import tippy from 'tippy.js'
import 'tippy.js/dist/tippy.css'
import 'tippy.js/themes/light.css'
import MarkdownRenderer from '../components/MarkdownRenderer.vue'
import { useTermStore } from '../stores/termStore'

let monacoModule = null
let monacoEnvReady = false

function ensureMonacoEnvironment() {
  if (monacoEnvReady) return
  self.MonacoEnvironment = {
    getWorker(_, label) {
      if (label === 'json') return new jsonWorker()
      if (label === 'css' || label === 'scss' || label === 'less') return new cssWorker()
      if (label === 'html' || label === 'handlebars' || label === 'razor') return new htmlWorker()
      if (label === 'typescript' || label === 'javascript') return new tsWorker()
      return new editorWorker()
    },
  }
  monacoEnvReady = true
}

const monacoLoading = ref(false)

async function loadMonaco() {
  if (monacoModule) return monacoModule
  monacoLoading.value = true
  try {
    ensureMonacoEnvironment()
    monacoModule = await import('monaco-editor')
    return monacoModule
  } finally {
    monacoLoading.value = false
  }
}

const route = useRoute()
const router = useRouter()
const termStore = useTermStore()

const projectId = computed(() => route.params.projectId)

const activeView = ref('OVERVIEW')
const currentFilePath = ref('')
const currentFileId = ref(null)

const fileList = ref([])
const fileTreeData = ref([])
const fileDetail = ref(null)
const overviewContent = ref('')
const overviewLoading = ref(false)
const fileLoading = ref(false)
const globalFaqs = ref([])

const activeChunkIndex = ref(-1)
const activeFaqNames = ref([])
const activeGlobalFaqNames = ref([])

const treeRef = ref(null)
const editorWrapperRef = ref(null)
const monacoContainerRef = ref(null)
const asideBodyRef = ref(null)
const overviewRendererRef = ref(null)

let editor = null
let highlightDecorations = []
let dimDecorations = []
let tippyInstances = []

const treeProps = { label: 'label', children: 'children' }

const currentFileSummary = computed(() => {
  if (!fileDetail.value) return null
  if (fileDetail.value.summaryInfo) return fileDetail.value.summaryInfo
  if (fileDetail.value.summaries && fileDetail.value.summaries.length) return fileDetail.value.summaries[0]
  return null
})

function importanceType(level) {
  if (level === '高') return 'danger'
  if (level === '中') return 'warning'
  return 'info'
}

function escapeHtml(str) {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function renderWithTerms(text) {
  if (!text) return ''
  const escaped = escapeHtml(text)
  return termStore.interceptTerms(escaped)
}

function bindTippyTooltips(container) {
  destroyTippyInstances()
  const root = container || asideBodyRef.value
  if (!root) return
  const tooltips = root.querySelectorAll('.dict-tooltip')
  if (!tooltips.length) return
  tippyInstances = tippy(tooltips, {
    content: (el) => el.getAttribute('data-desc') || '',
    theme: 'light',
    placement: 'top',
    animation: 'shift-away',
    interactive: true,
    appendTo: document.body,
    maxWidth: 320,
    delay: [200, 0],
  })
}

function destroyTippyInstances() {
  tippyInstances.forEach(instance => instance.destroy())
  tippyInstances = []
}

async function loadFileList() {
  try {
    const data = await getProjectFiles(projectId.value)
    fileList.value = data || []
    fileTreeData.value = buildFileTree(data || [])
  } catch (e) {
    console.warn('加载文件列表失败:', e)
  }
}

async function loadOverview() {
  overviewLoading.value = true
  try {
    const tree = await getDocTree(projectId.value)
    const firstDoc = findFirstOverviewDoc(tree)
    if (firstDoc) {
      overviewContent.value = await getDocContent(projectId.value, firstDoc.path)
    } else {
      overviewContent.value = ''
    }
  } catch (e) {
    overviewContent.value = ''
  } finally {
    overviewLoading.value = false
  }
}

function findFirstOverviewDoc(nodes) {
  if (!nodes) return null
  for (const n of nodes) {
    if (n.isLeaf && (n.label.includes('Overview') || n.label.includes('overview') || n.label.startsWith('00_'))) {
      return n
    }
    if (n.children) {
      const found = findFirstOverviewDoc(n.children)
      if (found) return found
    }
  }
  return null
}

async function loadFileDetail(filePath) {
  if (!filePath) return
  fileLoading.value = true
  activeChunkIndex.value = -1
  activeFaqNames.value = []

  if (editor) {
    editor.dispose()
    editor = null
  }
  clearAllDecorations()

  try {
    const data = await getFileDetail(projectId.value, filePath)
    fileDetail.value = data
    currentFilePath.value = filePath
    fileLoading.value = false

    await nextTick()
    initMonaco()
    bindTippyTooltips()
  } catch (e) {
    console.error('加载文件详情失败:', e)
    fileDetail.value = null
    fileLoading.value = false
  }
}

function selectOverview() {
  activeView.value = 'OVERVIEW'
  currentFilePath.value = ''
  fileDetail.value = null
  if (editor) {
    editor.dispose()
    editor = null
  }
  clearAllDecorations()
}

function handleFileNodeClick(data) {
  if (!data.isLeaf) return
  activeView.value = 'FILE'
  currentFileId.value = data.fileId || null
  loadFileDetail(data.filePath || data.path)
}

async function initMonaco() {
  const monaco = await loadMonaco()
  if (!monaco) return

  if (!monacoContainerRef.value) {
    await nextTick()
    if (!monacoContainerRef.value) {
      console.error('[initMonaco] monacoContainerRef still null after retry')
      return
    }
  }

  const code = fileDetail.value?.fullSourceCode || ''
  const filePath = fileDetail.value?.filePath || ''

  if (editor) {
    editor.setValue(code)
    const model = editor.getModel()
    if (model) {
      monaco.editor.setModelLanguage(model, detectLanguage(filePath))
    }
    clearAllDecorations()
    return
  }

  editor = monaco.editor.create(monacoContainerRef.value, {
    value: code,
    language: detectLanguage(filePath),
    theme: 'vs',
    readOnly: true,
    minimap: { enabled: false },
    scrollBeyondLastLine: false,
    fontSize: 13,
    lineHeight: 22,
    renderLineHighlight: 'gutter',
    automaticLayout: true,
    padding: { top: 12 },
    scrollbar: {
      verticalScrollbarSize: 8,
      horizontalScrollbarSize: 8,
    },
    overviewRulerBorder: false,
    hideCursorInOverviewRuler: true,
    renderWhitespace: 'none',
    guides: {
      indentation: true,
      bracketPairs: true,
    },
  })
}

function detectLanguage(filePath) {
  if (!filePath) return 'plaintext'
  const ext = filePath.split('.').pop().toLowerCase()
  const map = {
    js: 'javascript', jsx: 'javascript', ts: 'typescript', tsx: 'typescript',
    py: 'python', java: 'java', go: 'go', rs: 'rust',
    html: 'html', htm: 'html', css: 'css', scss: 'scss', less: 'less',
    json: 'json', yaml: 'yaml', yml: 'yaml', xml: 'xml',
    md: 'markdown', sql: 'sql', sh: 'shell', bash: 'shell',
    vue: 'html', svelte: 'html',
    c: 'c', cpp: 'cpp', h: 'c', hpp: 'cpp',
    rb: 'ruby', php: 'php', swift: 'swift', kt: 'kotlin',
    dart: 'dart', lua: 'lua', r: 'r',
  }
  return map[ext] || 'plaintext'
}

function clearAllDecorations() {
  if (!editor) return
  highlightDecorations = editor.deltaDecorations(highlightDecorations, [])
  dimDecorations = editor.deltaDecorations(dimDecorations, [])
}

function highlightLines(startLine, endLine) {
  if (!editor || !monacoModule) return

  highlightDecorations = editor.deltaDecorations(highlightDecorations, [
    {
      range: new monacoModule.Range(startLine, 1, endLine, 1),
      options: {
        isWholeLine: true,
        className: 'ws-highlighted-line',
        glyphMarginClassName: 'ws-highlighted-glyph',
        overviewRuler: {
          color: '#409eff',
          position: monacoModule.editor.OverviewRulerLane.Full,
        },
      },
    },
  ])

  const totalLines = editor.getModel().getLineCount()
  const dims = []
  if (startLine > 1) {
    dims.push({
      range: new monacoModule.Range(1, 1, startLine - 1, 1),
      options: { isWholeLine: true, className: 'ws-dimmed-line' },
    })
  }
  if (endLine < totalLines) {
    dims.push({
      range: new monacoModule.Range(endLine + 1, 1, totalLines, 1),
      options: { isWholeLine: true, className: 'ws-dimmed-line' },
    })
  }
  dimDecorations = editor.deltaDecorations(dimDecorations, dims)
}

function scrollToLine(line) {
  if (!editor) return
  editor.revealLineInCenter(line, 0)
}

function handleChunkClick(index) {
  activeChunkIndex.value = index
  const chunk = fileDetail.value?.chunks?.[index]
  if (chunk) {
    highlightLines(chunk.startLine, chunk.endLine)
    scrollToLine(chunk.startLine)
  }
  nextTick(() => bindTippyTooltips())
}

function goBack() {
  router.push({ name: 'ProjectList' })
}

watch(activeView, () => {
  nextTick(() => {
    if (editor) editor.layout()
  })
})

onMounted(async () => {
  await termStore.fetchTerms()
  await loadFileList()
  await loadOverview()

  const queryFile = route.query.filePath
  if (queryFile) {
    activeView.value = 'FILE'
    loadFileDetail(queryFile)
  }
})

onBeforeUnmount(() => {
  destroyTippyInstances()
  if (editor) {
    editor.dispose()
    editor = null
  }
})
</script>

<style scoped>
.workspace {
  display: flex;
  height: 100vh;
  overflow: hidden;
  background: #f5f7fa;
}

.ws-sidebar {
  width: 250px;
  min-width: 250px;
  background: #fff;
  border-right: 1px solid #e4e7ed;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.sidebar-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid #e4e7ed;
  flex-shrink: 0;
}

.sidebar-title {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
}

.overview-node {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 16px;
  cursor: pointer;
  border-bottom: 1px solid #f0f2f5;
  transition: all 0.2s;
  flex-shrink: 0;
}

.overview-node:hover {
  background: #f5f7fa;
}

.overview-node.active {
  background: #ecf5ff;
  border-left: 3px solid #409eff;
}

.overview-icon {
  font-size: 16px;
}

.overview-label {
  font-size: 14px;
  font-weight: 500;
  color: #303133;
}

.tree-section {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.tree-section-title {
  padding: 10px 16px 6px;
  font-size: 12px;
  font-weight: 600;
  color: #909399;
  letter-spacing: 0.5px;
  text-transform: uppercase;
  flex-shrink: 0;
}

.tree-wrapper {
  flex: 1;
  overflow-y: auto;
  padding: 4px 8px;
}

.tree-node {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 2px 0;
  font-size: 13px;
}

.tree-node.is-file .node-label {
  font-family: 'JetBrains Mono', 'Fira Code', monospace;
  font-size: 12px;
}

.node-icon {
  font-size: 14px;
  flex-shrink: 0;
}

.folder-icon { color: #e6a23c; }
.file-icon { color: #909399; }

.node-label {
  color: #303133;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.node-tag {
  margin-left: auto;
  flex-shrink: 0;
}

.ws-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: #fff;
  min-width: 0;
}

.overview-main,
.file-main {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.overview-toolbar,
.file-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 20px;
  border-bottom: 1px solid #e4e7ed;
  flex-shrink: 0;
  background: #fff;
}

.toolbar-title {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
}

.toolbar-file-name {
  font-size: 14px;
  font-weight: 500;
  color: #303133;
  font-family: 'JetBrains Mono', 'Fira Code', monospace;
}

.toolbar-actions {
  margin-left: auto;
}

.overview-content {
  flex: 1;
  overflow-y: auto;
}

.file-main .editor-wrapper {
  flex: 1;
  overflow: hidden;
  background: #fff;
}

.editor-area {
  position: relative;
  width: 100%;
  height: 100%;
}

.monaco-loading {
  position: absolute;
  inset: 0;
  z-index: 10;
  background: #fff;
  padding: 24px;
}

.monaco-container {
  width: 100%;
  height: 100%;
}

.ws-aside {
  width: 350px;
  min-width: 350px;
  background: #fafbfc;
  border-left: 1px solid #e4e7ed;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  transition: width 0.3s, min-width 0.3s, opacity 0.3s;
}

.ws-aside.hidden {
  width: 0;
  min-width: 0;
  opacity: 0;
  overflow: hidden;
  border-left: none;
}

.aside-header {
  display: flex;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid #e4e7ed;
  flex-shrink: 0;
  background: #fff;
}

.aside-title {
  font-size: 14px;
  font-weight: 600;
  color: #303133;
}

.aside-body {
  flex: 1;
  overflow-y: auto;
  padding: 0;
}

.aside-empty {
  padding: 40px 20px;
}

.loading-state {
  padding: 24px;
}

.empty-state {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 40px;
}

.summary-section {
  padding: 0;
}

.summary-hero {
  padding: 16px;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  color: #fff;
}

.summary-module {
  font-size: 11px;
  font-weight: 500;
  text-transform: uppercase;
  letter-spacing: 1px;
  opacity: 0.85;
  margin-bottom: 4px;
}

.summary-one-line {
  font-size: 16px;
  font-weight: 700;
  margin-bottom: 8px;
  line-height: 1.4;
}

.summary-analogy {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  background: rgba(255, 255, 255, 0.18);
  border-radius: 8px;
  padding: 8px 12px;
  font-size: 13px;
  line-height: 1.5;
}

.analogy-icon {
  flex-shrink: 0;
}

.section-label {
  padding: 12px 16px 6px;
  font-size: 12px;
  font-weight: 600;
  color: #909399;
  letter-spacing: 0.5px;
}

.chunks-section {
  padding-bottom: 4px;
}

.chunk-card {
  background: #fff;
  border-radius: 8px;
  padding: 12px 14px;
  margin: 0 12px 8px;
  border: 2px solid transparent;
  cursor: pointer;
  transition: all 0.2s ease;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
}

.chunk-card:hover {
  box-shadow: 0 3px 10px rgba(0, 0, 0, 0.08);
  transform: translateY(-1px);
}

.chunk-card.is-active {
  border-color: #409eff;
  box-shadow: 0 0 0 3px rgba(64, 158, 255, 0.15);
}

.chunk-card.is-core {
  border-left: 3px solid #409eff;
}

.chunk-card.is-non-core {
  border-left: 3px solid #c0c4cc;
}

.chunk-header {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
}

.chunk-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 4px;
  flex-shrink: 0;
}

.badge-core {
  background: #ecf5ff;
  color: #409eff;
}

.badge-aux {
  background: #f4f4f5;
  color: #909399;
}

.chunk-title {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  margin: 0;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chunk-lines {
  font-size: 11px;
  color: #909399;
  font-family: 'JetBrains Mono', 'Fira Code', monospace;
  flex-shrink: 0;
}

.chunk-explanation {
  font-size: 13px;
  color: #606266;
  line-height: 1.6;
}

.chunk-trap {
  display: flex;
  align-items: flex-start;
  gap: 4px;
  margin-top: 8px;
  padding: 6px 10px;
  background: #fdf6ec;
  border-radius: 6px;
  font-size: 12px;
  color: #e6a23c;
  line-height: 1.5;
}

.trap-icon {
  flex-shrink: 0;
}

.faqs-section {
  padding-bottom: 12px;
}

.faq-collapse {
  border: none;
}

.faq-collapse :deep(.el-collapse-item__header) {
  background: transparent;
  border-bottom: 1px solid #f0f2f5;
  padding: 0 16px;
  height: auto;
  line-height: 1.6;
  padding-top: 8px;
  padding-bottom: 8px;
}

.faq-collapse :deep(.el-collapse-item__wrap) {
  border-bottom: none;
  background: transparent;
}

.faq-collapse :deep(.el-collapse-item__content) {
  padding: 8px 16px 12px;
}

.faq-question {
  font-size: 13px;
  font-weight: 500;
  color: #303133;
}

.faq-answer {
  font-size: 13px;
  color: #606266;
  line-height: 1.6;
}
</style>

<style>
.ws-highlighted-line {
  background: rgba(64, 158, 255, 0.12) !important;
  border-left: 3px solid #409eff !important;
}

.ws-highlighted-glyph {
  background: #409eff;
  border-radius: 3px;
  margin-left: 3px;
  width: 4px !important;
}

.ws-dimmed-line {
  opacity: 0.35;
}
</style>
