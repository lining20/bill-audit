import axios from 'axios'

const http = axios.create({ baseURL: '/api', timeout: 30000 })

export const getDashboardSummary = () => http.get('/dashboard/summary')
