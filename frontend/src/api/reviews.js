import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 15000,
})

// 工作台一屏数据（单据 + 规则 + 凭证 + 复核 + 审计）
export function getWorkbench(docId) {
  return http.get(`/reviews/${docId}/workbench`)
}

// 标记风险项：pending / confirmed / ignored
export function updateRuleStatus(resultId, data) {
  return http.post(`/reviews/rule-results/${resultId}/status`, data)
}

// 录入复核批注
export function addReviewComment(docId, data) {
  return http.post(`/reviews/${docId}/comments`, data)
}

// 切换为复核中
export function startReview(docId, actor = currentActor()) {
  return http.post(`/reviews/${docId}/start-review`, null, { params: { actor } })
}

// 终审：approve / return / reject
export function decide(docId, data) {
  return http.post(`/reviews/${docId}/decision`, data)
}

// 审计轨迹
export function getAudit(docId) {
  return http.get(`/reviews/${docId}/audit`)
}
