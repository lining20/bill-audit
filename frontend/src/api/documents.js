import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 10000,
})

export const listDocuments = (params) => http.get('/documents', { params })
export const getDocument = (id) => http.get(`/documents/${id}`)
export const createDocument = (data, actor) =>
  http.post('/documents', data, actor ? { params: { actor } } : undefined)
export const updateDocument = (id, data, actor) =>
  http.put(`/documents/${id}`, data, actor ? { params: { actor } } : undefined)
export const changeStatus = (id, data) => http.post(`/documents/${id}/actions`, data)
export const addItem = (id, data) => http.post(`/documents/${id}/items`, data)
export const updateItem = (id, itemId, data) =>
  http.put(`/documents/${id}/items/${itemId}`, data)
export const removeItem = (id, itemId) =>
  http.delete(`/documents/${id}/items/${itemId}`)
