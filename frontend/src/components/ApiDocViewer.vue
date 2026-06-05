<template>
  <div class="api-doc" ref="docRef">
    <div v-html="renderedHtml"></div>
  </div>
</template>

<script setup>
import { ref, watch, nextTick, onBeforeUnmount } from 'vue'
import MarkdownIt from 'markdown-it'
import mermaid from 'mermaid'
import hljs from 'highlight.js'
import 'highlight.js/styles/github-dark.css'
import tippy from 'tippy.js'
import 'tippy.js/dist/tippy.css'
import 'tippy.js/themes/light.css'
import { useTermStore } from '../stores/termStore'
import { throttle } from '../utils/throttle'

const props = defineProps({
  content: { type: String, default: '' },
})

const docRef = ref(null)
const renderedHtml = ref('')
const termStore = useTermStore()
let mermaidId = 0
let tippyInstances = []

mermaid.initialize({
  startOnLoad: false,
  theme: 'neutral',
  securityLevel: 'loose',
  fontFamily: 'inherit',
  themeVariables: {
    fontFamily: 'inherit',
    fontSize: '14px',
    primaryColor: '#409eff',
    primaryTextColor: '#1a1a2e',
    primaryBorderColor: '#a0c4ff',
    lineColor: '#606266',
    secondaryColor: '#ecf5ff',
    tertiaryColor: '#f5f7fa',
  },
})

const md = new MarkdownIt({
  html: true,
  breaks: true,
  linkify: true,
  typographer: true,
})

// ── Inline code ──
md.renderer.rules.code_inline = (tokens, idx) => {
  const content = md.utils.escapeHtml(tokens[idx].content)
  return `<code class="inline-code">${content}</code>`
}

// ── Fenced code blocks (mermaid + syntax highlight) ──
const defaultFence = md.renderer.rules.fence
md.renderer.rules.fence = (tokens, idx, options, env, self) => {
  const token = tokens[idx]
  const info = token.info ? token.info.trim() : ''
  const language = info.replace(/^mermaid/i, '').trim() || ''

  // Mermaid diagram
  if (/^mermaid$/i.test(info)) {
    const id = `mermaid-${++mermaidId}`
    return `<div class="mermaid-wrapper"><pre class="mermaid" id="${id}">${md.utils.escapeHtml(token.content)}</pre></div>`
  }

  // Syntax-highlighted code block
  const code = token.content
  let highlighted
  if (language && hljs.getLanguage(language)) {
    try {
      highlighted = hljs.highlight(code, { language }).value
    } catch {
      highlighted = md.utils.escapeHtml(code)
    }
  } else {
    highlighted = md.utils.escapeHtml(code)
  }

  const langLabel = language || 'text'
  return `<div class="code-frame">
    <div class="code-frame-header">
      <span class="code-frame-lang">${md.utils.escapeHtml(langLabel)}</span>
      <button class="code-frame-copy" onclick="(function(b){var c=b.closest('.code-frame').querySelector('code');navigator.clipboard.writeText(c.textContent);b.textContent='Copied';setTimeout(()=>b.textContent='Copy',1500)})(this)">Copy</button>
    </div>
    <pre class="code-frame-body"><code>${highlighted}</code></pre>
  </div>`
}

// ── Blockquote → Callout card (for 定位/概述) ──
md.renderer.rules.blockquote_close = (tokens, idx, options, env, self) => {
  return '</div>\n'
}
md.renderer.rules.blockquote_open = (tokens, idx, options, env, self) => {
  tokens[idx].hidden = true
  // Collect inner content via a custom wrapper
  return '<div class="callout-card">\n'
}

// ── Headers ──
md.renderer.rules.heading_open = (tokens, idx, options, env, self) => {
  const token = tokens[idx]
  const level = token.tag
  if (level === 'h3') {
    return '<h3 class="doc-h3">'
  }
  if (level === 'h4') {
    return '<h4 class="doc-h4">'
  }
  return `<${level}>`
}
md.renderer.rules.heading_close = (tokens, idx, options, env, self) => {
  const token = tokens[idx]
  const level = token.tag
  if (level === 'h3') {
    return '</h3><div class="h3-divider"></div>'
  }
  return `</${level}>`
}

// ── Paragraph ──
md.renderer.rules.paragraph_open = () => '<p class="doc-para">'
md.renderer.rules.paragraph_close = () => '</p>'

// ── Lists ──
md.renderer.rules.bullet_list_open = () => '<ul class="doc-ul">'
md.renderer.rules.list_item_open = () => '<li class="doc-li">'

// ── Strong (bold) ──
md.renderer.rules.strong_open = () => '<strong class="doc-strong">'
md.renderer.rules.strong_close = () => '</strong>'

// ── Horizontal rule ──
md.renderer.rules.hr = () => '<hr class="doc-hr">'

// ── Table ──
md.renderer.rules.table_open = () => '<div class="table-scroll"><table class="doc-table">'
md.renderer.rules.table_close = () => '</table></div>'

function bindTippyTooltips() {
  destroyTippyInstances()
  const tooltips = docRef.value?.querySelectorAll('.dict-tooltip')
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

function renderContent(content) {
  if (!content) return ''
  mermaidId = 0
  let html = md.render(content)

  // Term tooltip interception
  html = termStore.interceptTerms(html)

  // Post-process: highlight trap/警告 text inside strong tags
  html = html.replace(
    /<strong class="doc-strong">(切勿[^<]*|严禁[^<]*|绝对[^<]*[不可不能][^<]*|可能导致[^<]*|必须[^<]*[注意确保][^<]*)<\/strong>/gi,
    '<strong class="doc-trap">$1</strong>',
  )

  return html
}

const throttledRender = (() => {
  let timer = null
  let lastArgs = null
  const delay = 80

  function flush() {
    if (!lastArgs) return
    renderedHtml.value = renderContent(lastArgs)
    lastArgs = null
  }

  return function (content) {
    lastArgs = content
    if (timer) return
    timer = setTimeout(() => {
      timer = null
      flush()
    }, delay)
  }
})()

watch(() => props.content, throttledRender, { immediate: true })

async function renderMermaid() {
  await nextTick()
  const charts = docRef.value?.querySelectorAll('.mermaid')
  if (!charts || charts.length === 0) return
  for (const el of charts) {
    if (el.dataset.rendered) continue
    try {
      await mermaid.run({ nodes: [el] })
      el.dataset.rendered = 'true'
    } catch (e) {
      console.warn('Mermaid render failed:', e)
      el.innerHTML = '<div class="mermaid-error">Diagram render failed</div>'
    }
  }
}

watch(renderedHtml, async () => {
  await renderMermaid()
  await nextTick()
  bindTippyTooltips()
})

onBeforeUnmount(() => {
  destroyTippyInstances()
})

defineExpose({ docRef })
</script>

<style>
/* ═══════════════════════════════════════════
   ApiDocViewer — "Document as Code" Reader
   ═══════════════════════════════════════════ */

.api-doc {
  max-width: 880px;
  margin: 0 auto;
  padding: 28px 40px 60px;
  font-family: 'Inter', 'Roboto', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  font-size: 15px;
  line-height: 1.6;
  color: #1f2a3a;
}

/* ── Inline code ── */
.api-doc .inline-code {
  background: #f0f2f5;
  padding: 2px 7px;
  border-radius: 5px;
  font-size: 13px;
  color: #d63384;
  font-family: 'JetBrains Mono', 'Fira Code', 'SFMono-Regular', Consolas, monospace;
  border: 1px solid #e8eaed;
}

/* ── h3: Main section title with bottom divider ── */
.api-doc .doc-h3 {
  font-size: 20px;
  font-weight: 700;
  color: #0b1c34;
  margin: 36px 0 0 0;
  padding: 0;
  line-height: 1.3;
}
.api-doc .h3-divider {
  height: 1px;
  background: linear-gradient(90deg, #d0d7de 0%, #e8ecf0 80%, transparent 100%);
  margin: 10px 0 20px 0;
}

/* ── h4: Icon-prefixed subtitle ── */
.api-doc .doc-h4 {
  font-size: 17px;
  font-weight: 600;
  color: #1f2a3a;
  margin: 28px 0 10px 0;
  padding: 0;
  line-height: 1.4;
}

/* ── Paragraph ── */
.api-doc .doc-para {
  margin: 10px 0;
  line-height: 1.7;
}

/* ── Callout card (blockquote for 定位/概述) ── */
.api-doc .callout-card {
  margin: 20px 0;
  padding: 18px 22px;
  border-radius: 10px;
  background: #f0f7ff;
  border-left: 5px solid #409eff;
  box-shadow: 0 1px 3px rgba(64, 158, 255, 0.08);
  color: #1f3a5f;
  font-size: 14.5px;
  line-height: 1.7;
}
.api-doc .callout-card p {
  margin: 6px 0;
}
.api-doc .callout-card strong {
  color: #0b3d6b;
  font-weight: 600;
}
.api-doc .callout-card code {
  background: rgba(64, 158, 255, 0.12);
  color: #0b3d6b;
  border: none;
}

/* ── Lists ── */
.api-doc .doc-ul {
  padding-left: 24px;
  margin: 10px 0;
  list-style: none;
}
.api-doc .doc-ul > .doc-li {
  position: relative;
  margin: 7px 0;
  padding-left: 8px;
  line-height: 1.6;
}
.api-doc .doc-ul > .doc-li::before {
  content: '';
  position: absolute;
  left: -18px;
  top: 10px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #409eff;
  opacity: 0.6;
}

/* ── Bold within lists → visual hierarchy ── */
.api-doc .doc-strong {
  font-weight: 600;
  color: #0b1c34;
}
.api-doc .doc-li .doc-strong {
  color: #0b3d6b;
  margin-right: 2px;
}
.api-doc .doc-li .doc-strong::after {
  content: '\a0';
}

/* ── Trap/Highlight warning text ── */
.api-doc .doc-trap {
  color: #cf222e;
  font-weight: 700;
  border-bottom: 2px solid rgba(207, 34, 46, 0.25);
  padding-bottom: 1px;
}

/* ── Code frame (syntax-highlighted blocks) ── */
.api-doc .code-frame {
  margin: 18px 0;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid #d0d7de;
  background: #0d1117;
}
.api-doc .code-frame-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 16px;
  background: #161b22;
  border-bottom: 1px solid #21262d;
}
.api-doc .code-frame-lang {
  font-size: 11.5px;
  color: #8b949e;
  text-transform: uppercase;
  letter-spacing: 0.6px;
  font-weight: 500;
}
.api-doc .code-frame-copy {
  background: none;
  border: 1px solid #30363d;
  color: #8b949e;
  font-size: 11.5px;
  padding: 2px 10px;
  border-radius: 5px;
  cursor: pointer;
  transition: all 0.15s;
  font-family: inherit;
}
.api-doc .code-frame-copy:hover {
  background: #238636;
  border-color: #2ea043;
  color: #fff;
}
.api-doc .code-frame-body {
  margin: 0;
  padding: 16px 18px;
  overflow-x: auto;
  font-size: 13px;
  line-height: 1.55;
  background: transparent;
}
.api-doc .code-frame-body code {
  background: none;
  padding: 0;
  color: #e6edf3;
  font-family: 'JetBrains Mono', 'Fira Code', 'SFMono-Regular', Consolas, monospace;
}

/* ── Mermaid diagram ── */
.api-doc .mermaid-wrapper {
  display: flex;
  justify-content: center;
  margin: 24px 0;
  padding: 24px 16px;
  background: #ffffff;
  border: 1px solid #d0d7de;
  border-radius: 12px;
  overflow-x: auto;
}
.api-doc .mermaid-error {
  color: #cf222e;
  padding: 12px;
  font-size: 13px;
}

/* ── Table ── */
.api-doc .table-scroll {
  overflow-x: auto;
  margin: 16px 0;
}
.api-doc .doc-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
}
.api-doc .doc-table th,
.api-doc .doc-table td {
  border: 1px solid #d0d7de;
  padding: 10px 14px;
  text-align: left;
}
.api-doc .doc-table th {
  background: #f6f8fa;
  font-weight: 600;
  color: #0b1c34;
}
.api-doc .doc-table tr:nth-child(even) {
  background: #fafbfc;
}

/* ── Horizontal rule ── */
.api-doc .doc-hr {
  border: none;
  border-top: 1px solid #d0d7de;
  margin: 32px 0;
}

/* ── Links ── */
.api-doc a {
  color: #0969da;
  text-decoration: none;
  font-weight: 500;
}
.api-doc a:hover {
  text-decoration: underline;
}

/* ── Images ── */
.api-doc img {
  max-width: 100%;
  border-radius: 8px;
  border: 1px solid #d0d7de;
}
</style>
