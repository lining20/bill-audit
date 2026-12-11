import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 8000,
})

export const getHealth = () => http.get('/health')
export const getDbHealth = () => http.get('/health/db')
export const getConfigHealth = () => http.get('/health/config')
