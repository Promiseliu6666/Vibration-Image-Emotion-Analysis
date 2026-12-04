import request from '@/utils/request'

const api = (path = '', method = 'get', data, params, timeout = 30000) => request({
  url: `/industrial/process-documents${path}`, method, data, params, timeout, silent: true,
  headers: { repeatSubmit: false }
})

export const getConfig = () => api('/config')
export const listJobs = processId => api('', 'get', undefined, { process_id: processId })
export const createJob = data => api('', 'post', data)
export const getJob = id => api(`/${id}`)
export const generateJob = (id, data) => api(`/${id}/generate`, 'post', data, undefined, 180000)
export const saveJob = (id, data) => api(`/${id}/save`, 'post', data, undefined, 90000)
