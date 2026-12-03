import request from '@/utils/request'

export const getKnowledgeCatalog = () => request({ url: '/knowledge/catalog', method: 'get', silent: true })
export const listKnowledgeDocuments = () => request({ url: '/knowledge/documents', method: 'get', silent: true })
export const getKnowledgeDocument = id => request({ url: `/knowledge/documents/${id}`, method: 'get', silent: true })
export const uploadKnowledgeDocument = data => request({
  url: '/knowledge/documents', method: 'post', data, timeout: 90000, silent: true,
  headers: { 'Content-Type': 'multipart/form-data', repeatSubmit: false }
})
export const actOnKnowledgeDocument = (id, data) => request({ url: `/knowledge/documents/${id}/action`, method: 'post', data, silent: true })
export const askKnowledge = data => request({ url: '/knowledge/ask', method: 'post', data, timeout: 90000, silent: true })
