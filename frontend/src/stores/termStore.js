import { defineStore } from 'pinia'
import { ref } from 'vue'
import { getTermDictionary } from '../api/project'

export const useTermStore = defineStore('terms', () => {
  const terms = ref([])
  const loaded = ref(false)

  async function fetchTerms() {
    if (loaded.value) return
    try {
      const data = await getTermDictionary()
      terms.value = (data || []).map(t => ({
        keyword: t.termKeyword,
        definition: t.definition,
      }))
      loaded.value = true
    } catch (err) {
      console.warn('术语词典加载失败:', err)
    }
  }

  function interceptTerms(html) {
    if (!terms.value.length || !html) return html

    const sorted = [...terms.value].sort((a, b) => b.keyword.length - a.keyword.length)

    const tagRe = /(<[^>]+>)/g
    const parts = html.split(tagRe)

    return parts.map((part, idx) => {
      if (idx % 2 === 1) return part

      let text = part
      for (const term of sorted) {
        const escaped = term.keyword.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
        const re = new RegExp(escaped, 'g')
        text = text.replace(re, `<span class="dict-tooltip" data-desc="${_escapeAttr(term.definition)}">${term.keyword}</span>`)
      }
      return text
    }).join('')
  }

  function _escapeAttr(str) {
    return (str || '')
      .replace(/&/g, '&amp;')
      .replace(/"/g, '&quot;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
  }

  return { terms, loaded, fetchTerms, interceptTerms }
})
