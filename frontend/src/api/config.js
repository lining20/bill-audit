import axios from 'axios'
import { currentActor } from '../stores/identity'

const http = axios.create({ baseURL: '/api', timeout: 30000 })

export const getOverview = () => http.get('/config/overview')
export const getConfigs = () => http.get('/config/rules')
export const updateConfig = (key, configValue, actor = currentActor()) =>
  http.put(`/config/rules/${key}`, { config_value: String(configValue), actor })
export const getConfigAudit = (limit = 50) => http.get('/config/audit', { params: { limit } })

export const listCatalog = (kind) => http.get(`/config/${kind}`)
export const createCatalogRow = (kind, data, actor = currentActor()) =>
  http.post(`/config/${kind}`, { data, actor })
export const updateCatalogRow = (kind, id, data, actor = currentActor()) =>
  http.put(`/config/${kind}/${id}`, { data, actor })
export const deleteCatalogRow = (kind, id, actor = currentActor()) =>
  http.delete(`/config/${kind}/${id}`, { params: { actor } })
