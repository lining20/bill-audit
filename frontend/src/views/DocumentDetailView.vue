<template>
  <div class="page">
    <div class="head">
      <el-button size="small" @click="$router.back()">返回台账</el-button>
      <h2>{{ doc?.doc_no || '单据详情' }}</h2>
      <el-button size="small" class="diff-btn" @click="openDiff">版本对比</el-button>
    </div>

    <el-card v-loading="loading" shadow="never">
      <el-descriptions :column="2" border size="small">
        <el-descriptions-item label="单据类型">{{ typeLabel(doc?.doc_type) }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{ doc?.status }}</el-descriptions-item>
        <el-descriptions-item label="申请人">{{ doc?.applicant }}</el-descriptions-item>
        <el-descriptions-item label="所属部门">{{ doc?.department }}</el-descriptions-item>
        <el-descriptions-item label="收款单位">{{ doc?.payee }}</el-descriptions-item>
        <el-descriptions-item label="申报金额">¥{{ money(doc?.amount) }} {{ doc?.currency }}</el-descriptions-item>
        <el-descriptions-item label="申请事由">{{ doc?.subject || '-' }}</el-descriptions-item>
        <el-descriptions-item label="合同编号">{{ doc?.extra?.contract_no || '-' }}</el-descriptions-item>
        <el-descriptions-item label="风险等级">
          <el-tag :type="riskType(doc?.risk_level)" size="small">{{ riskLabel(doc?.risk_level) }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="提交时间">{{ doc?.submitted_at?.slice(0, 19) || '-' }}</el-descriptions-item>
      </el-descriptions>

      <h3 class="section-title">支出明细</h3>
      <el-table :data="doc?.items || []" size="small" border>
        <el-table-column prop="name" label="费用项" />
        <el-table-column prop="spec" label="规格" />
        <el-table-column prop="quantity" label="数量" width="90" />
        <el-table-column prop="unit_price" label="单价" width="120" align="right" />
        <el-table-column label="小计" width="130" align="right">
          <template #default="{ row }">¥{{ money(row.amount) }}</template>
        </el-table-column>
      </el-table>

      <div class="total">明细合计：¥{{ money(itemsTotal) }}</div>
    </el-card>

    <el-card shadow="never" class="voucher-section">
      <RuleResultPanel
        :document-id="doc?.id"
        :risk-level="doc?.risk_level"
        @evaluated="onEvaluated"
      />
    </el-card>

    <el-card shadow="never" class="voucher-section">
      <VoucherPanel :document-id="doc?.id" />
    </el-card>

    <!-- P1-03 单据快照 diff -->
    <el-drawer v-model="diffOpen" title="单据版本对比" size="56%" @open="loadSnapshots">
      <div class="diff-picker">
        <span>对比版本</span>
        <el-select v-model="fromVersion" placeholder="起始版本" style="width: 170px" size="small">
          <el-option v-for="s in snapshots" :key="s.version" :value="s.version"
                     :label="`V${s.version} · ${actionLabel(s.action)}`" />
        </el-select>
        <span>→</span>
        <el-select v-model="toVersion" placeholder="目标版本" style="width: 170px" size="small">
          <el-option v-for="s in snapshots" :key="s.version" :value="s.version"
                     :label="`V${s.version} · ${actionLabel(s.action)}`" />
        </el-select>
        <el-button size="small" type="primary" :disabled="!canDiff" @click="doDiff">开始对比</el-button>
      </div>
      <div v-if="snapshots.length" class="snapshot-list">
        <el-table :data="snapshots" size="small" border>
          <el-table-column label="版本" width="70" align="center">
            <template #default="{ row }">V{{ row.version }}</template>
          </el-table-column>
          <el-table-column label="动作" width="110">
            <template #default="{ row }">{{ actionLabel(row.action) }}</template>
          </el-table-column>
          <el-table-column prop="actor" label="操作人" width="120" />
          <el-table-column label="金额" width="120" align="right">
            <template #default="{ row }">¥{{ money(row.amount) }}</template>
          </el-table-column>
          <el-table-column label="时间" min-width="150">
            <template #default="{ row }">{{ fmt(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="指纹" min-width="120">
            <template #default="{ row }"><span class="fp">{{ row.fingerprint?.slice(0, 12) }}…</span></template>
          </el-table-column>
        </el-table>
      </div>
      <el-empty v-else description="暂无快照，建单 / 编辑 / 提交后自动生成" />

      <template v-if="diffResult">
        <div class="diff-summary">
          <el-tag :type="diffResult.changes.length ? 'warning' : 'success'" size="small">
            {{ diffResult.changes.length ? `发现 ${diffResult.changes.length} 处变更` : '两个版本内容一致' }}
          </el-tag>
          <span class="diff-meta">
            V{{ diffResult.from.version }} ({{ actionLabel(diffResult.from.action) }}) →
            V{{ diffResult.to.version }} ({{ actionLabel(diffResult.to.action) }})
          </span>
        </div>
        <el-table :data="diffResult.changes" size="small" border>
          <el-table-column prop="label" label="变更项" width="180" />
          <el-table-column label="变更前" min-width="180">
            <template #default="{ row }"><span class="old">{{ display(row.before) }}</span></template>
          </el-table-column>
          <el-table-column label="变更后" min-width="180">
            <template #default="{ row }"><span class="new">{{ display(row.after) }}</span></template>
          </el-table-column>
          <el-table-column label="类型" width="90" align="center">
            <template #default="{ row }">
              <el-tag :type="kindType(row.kind)" size="small">{{ kindLabel(row.kind) }}</el-tag>
            </template>
          </el-table-column>
        </el-table>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getDocument } from '../api/documents'
import { getSnapshots, diffSnapshots } from '../api/documentsEnhance'
import VoucherPanel from '../components/VoucherPanel.vue'
import RuleResultPanel from '../components/RuleResultPanel.vue'

const route = useRoute()
const doc = ref(null)
const loading = ref(false)
const typeOptions = {
  payment: '对公付款单', advance: '预付款单', batch_payment: '批量付款单',
  expense: '费用报销单', travel: '差旅报销单',
}

function typeLabel(value) { return typeOptions[value] || value }
function riskType(level) {
  return { high: 'danger', medium: 'warning', low: 'info', unverified: 'info', none: 'success' }[level] || 'info'
}
function riskLabel(level) {
  return { high: '高风险', medium: '中风险', low: '低风险', unverified: '未核对（缺凭证）', none: '无风险' }[level] || level || '-'
}
function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
}
const itemsTotal = computed(() =>
  (doc.value?.items || []).reduce((sum, row) => sum + Number(row.amount || 0), 0)
)

onMounted(async () => {
  loading.value = true
  try {
    const { data } = await getDocument(route.params.id)
    doc.value = data
  } finally {
    loading.value = false
  }
})

function onEvaluated(level) {
  if (doc.value) doc.value.risk_level = level
}

const diffOpen = ref(false)
const snapshots = ref([])
const fromVersion = ref(null)
const toVersion = ref(null)
const diffResult = ref(null)
const canDiff = computed(() =>
  fromVersion.value !== null && toVersion.value !== null && fromVersion.value !== toVersion.value
)

const ACTION_LABELS = {
  create: '建单', update: '编辑', submit: '提交', resubmit: '重新提交',
  withdraw: '撤回', return: '退回补充', reject: '驳回', approve: '审批通过',
}
function actionLabel(a) { return ACTION_LABELS[a] || a }
function fmt(s) {
  if (!s) return '-'
  const d = new Date(s)
  return isNaN(d.getTime()) ? s : d.toLocaleString('zh-CN', { hour12: false })
}
function display(v) {
  if (v === null || v === undefined) return '—'
  return typeof v === 'object' ? JSON.stringify(v) : String(v)
}
function kindType(k) { return { added: 'success', removed: 'danger', changed: 'warning' }[k] || 'info' }
function kindLabel(k) { return { added: '新增', removed: '删除', changed: '修改' }[k] || k }

function openDiff() { diffOpen.value = true }
async function loadSnapshots() {
  diffResult.value = null
  try {
    const { data } = await getSnapshots(route.params.id)
    snapshots.value = data
    if (data.length >= 2) {
      fromVersion.value = data[0].version
      toVersion.value = data[data.length - 1].version
    } else if (data.length === 1) {
      fromVersion.value = data[0].version
      toVersion.value = null
    } else {
      fromVersion.value = null
      toVersion.value = null
    }
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '快照加载失败')
  }
}
async function doDiff() {
  try {
    const { data } = await diffSnapshots(route.params.id, fromVersion.value, toVersion.value)
    diffResult.value = data
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '对比失败')
  }
}
</script>

<style scoped>
.page { padding: 20px 0; }
.head { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
h2 { margin: 0; font-size: 18px; font-weight: 500; }
.section-title { margin: 20px 0 10px; font-size: 14px; font-weight: 500; }
.total { margin-top: 12px; text-align: right; font-size: 14px; font-weight: 500; }
.voucher-section { margin-top: 16px; }
.diff-btn { margin-left: auto; }
.diff-picker { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; font-size: 12px; }
.snapshot-list { margin-bottom: 18px; }
.fp { font-family: monospace; font-size: 11px; color: var(--el-text-color-secondary); }
.diff-summary { display: flex; align-items: center; gap: 12px; margin: 16px 0 10px; }
.diff-meta { font-size: 11px; color: var(--el-text-color-secondary); }
.old { color: var(--el-color-danger); text-decoration: line-through; }
.new { color: var(--el-color-success); font-weight: 500; }
</style>
