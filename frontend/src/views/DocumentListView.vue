<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>单据台账与管理</h2>
        <p class="subtitle">五类业务单据的全生命周期管理</p>
      </div>
      <div class="actions">
        <el-button v-if="canEdit" size="small" @click="openImport">批量导入</el-button>
        <el-button v-if="canEdit" size="small" type="primary" @click="openCreate">新建单据</el-button>
      </div>
    </div>

    <div class="filters">
      <el-input v-model="filters.doc_no" placeholder="单据编号" style="width: 140px" clearable />
      <el-select v-model="filters.doc_type" placeholder="全部类型" style="width: 130px" clearable>
        <el-option v-for="t in typeOptions" :key="t.value" :label="t.label" :value="t.value" />
      </el-select>
      <el-select v-model="filters.department" placeholder="全部部门" style="width: 120px" clearable>
        <el-option v-for="d in departments" :key="d" :label="d" :value="d" />
      </el-select>
      <el-input v-model="filters.min_amount" placeholder="最小金额" style="width: 110px" clearable />
      <el-input v-model="filters.max_amount" placeholder="最大金额" style="width: 110px" clearable />
      <el-select v-model="filters.risk_level" placeholder="全部风险" style="width: 110px" clearable>
        <el-option label="高风险" value="high" />
        <el-option label="中风险" value="medium" />
        <el-option label="低风险" value="low" />
        <el-option label="未核对" value="unverified" />
        <el-option label="无风险" value="none" />
      </el-select>
      <el-select v-model="filters.status" placeholder="全部状态" style="width: 110px" clearable>
        <el-option label="草稿" value="draft" />
        <el-option label="待审" value="submitted" />
        <el-option label="复核中" value="reviewing" />
        <el-option label="已退回" value="returned" />
        <el-option label="已通过" value="approved" />
        <el-option label="已驳回" value="rejected" />
        <el-option label="已作废" value="void" />
      </el-select>
      <el-button size="small" type="primary" @click="load(1)">查询</el-button>
      <el-button size="small" @click="reset">重置</el-button>
    </div>

    <el-table :data="rows" v-loading="loading" size="small" border style="width: 100%">
      <el-table-column prop="doc_no" label="单据编号" width="140" />
      <el-table-column label="类型" width="110">
        <template #default="{ row }">{{ typeLabel(row.doc_type) }}</template>
      </el-table-column>
      <el-table-column prop="department" label="部门" width="90" />
      <el-table-column label="金额" width="130" align="right">
        <template #default="{ row }">¥{{ money(row.amount) }}</template>
      </el-table-column>
      <el-table-column label="风险" width="76" align="center">
        <template #default="{ row }">
          <el-tag :type="riskType(row.risk_level)" size="small">{{ riskLabel(row.risk_level) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="90" align="center">
        <template #default="{ row }">
          <el-tag :type="statusType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" min-width="200">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
          <el-button
            v-if="canReview && ['submitted', 'reviewing'].includes(row.status)"
            link type="danger" size="small" @click="openReview(row)"
          >审核</el-button>
          <el-button v-if="canEdit && row.status === 'draft'" link size="small" @click="openEdit(row)">编辑</el-button>
          <el-button v-if="canEdit && row.status === 'draft'" link type="success" size="small" @click="act(row, 'submit')">提交</el-button>
          <el-button v-if="canEdit && row.status === 'submitted'" link size="small" @click="act(row, 'withdraw')">撤回</el-button>
          <el-button v-if="canEdit && ['draft', 'submitted'].includes(row.status)" link type="danger" size="small" @click="act(row, 'void')">作废</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="pager">
      <span>共 {{ total }} 条 · 第 {{ page }} / {{ Math.max(1, Math.ceil(total / pageSize)) }} 页</span>
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :total="total"
        layout="prev, pager, next"
        small
        @current-change="load"
      />
    </div>

    <DocumentDrawer v-model="drawerOpen" :doc="editing" @saved="load(page)" />

    <!-- P1-02 批量导入 -->
    <el-dialog v-model="importOpen" title="批量导入单据" width="680px">
      <el-alert type="info" :closable="false" class="import-tip">
        <template #title>粘贴 CSV 文本（首行为表头），每行生成一张草稿单据；单行格式错误不影响其他行。</template>
      </el-alert>
      <div class="import-toolbar">
        <el-button size="small" @click="fillTemplate">填入示例模板</el-button>
        <span class="import-cols">必填列：doc_type, applicant, department, payee, amount</span>
      </div>
      <el-input v-model="importText" type="textarea" :rows="9" placeholder="doc_type,applicant,department,payee,amount,currency,subject,item_name,item_amount" />
      <div v-if="importResult" class="import-result">
        <el-alert :type="importResult.failed ? 'warning' : 'success'" :closable="false">
          <template #title>
            共 {{ importResult.total }} 行，成功 {{ importResult.created }} 张，失败 {{ importResult.failed }} 行
          </template>
        </el-alert>
        <div v-if="importResult.errors?.length" class="import-errors">
          <div v-for="e in importResult.errors" :key="e.row">第 {{ e.row }} 行：{{ e.error }}</div>
        </div>
      </div>
      <template #footer>
        <el-button @click="importOpen = false">关闭</el-button>
        <el-button type="primary" :loading="importing" @click="doImport">开始导入</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { listDocuments, changeStatus } from '../api/documents'
import { batchImport } from '../api/documentsEnhance'
import { currentActor, identity } from '../stores/identity'
import DocumentDrawer from '../components/DocumentDrawer.vue'

const router = useRouter()
const canEdit = computed(() => ['applicant', 'admin'].includes(identity.key))
const canReview = computed(() => ['reviewer', 'manager'].includes(identity.key))
const typeOptions = [
  { value: 'payment', label: '对公付款单' },
  { value: 'advance', label: '预付款单' },
  { value: 'batch_payment', label: '批量付款单' },
  { value: 'expense', label: '费用报销单' },
  { value: 'travel', label: '差旅报销单' },
]
const departments = ['市场部', '销售部', '技术部', '采购部', '财务部']

const filters = reactive({
  doc_no: '', doc_type: '', department: '', min_amount: '',
  max_amount: '', risk_level: '', status: '',
})
const rows = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const drawerOpen = ref(false)
const editing = ref(null)
const importOpen = ref(false)
const importText = ref('')
const importing = ref(false)
const importResult = ref(null)

function money(value) {
  return Number(value || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
}

function typeLabel(value) {
  return typeOptions.find((t) => t.value === value)?.label || value
}

function riskType(level) {
  return { high: 'danger', medium: 'warning', low: 'info', unverified: 'info', none: 'success' }[level] || 'info'
}

function riskLabel(level) {
  return { high: '高', medium: '中', low: '低', unverified: '未核对', none: '无' }[level] || level
}

function statusType(status) {
  return {
    draft: 'info', submitted: 'primary', reviewing: 'info', returned: 'warning',
    approved: 'success', rejected: 'danger', void: 'info',
  }[status] || 'info'
}

function statusLabel(status) {
  return {
    draft: '草稿', submitted: '待审', reviewing: '复核中', returned: '已退回',
    approved: '已通过', rejected: '已驳回', void: '已作废',
  }[status] || status
}

async function load(targetPage = page.value) {
  loading.value = true
  page.value = targetPage
  try {
    const params = { page: page.value, page_size: pageSize.value }
    Object.entries(filters).forEach(([key, value]) => {
      if (value !== '' && value !== null && value !== undefined) params[key] = value
    })
    const { data } = await listDocuments(params)
    rows.value = data.items
    total.value = data.total
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '加载单据失败')
  } finally {
    loading.value = false
  }
}

function reset() {
  Object.keys(filters).forEach((key) => { filters[key] = '' })
  load(1)
}

function openCreate() {
  editing.value = null
  drawerOpen.value = true
}

function openEdit(row) {
  editing.value = row
  drawerOpen.value = true
}

function openDetail(row) {
  router.push({ name: 'document-detail', params: { id: row.id } })
}

function openReview(row) {
  router.push({ name: 'review-workbench', params: { id: row.id } })
}

async function act(row, action) {
  const labels = { submit: '提交', withdraw: '撤回', void: '作废' }
  try {
    await changeStatus(row.id, { action, actor: currentActor() })
    ElMessage.success(`${labels[action]}成功`)
    load(page.value)
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || `${labels[action]}失败`)
  }
}

const IMPORT_TEMPLATE = `doc_type,applicant,department,payee,amount,currency,subject,item_name,item_amount
expense,张三,销售部,某某酒店,3200,CNY,差旅住宿,住宿费,3200
payment,李四,市场部,某供应商,15800,CNY,推广物料,物料费,15800
travel,王五,技术部,某航司,2400,CNY,出差机票,交通费,2400`

function openImport() {
  importOpen.value = true
  importResult.value = null
  if (!importText.value) importText.value = IMPORT_TEMPLATE
}
function fillTemplate() { importText.value = IMPORT_TEMPLATE }
async function doImport() {
  if (!importText.value.trim()) {
    ElMessage.warning('请先粘贴 CSV 内容')
    return
  }
  importing.value = true
  try {
    const { data } = await batchImport({ csv: importText.value, actor: currentActor() })
    importResult.value = data
    ElMessage.success(`导入完成：成功 ${data.created} 张，失败 ${data.failed} 行`)
    load(1)
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '导入失败')
  } finally {
    importing.value = false
  }
}

onMounted(() => load(1))
</script>

<style scoped>
.import-tip { margin-bottom: 12px; }
.import-toolbar { display: flex; align-items: center; gap: 12px; margin-bottom: 8px; }
.import-cols { color: var(--el-text-color-secondary); font-size: 11px; }
.import-result { margin-top: 12px; }
.import-errors { margin-top: 8px; color: var(--el-color-danger); font-size: 11px; line-height: 1.8; }
.page { padding: 20px 0; }
.page-head {
  display: flex; align-items: flex-start; justify-content: space-between;
  gap: 12px; margin-bottom: 16px;
}
h2 { margin: 0 0 4px; font-size: 18px; font-weight: 500; }
.subtitle { margin: 0; font-size: 13px; color: var(--el-text-color-secondary); }
.actions { display: flex; gap: 8px; }
.filters { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
.pager {
  display: flex; align-items: center; justify-content: space-between;
  margin-top: 14px; font-size: 13px; color: var(--el-text-color-secondary);
}
</style>
