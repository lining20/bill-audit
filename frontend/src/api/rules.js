import axios from 'axios'

const http = axios.create({ baseURL: '/api', timeout: 30000 })

export const evaluateRules = (docId) => http.post(`/rules/evaluate/${docId}`)
export const getRuleResults = (docId) => http.get(`/rules/results/${docId}`)
