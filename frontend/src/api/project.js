import axios from 'axios'

const request = axios.create({
  baseURL: '/api/v1',
  timeout: 30000,
})

request.interceptors.response.use(
  (response) => {
    const res = response.data
    if (res.code === 200 || res.code === 0) {
      return res.data
    }
    return Promise.reject(new Error(res.message || '请求失败'))
  },
  (error) => {
    return Promise.reject(error)
  }
)

export function uploadZip(file, action = 'new') {
  const formData = new FormData()
  formData.append('file', file)
  return request.post('/projects/import/local', formData, {
    params: { action },
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export function importFromGitHub(repoUrl, action = 'new') {
  return request.post('/projects/import/github', { repoUrl }, { params: { action } })
}

export function queryProgress(projectId) {
  return request.get(`/projects/tasks/${projectId}/progress`)
}

export function getDocTree(projectId) {
  return request.get(`/projects/${projectId}/docs/tree`)
}

export function getDocContent(projectId, path) {
  return request.get(`/projects/${projectId}/docs/content`, { params: { path } })
}

export function getProjectList() {
  return request.get('/projects/list')
}

export function deleteProject(projectId) {
  return request.delete(`/projects/${projectId}`)
}

export function getProjectFiles(projectId) {
  return request.get(`/projects/${projectId}/files`)
}

export function getFileDetail(projectId, filePath) {
  return request.get(`/projects/${projectId}/files/detail`, { params: { filePath } })
}

export function getTermDictionary() {
  return request.get('/terms')
}

export function generateSseToken(projectId) {
  return request.post(`/projects/${projectId}/generate-token`)
}
