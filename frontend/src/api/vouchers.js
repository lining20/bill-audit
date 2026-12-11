import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 120000,
})

const formHeaders = { headers: { 'Content-Type': 'multipart/form-data' } }

export const uploadVoucher = (documentId, file, pageCount = 1) => {
  const fd = new FormData()
  fd.append('document_id', documentId)
  fd.append('file', file)
  fd.append('page_count', String(pageCount))
  return http.post('/vouchers/upload', fd, formHeaders)
}

export const listVouchers = (documentId) =>
  http.get(`/vouchers/document/${documentId}`)

export const parseVoucher = (voucherId) =>
  http.post(`/vouchers/${voucherId}/parse`)

export const deleteVoucher = (voucherId) =>
  http.delete(`/vouchers/${voucherId}`)

export const voucherFileUrl = (voucherId) => `/api/vouchers/${voucherId}/file`

export const prefillFromImage = (file) => {
  const fd = new FormData()
  fd.append('file', file)
  return http.post('/vouchers/prefill', fd, formHeaders)
}
