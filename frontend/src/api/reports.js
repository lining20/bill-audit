import axios from 'axios'
import { currentActor } from '../stores/identity'

const http = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

export function listReports(docId) {
  return http.get('/reports', { params: docId ? { doc_id: docId } : {} })
}

export function getReport(id) {
  return http.get(`/reports/${id}`)
}

export function generateReport(docId, actor = currentActor()) {
  return http.post(`/reports/generate/${docId}`, null, { params: { actor } })
}

export function getAuditTrail(docId) {
  return http.get(`/reports/audit/${docId}`)
}

export function reportPreviewUrl(id) {
  return `/api/reports/${id}/preview`
}

export function reportPdfUrl(id) {
  return `/api/reports/${id}/pdf`
}

export function reportExcelUrl(id) {
  return `/api/reports/${id}/excel`
}
