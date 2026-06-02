<template>
  <div class="markdown-body" ref="bodyRef">
    <div v-html="renderedHtml"></div>
  </div>
</template>

<script setup>
import { ref, watch, nextTick, onBeforeUnmount } from 'vue'
import MarkdownIt from 'markdown-it'
import mermaid from 'mermaid'
import tippy from 'tippy.js'
import 'tippy.js/dist/tippy.css'
import 'tippy.js/themes/light.css'
import { useTermStore } from '../stores/termStore'
import { throttle } from '../utils/throttle'

const props = defineProps({
  content: { type: String, default: '' },
})

const bodyRef = ref(null)
const termStore = useTermStore()
let tippyInstances = []

mermaid.initialize({
  startOnLoad: false,
  theme: 'default',
  securityLevel: 'loose',
  fontFamily: 'inherit',
})

let mermaidId = 0

const md = new MarkdownIt({
  html: true,
  breaks: true,
  linkify: true,
})

const defaultFence = md.renderer.rules.fence ||
  function (tokens, idx, options) {
    const token = tokens[idx]
    const info = token.info ? md.utils.escapeHtml(token.info.trim()) : ''
    const content = md.utils.escapeHtml(token.content)
    return `<pre><code class="language-${info}">${content}</code></pre>`
  }

md.renderer.rules.fence = (tokens, idx, options, env, self) => {
  const token = tokens[idx]
  const info = token.info ? token.info.trim() : ''

  if (info === 'mermaid') {
    const id = `mermaid-${++mermaidId}`
    return `<div class="mermaid-chart"><pre class="mermaid" id="${id}">${md.utils.escapeHtml(token.content)}</pre></div>`
  }

  const language = info || ''
  const escaped = token.content
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')

  return `<div class="code-block">
    <div class="code-header">
      <span class="code-lang">${language}</span>
      <button class="code-copy-btn" onclick="(function(btn){var code=btn.closest('.code-block').querySelector('code');navigator.clipboard.writeText(code.textContent);btn.textContent='已复制';setTimeout(()=>btn.textContent='复制',1500)})(this)">复制</button>
    </div>
    <pre><code class="language-${language}">${escaped}</code></pre>
  </div>`
}

const defaultBlockquote = md.renderer.rules.blockquote ||
  function (tokens, idx) {
    return `<blockquote>${md.renderer.render(tokens[idx].children, md.options, {})}</blockquote>`
  }

md.renderer.rules.blockquote = (tokens, idx, options, env, self) => {
  const body = md.renderer.render(tokens[idx].children, options, env)
  const isTip = body.includes('💡') || body.includes('小贴士') || body.includes('提示')
  if (isTip) {
    return `<div class="callout callout-tip">
      <div class="callout-icon">💡</div>
      <div class="callout-content">${body}</div>
    </div>`
  }
  return `<blockquote>${body}</blockquote>`
}

const renderedHtml = ref('')

const throttledRender = throttle(() => {
  if (!props.content) {
    renderedHtml.value = ''
    return
  }
  mermaidId = 0
  let html = md.render(props.content)
  html = termStore.interceptTerms(html)
  renderedHtml.value = html
}, 80, { leading: true, trailing: true })

watch(() => props.content, throttledRender, { immediate: true })

async function renderMermaid() {
  await nextTick()
  const charts = bodyRef.value?.querySelectorAll('.mermaid')
  if (!charts || charts.length === 0) return
  for (const el of charts) {
    if (el.dataset.rendered) continue
    try {
      await mermaid.run({ nodes: [el] })
      el.dataset.rendered = 'true'
    } catch (e) {
      console.warn('Mermaid 渲染失败:', e)
      el.innerHTML = `<div style="color:#f56c6c;padding:8px;">Mermaid 图表渲染失败</div>`
    }
  }
}

function bindTippyTooltips() {
  destroyTippyInstances()

  const tooltips = bodyRef.value?.querySelectorAll('.dict-tooltip')
  if (!tooltips || tooltips.length === 0) return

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

watch(renderedHtml, async () => {
  await renderMermaid()
  await nextTick()
  bindTippyTooltips()
})

onBeforeUnmount(() => {
  throttledRender.cancel()
  destroyTippyInstances()
})

defineExpose({ bodyRef })
</script>

<style>
.markdown-body {
  max-width: 850px;
  margin: 0 auto;
  padding: 32px 40px;
  line-height: 1.8;
  font-size: 15px;
  color: #2c3e50;
}

.markdown-body h1 {
  font-size: 28px;
  font-weight: 700;
  border-bottom: 2px solid #409eff;
  padding-bottom: 10px;
  margin: 0 0 24px;
  color: #1a1a2e;
}

.markdown-body h2 {
  font-size: 22px;
  font-weight: 600;
  margin-top: 40px;
  margin-bottom: 16px;
  padding-bottom: 6px;
  border-bottom: 1px solid #eee;
  color: #1a1a2e;
}

.markdown-body h3 {
  font-size: 18px;
  font-weight: 600;
  margin-top: 28px;
  margin-bottom: 12px;
  color: #1a1a2e;
}

.markdown-body p {
  margin: 12px 0;
}

.markdown-body ul,
.markdown-body ol {
  padding-left: 24px;
  margin: 12px 0;
}

.markdown-body li {
  margin: 6px 0;
}

.markdown-body strong {
  color: #1a1a2e;
  font-weight: 600;
}

.markdown-body a {
  color: #409eff;
  text-decoration: none;
}

.markdown-body a:hover {
  text-decoration: underline;
}

.markdown-body hr {
  border: none;
  border-top: 1px solid #e8e8e8;
  margin: 32px 0;
}

.markdown-body img {
  max-width: 100%;
  border-radius: 8px;
}

.markdown-body table {
  width: 100%;
  border-collapse: collapse;
  margin: 16px 0;
  font-size: 14px;
}

.markdown-body th,
.markdown-body td {
  border: 1px solid #e4e7ed;
  padding: 10px 14px;
  text-align: left;
}

.markdown-body th {
  background: #f5f7fa;
  font-weight: 600;
  color: #303133;
}

.markdown-body tr:nth-child(even) {
  background: #fafbfc;
}

.markdown-body blockquote {
  margin: 16px 0;
  padding: 12px 16px;
  border-left: 4px solid #dcdfe6;
  background: #f9f9fb;
  border-radius: 0 8px 8px 0;
  color: #606266;
}

.markdown-body .callout {
  display: flex;
  gap: 12px;
  margin: 20px 0;
  padding: 16px;
  border-radius: 10px;
  border-left: 4px solid #409eff;
  background: linear-gradient(135deg, #ecf5ff 0%, #f0f7ff 100%);
}

.markdown-body .callout-icon {
  font-size: 20px;
  flex-shrink: 0;
  margin-top: 2px;
}

.markdown-body .callout-content {
  flex: 1;
  color: #2c5068;
  line-height: 1.7;
}

.markdown-body .code-block {
  margin: 16px 0;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid #e4e7ed;
  background: #1e1e2e;
}

.markdown-body .code-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 14px;
  background: #2d2d3f;
  border-bottom: 1px solid #3a3a4e;
}

.markdown-body .code-lang {
  font-size: 12px;
  color: #a0a0b8;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.markdown-body .code-copy-btn {
  background: none;
  border: 1px solid #555;
  color: #a0a0b8;
  font-size: 12px;
  padding: 2px 10px;
  border-radius: 4px;
  cursor: pointer;
  transition: all 0.2s;
}

.markdown-body .code-copy-btn:hover {
  background: #409eff;
  border-color: #409eff;
  color: #fff;
}

.markdown-body .code-block pre {
  margin: 0;
  padding: 16px;
  overflow-x: auto;
  font-size: 13px;
  line-height: 1.6;
  background: transparent;
}

.markdown-body .code-block code {
  background: none;
  padding: 0;
  color: #cdd6f4;
  font-family: 'JetBrains Mono', 'Fira Code', 'SFMono-Regular', Consolas, monospace;
}

.markdown-body code {
  background: #f0f2f5;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 13px;
  color: #c7254e;
  font-family: 'SFMono-Regular', Consolas, monospace;
}

.markdown-body .mermaid-chart {
  display: flex;
  justify-content: center;
  margin: 24px 0;
  padding: 20px;
  background: #fff;
  border: 1px solid #e4e7ed;
  border-radius: 10px;
}

.markdown-body .dict-tooltip {
  color: #409eff;
  border-bottom: 1px dashed #409eff;
  cursor: help;
  font-weight: 500;
  transition: color 0.2s;
}

.markdown-body .dict-tooltip:hover {
  color: #66b1ff;
}
</style>
