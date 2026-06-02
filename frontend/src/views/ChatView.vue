<template>
  <div class="chat-container">
    <div class="chat-header">
      <el-button text @click="goBack">
        <el-icon><ArrowLeft /></el-icon>
        返回项目列表
      </el-button>
      <h2 class="chat-title">💬 智能问答</h2>
      <span class="project-id-tag">项目 {{ projectId }}</span>
    </div>

    <div class="chat-body" ref="chatBodyRef">
      <div v-if="messages.length === 0" class="chat-welcome">
        <div class="welcome-icon">🤖</div>
        <h3>AI 源码分析助手</h3>
        <p>你可以向我提问关于项目代码的任何问题，我会自动查询代码结构并给出详细解答。</p>
        <div class="quick-questions">
          <el-button
            v-for="q in quickQuestions"
            :key="q"
            size="small"
            round
            @click="sendQuickQuestion(q)"
          >
            {{ q }}
          </el-button>
        </div>
      </div>

      <div
        v-for="(msg, idx) in messages"
        :key="idx"
        class="chat-message"
        :class="msg.role"
      >
        <div class="message-avatar">
          {{ msg.role === 'user' ? '👤' : '🤖' }}
        </div>
        <div class="message-content">
          <div v-if="msg.role === 'assistant'" class="markdown-body" v-html="renderMarkdown(msg.content)"></div>
          <div v-else class="user-text">{{ msg.content }}</div>
          <div v-if="msg.toolInfo" class="tool-info">
            <el-tag size="small" type="info">
              🔧 调用工具: {{ msg.toolInfo.name }}
            </el-tag>
          </div>
        </div>
      </div>

      <div v-if="streaming" class="chat-message assistant">
        <div class="message-avatar">🤖</div>
        <div class="message-content">
          <div class="markdown-body" v-html="renderMarkdown(streamingText)"></div>
          <span class="typing-cursor">▊</span>
        </div>
      </div>
    </div>

    <div class="chat-input-area">
      <el-input
        v-model="inputText"
        type="textarea"
        :rows="2"
        placeholder="输入你的问题，如：这个项目的入口文件是什么？"
        resize="none"
        @keydown.enter.exact.prevent="handleSend"
      />
      <el-button
        type="primary"
        :loading="streaming"
        :disabled="!inputText.trim() || streaming"
        @click="handleSend"
      >
        {{ streaming ? '思考中...' : '发送' }}
      </el-button>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, nextTick, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ArrowLeft } from '@element-plus/icons-vue'
import { marked } from 'marked'

const router = useRouter()
const route = useRoute()
const projectId = computed(() => route.params.projectId)

const messages = ref([])
const inputText = ref('')
const streaming = ref(false)
const streamingText = ref('')
const chatBodyRef = ref(null)

const quickQuestions = [
  '项目入口文件是什么？',
  '有哪些核心模块？',
  '模块之间的依赖关系是怎样的？',
]

function renderMarkdown(text) {
  if (!text) return ''
  try {
    return marked.parse(text)
  } catch {
    return text
  }
}

function goBack() {
  router.push({ name: 'ProjectList' })
}

function scrollToBottom() {
  nextTick(() => {
    if (chatBodyRef.value) {
      chatBodyRef.value.scrollTop = chatBodyRef.value.scrollHeight
    }
  })
}

function sendQuickQuestion(question) {
  inputText.value = question
  handleSend()
}

async function handleSend() {
  const text = inputText.value.trim()
  if (!text || streaming.value) return

  messages.value.push({ role: 'user', content: text })
  inputText.value = ''
  scrollToBottom()

  streaming.value = true
  streamingText.value = ''

  try {
    const chatMessages = messages.value.map(m => ({
      role: m.role,
      content: m.content,
    }))

    const response = await fetch(`/api/v1/projects/${projectId.value}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        messages: chatMessages,
        temperature: 0.7,
        max_tool_rounds: 5,
      }),
    })

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`)
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let lastToolCall = null

    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          try {
            const data = JSON.parse(line.slice(6))
            if (data.content) {
              streamingText.value += data.content
              scrollToBottom()
            }
          } catch {}
        } else if (line.startsWith('event: tool_call')) {
          // next line will be data
        } else if (line.startsWith('event: tool_result')) {
          // next line will be data
        } else if (line.startsWith('event: done')) {
          // stream complete
        } else if (line.startsWith('event: error')) {
          // next line will be data with error
        }
      }
    }

    messages.value.push({ role: 'assistant', content: streamingText.value })
  } catch (err) {
    messages.value.push({
      role: 'assistant',
      content: `⚠️ 请求失败: ${err.message}。请确认项目已完成轻量初始化。`,
    })
  } finally {
    streaming.value = false
    streamingText.value = ''
    scrollToBottom()
  }
}
</script>

<style scoped>
.chat-container {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 56px);
  max-width: 900px;
  margin: 0 auto;
  background: #fff;
}

.chat-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 20px;
  border-bottom: 1px solid #e8e8e8;
  flex-shrink: 0;
}

.chat-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: #303133;
  flex: 1;
}

.project-id-tag {
  font-size: 12px;
  color: #909399;
  background: #f5f7fa;
  padding: 2px 10px;
  border-radius: 4px;
}

.chat-body {
  flex: 1;
  overflow-y: auto;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.chat-welcome {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  flex: 1;
  text-align: center;
  color: #606266;
}

.welcome-icon {
  font-size: 48px;
  margin-bottom: 16px;
}

.chat-welcome h3 {
  margin: 0 0 8px;
  font-size: 20px;
  color: #303133;
}

.chat-welcome p {
  color: #909399;
  margin: 0 0 20px;
  max-width: 400px;
}

.quick-questions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
}

.chat-message {
  display: flex;
  gap: 12px;
  max-width: 85%;
}

.chat-message.user {
  align-self: flex-end;
  flex-direction: row-reverse;
}

.chat-message.assistant {
  align-self: flex-start;
}

.message-avatar {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  flex-shrink: 0;
  background: #f5f7fa;
}

.chat-message.user .message-avatar {
  background: #ecf5ff;
}

.message-content {
  padding: 12px 16px;
  border-radius: 12px;
  font-size: 14px;
  line-height: 1.7;
}

.chat-message.user .message-content {
  background: #409eff;
  color: #fff;
  border-top-right-radius: 4px;
}

.chat-message.assistant .message-content {
  background: #f5f7fa;
  color: #303133;
  border-top-left-radius: 4px;
}

.user-text {
  white-space: pre-wrap;
}

.markdown-body :deep(p) {
  margin: 0 0 8px;
}

.markdown-body :deep(p:last-child) {
  margin-bottom: 0;
}

.markdown-body :deep(code) {
  background: #e8e8e8;
  padding: 1px 5px;
  border-radius: 3px;
  font-size: 13px;
}

.markdown-body :deep(pre) {
  background: #1e1e1e;
  color: #d4d4d4;
  padding: 12px;
  border-radius: 8px;
  overflow-x: auto;
  margin: 8px 0;
}

.markdown-body :deep(pre code) {
  background: transparent;
  padding: 0;
  color: inherit;
}

.tool-info {
  margin-top: 8px;
}

.typing-cursor {
  animation: blink 1s step-end infinite;
  color: #409eff;
}

@keyframes blink {
  50% { opacity: 0; }
}

.chat-input-area {
  display: flex;
  gap: 12px;
  padding: 16px 20px;
  border-top: 1px solid #e8e8e8;
  flex-shrink: 0;
  align-items: flex-end;
}

.chat-input-area :deep(.el-textarea__inner) {
  border-radius: 8px;
}

.chat-input-area .el-button {
  height: 40px;
  border-radius: 8px;
}
</style>
