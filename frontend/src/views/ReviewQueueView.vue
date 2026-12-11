<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>审核工作台 · 待审队列</h2>
        <p class="subtitle">财务初审员/主管的待办入口，点击进入三栏协同审核</p>
      </div>
      <el-select v-model="status" size="small" style="width: 130px" @change="load">
        <el-option label="待审" value="submitted" />
        <el-option label="复核中" value="reviewing" />
        <el-option label="已通过" value="approved" />
        <el-option label="已驳回" value="rejected" />
        <el-option label="已退回" value="returned" />
      </el-select>
    </div>

    <el-table :data="rows" v-loading="loading" size="small" border style="width: 100%">
      <el-table-column prop="doc_no" label="单据编号" width="150" />
      <el-table-column label="类型" width="120">
        <template #default="{ row }">{{ typeLabel(row.doc_type) }}</template>
      </el-table-column>
      <el-table-column prop="department" label="部门" width="90" />
      <el-table-column prop="applicant" label="申请人" width="90" />
      <el-table-column label="金额" width="130" align="right">
        <template #default="{ row }">¥{{ money(row.amount) }}</template>
      </el-table-column>
      <el-table-column label="风险" width="80" align="center">
        <template #default="{ row }">
          <el-tag :type="levelType(row.risk_level)" size="small">{{ levelLabel(row.risk_level) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="90" align="center">
        <template #default="{ row }">
          <el-tag :type="statusType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" min-width="160">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click="open(row)">进入审核</el-button>
          <el-button link size="small" @click="$router.push(`/documents/${row.id}`)">单据详情</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="pager">共 {{ total }} 条 · 第 {{ page }} 页</div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { listDocuments } from '../api/documents'

const router = useRouter()
const status = ref('submitted')
const rows = ref([])
const total = ref(0)
const page = ref(1)
const loading = ref(false)

const typeOptions = {
  payment: '对公付款单', advance: '预付款单', batch_payment: '批量付款单',
  expense: '费用报销单', travel: '差旅报销单',
}
const typeLabel = (v) => typeOptions[v] || v
const money = (v) => Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
const levelType = (l) => ({ high: 'danger', medium: 'warning', low: 'info', unverified: 'info', none: 'success' }[l] || 'info')
const levelLabel = (l) => ({ high: '高风险', medium: '中风险', low: '低风险', unverified: '未核对', none: '无风险' }[l] || l)
const statusType = (s) => ({ submitted: 'primary', reviewing: 'info', approved: 'success', rejected: 'danger', returned: 'warning' }[s] || 'info')
const statusLabel = (s) => ({ submitted: '待审', reviewing: '复核中', approved: '已通过', rejected: '已驳回', returned: '已退回' }[s] || s)

async function load() {
  loading.value = true
  try {
    const { data } = await listDocuments({ status: status.value, page: page.value, page_size: 50 })
    rows.value = data.items
    total.value = data.total
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '加载待审队列失败')
  } finally {
    loading.value = false
  }
}

function open(row) {
  router.push({ name: 'review-workbench', params: { id: row.id } })
}

onMounted(load)
</script>

<style scoped>
.page { padding: 20px 0; }
.page-head { display: flex; align-items: flex-start; justify-content: space-between; margin-bottom: 16px; }
h2 { margin: 0 0 4px; font-size: 18px; font-weight: 500; }
.subtitle { margin: 0; font-size: 13px; color: var(--el-text-color-secondary); }
.pager { margin-top: 12px; font-size: 12px; color: var(--el-text-color-secondary); }
</style>
