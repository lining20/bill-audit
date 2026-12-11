/**
 * 演示用身份模块（方案 A：身份切换器）。
 *
 * 说明：这里只解决「我是谁」在前端的表达，用于演示不同角色的视角与操作留痕。
 * 后端尚未做鉴权，actor 仍是「自报家门」，不能当作安全边界。
 */
import { computed, reactive } from 'vue'

const STORAGE_KEY = 'bill-audit.identity'

export const MENUS = [
  { path: '/dashboard', label: '风控总览' },
  { path: '/documents', label: '单据台账' },
  { path: '/review', label: '审核工作台' },
  { path: '/rules', label: '规则配置' },
  { path: '/reports', label: '报告中心' },
  { path: '/health', label: '系统健康' },
]

export const IDENTITIES = [
  {
    key: 'applicant',
    name: '张三',
    role: '申请人',
    dept: '销售部',
    actor: '张三（申请人）',
    home: '/documents',
    menus: ['/documents'],
    duty: '建单、上传凭证、提交、退回后补充重提',
  },
  {
    key: 'reviewer',
    name: '陈静',
    role: '财务初审',
    dept: '财务部',
    actor: '陈静（财务初审）',
    home: '/review',
    menus: ['/dashboard', '/documents', '/review', '/reports'],
    duty: '接单、核验规则命中、批注、退回补充或驳回',
  },
  {
    key: 'manager',
    name: '赵敏',
    role: '财务主管',
    dept: '财务部',
    actor: '赵敏（财务主管）',
    home: '/dashboard',
    menus: ['/dashboard', '/documents', '/review', '/reports'],
    duty: '终审通过、退回或驳回，签发风险报告',
  },
  {
    key: 'admin',
    name: '周涛',
    role: '系统管理员',
    dept: '信息部',
    actor: '周涛（管理员）',
    home: '/rules',
    menus: ['/dashboard', '/documents', '/rules', '/health'],
    duty: '维护规则阈值、费用标准、市场基准价与供应商名录',
  },
]

function readStored() {
  try {
    const key = localStorage.getItem(STORAGE_KEY)
    return IDENTITIES.find((item) => item.key === key) || IDENTITIES[0]
  } catch {
    return IDENTITIES[0]
  }
}

export const identity = reactive({ ...readStored() })

export const identityTag = computed(() => `${identity.name} · ${identity.role}`)

export const visibleMenus = computed(() =>
  MENUS.filter((menu) => identity.menus.includes(menu.path)),
)

export function currentActor() {
  return identity.actor
}

export function canAccess(path) {
  return identity.menus.some((menu) => path === menu || path.startsWith(`${menu}/`))
}

export function switchIdentity(key) {
  const next = IDENTITIES.find((item) => item.key === key)
  if (!next || next.key === identity.key) return false
  Object.assign(identity, next)
  try {
    localStorage.setItem(STORAGE_KEY, next.key)
  } catch {
    /* 隐私模式下 localStorage 可能不可写，忽略即可 */
  }
  return true
}
