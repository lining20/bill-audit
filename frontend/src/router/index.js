import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'
import { canAccess, identity, MENUS } from '../stores/identity'
import HealthView from '../views/HealthView.vue'
import DocumentListView from '../views/DocumentListView.vue'
import DocumentDetailView from '../views/DocumentDetailView.vue'
import ReviewWorkbenchView from '../views/ReviewWorkbenchView.vue'
import ReviewQueueView from '../views/ReviewQueueView.vue'
import ReportCenterView from '../views/ReportCenterView.vue'
import DashboardView from '../views/DashboardView.vue'
import ConfigView from '../views/ConfigView.vue'

const routes = [
  { path: '/', redirect: () => identity.home },
  { path: '/health', name: 'health', component: HealthView },
  { path: '/dashboard', name: 'dashboard', component: DashboardView },
  { path: '/documents', name: 'documents', component: DocumentListView },
  { path: '/documents/:id', name: 'document-detail', component: DocumentDetailView },
  { path: '/review', name: 'review-queue', component: ReviewQueueView },
  { path: '/review/:id', name: 'review-workbench', component: ReviewWorkbenchView },
  { path: '/rules', name: 'rules-config', component: ConfigView },
  { path: '/reports', name: 'reports', component: ReportCenterView },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 演示用的菜单级拦截：当前身份无权访问的页面直接回到它的落地页。
// 注意这是前端可见性控制，后端并未鉴权，不能当作安全边界。
router.beforeEach((to) => {
  if (canAccess(to.path)) return true
  if (to.path === identity.home) return true
  const labelOf = (path) => {
    const hit = MENUS.find((menu) => path === menu.path || path.startsWith(`${menu}/`))
    return hit ? hit.label : path
  }
  const homeLabel = MENUS.find((menu) => menu.path === identity.home)?.label || '首页'
  ElMessage.warning(`${identity.role}无权访问「${labelOf(to.path)}」，已回到${homeLabel}`)
  return identity.home
})

export default router
