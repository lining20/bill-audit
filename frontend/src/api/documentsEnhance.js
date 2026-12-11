import axios from 'axios'

const http = axios.create({ baseURL: '/api', timeout: 30000 })

export const batchImport = (payload) => http.post('/documents/batch-import', payload)
export const getSnapshots = (docId) => http.get(`/documents/${docId}/snapshots`)
export const diffSnapshots = (docId, fromVersion, toVersion) =>
  http.get(`/documents/${docId}/diff`, {
    params: { from_version: fromVersion, to_version: toVersion },
  })
