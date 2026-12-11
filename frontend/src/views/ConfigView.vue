<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>规则配置中心</h2>
        <p class="subtitle">阈值、费用标准、市场基准价、供应商名录可视化维护 · 改动后回工作台「重新评估」即生效</p>
      </div>
      <el-button size="small" :loading="loading" @click="loadAll">刷新</el-button>
    </div>

    <el-alert type="info" :closable="false" class="tip">
      <template #title>
        规则引擎运行时读取本页配置，<b>无需重启服务</b>。配置变更会写入审计轨迹，可在下方「变更审计」查看。
      </template>
    </el-alert>

    <el-tabs v-model="activeTab" type="border-card" class="tabs">
      <!-- 阈值配置 -->
      <el-tab-pane label="规则阈值" name="rules">
        <el-table :data="configs" size="small" border v-loading="loading">
          <el-table-column prop="label" label="配置项" width="210" />
          <el-table-column label="当前值" width="160">
            <template #default="{ row }">
              <template v-if="editing === row.config_key">
                <el-input v-model="editValue" size="small" :placeholder="inputHint(row)" />
              </template>
              <span v-else class="value-text">{{ displayValue(row) }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="description" label="说明" min-width="280" />
          <el-table-column label="类型" width="90" align="center">
            <template #default="{ row }">
              <el-tag size="small" type="info">{{ typeLabel(row.value_type) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="130" align="center">
            <template #default="{ row }">
              <template v-if="editing === row.config_key">
                <el-button link type="primary" size="small" @click="saveConfig(row)">保存</el-button>
                <el-button link size="small" @click="editing = ''">取消</el-button>
              </template>
              <el-button v-else link type="primary" size="small" @click="startEdit(row)">修改</el-button>
            </template>
          </el-table-column>
        </el-table>

        <div class="section-title">审批流节点（来自 approval_flow 配置，可在上表以 JSON 修改）</div>
        <el-table :data="flow" size="small" border>
          <el-table-column prop="node" label="节点" width="70" align="center" />
          <el-table-column prop="role" label="角色" width="180" />
          <el-table-column prop="action" label="动作" width="220" />
          <el-table-column prop="condition" label="触发条件" min-width="200" />
          <el-table-column prop="sla" label="时效" width="120" />
        </el-table>
      </el-tab-pane>

      <!-- 三张配置库 -->
      <el-tab-pane v-for="spec in catalogs" :key="spec.kind" :label="spec.label" :name="spec.kind">
        <div class="table-head">
          <span class="count">共 {{ rows[spec.kind]?.length || 0 }} 条</span>
          <el-button size="small" type="primary" @click="openCreate(spec)">新增{{ spec.label }}</el-button>
        </div>
        <el-table :data="rows[spec.kind] || []" size="small" border v-loading="catalogLoading[spec.kind]">
          <el-table-column
            v-for="col in spec.columns" :key="col.prop"
            :prop="col.prop" :label="col.label" :width="col.width" :min-width="col.minWidth"
          >
            <template #default="{ row }">
              <template v-if="col.prop === 'risk_tags'">
                <el-tag v-for="t in row.risk_tags || []" :key="t" size="small" type="danger" class="tag">{{ t }}</el-tag>
                <span v-if="!(row.risk_tags || []).length">—</span>
              </template>
              <template v-else-if="col.prop === 'account_changed'">
                <el-tag :type="row.account_changed ? 'danger' : 'success'" size="small">
                  {{ row.account_changed ? '已变更' : '正常' }}
                </el-tag>
              </template>
              <template v-else-if="col.money">¥{{ money(row[col.prop]) }}</template>
              <template v-else>{{ row[col.prop] ?? '—' }}</template>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="130" align="center" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="openEdit(spec, row)">编辑</el-button>
              <el-button link type="danger" size="small" @click="removeRow(spec, row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="!(rows[spec.kind] || []).length" class="empty-hint">暂无数据，点击右上角新增</div>
      </el-tab-pane>

      <!-- 变更审计 -->
      <el-tab-pane label="变更审计" name="audit">
        <el-table :data="audits" size="small" border v-loading="auditLoading">
          <el-table-column label="时间" width="170">
            <template #default="{ row }">{{ fmt(row.created_at) }}</template>
          </el-table-column>
          <el-table-column prop="actor" label="操作人" width="130" />
          <el-table-column prop="action" label="动作" width="180" />
          <el-table-column label="变更内容" min-width="320">
            <template #default="{ row }">
              <span class="audit-detail">{{ auditBrief(row.detail) }}</span>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="!audits.length" class="empty-hint">暂无配置变更记录</div>
      </el-tab-pane>
    </el-tabs>

    <!-- 新增/编辑对话框 -->
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="520px">
      <el-form :model="form" label-width="130px" size="small">
        <el-form-item v-for="f in currentFields" :key="f.prop" :label="f.label">
          <el-input v-if="f.type === 'textarea'" v-model="form[f.prop]" type="textarea" :rows="2" />
          <el-switch v-else-if="f.type === 'bool'" v-model="form[f.prop]" />
          <el-input v-else v-model="form[f.prop]" :placeholder="f.label" />
        </el-form-item>
        <p class="form-hint">金额类字段请输入数字；风险标签用逗号分隔多个值。</p>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveRow">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getOverview, getConfigAudit, updateConfig,
  listCatalog, createCatalogRow, updateCatalogRow, deleteCatalogRow,
} from '../api/config'

const activeTab = ref('rules')
const loading = ref(false)
const configs = ref([])
const flow = ref([])
const editing = ref('')
const editValue = ref('')
const audits = ref([])
const auditLoading = ref(false)
const rows = reactive({ standards: [], markets: [], suppliers: [] })
const catalogLoading = reactive({ standards: false, markets: false, suppliers: false })

const catalogs = [
  {
    kind: 'standards', label: '费用标准库', noun: '费用标准',
    columns: [
      { prop: 'department', label: '部门', width: 100 },
      { prop: 'city_level', label: '城市等级', width: 100 },
      { prop: 'staff_level', label: '职级', width: 100 },
      { prop: 'category', label: '费用类别', width: 110 },
      { prop: 'max_amount', label: '限额', width: 120, money: true },
      { prop: 'daily_allowance', label: '每日补贴', width: 120, money: true },
    ],
    fields: [
      { prop: 'department', label: '部门' }, { prop: 'city_level', label: '城市等级' },
      { prop: 'staff_level', label: '职级' }, { prop: 'category', label: '费用类别' },
      { prop: 'max_amount', label: '限额（元）' }, { prop: 'daily_allowance', label: '每日补贴（元）' },
    ],
  },
  {
    kind: 'markets', label: '市场基准价库', noun: '基准价',
    columns: [
      { prop: 'item_name', label: '品名', minWidth: 180 },
      { prop: 'spec', label: '规格', minWidth: 140 },
      { prop: 'lower_bound', label: '下限', width: 130, money: true },
      { prop: 'upper_bound', label: '上限', width: 130, money: true },
    ],
    fields: [
      { prop: 'item_name', label: '品名' }, { prop: 'spec', label: '规格' },
      { prop: 'lower_bound', label: '下限（元）' }, { prop: 'upper_bound', label: '上限（元）' },
    ],
  },
  {
    kind: 'suppliers', label: '供应商风险名录', noun: '供应商',
    columns: [
      { prop: 'supplier_name', label: '供应商名称', minWidth: 220 },
      { prop: 'operating_status', label: '存续状态', width: 120 },
      { prop: 'risk_tags', label: '风险标签', minWidth: 180 },
      { prop: 'account_changed', label: '账号变更', width: 110 },
    ],
    fields: [
      { prop: 'supplier_name', label: '供应商名称' },
      { prop: 'operating_status', label: '存续状态（normal/abnormal）' },
      { prop: 'risk_tags', label: '风险标签', type: 'textarea' },
      { prop: 'account_changed', label: '账号是否变更', type: 'bool' },
    ],
  },
]

const dialogVisible = ref(false)
const dialogTitle = ref('')
const saving = ref(false)
const form = reactive({})
let currentSpec = null
let editingId = null
const currentFields = ref([])

function money(v) { return Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 }) }
function fmt(s) {
  if (!s) return '-'
  const d = new Date(s)
  return isNaN(d.getTime()) ? s : d.toLocaleString('zh-CN', { hour12: false })
}
function typeLabel(t) { return { number: '数值', integer: '整数', json: 'JSON', string: '文本' }[t] || t }
function displayValue(row) {
  if (row.value_type === 'json') return JSON.stringify(row.config_value)
  return String(row.config_value)
}
function inputHint(row) { return row.value_type === 'json' ? '合法 JSON 数组或对象' : '请输入数值' }
function auditBrief(detail) {
  if (!detail) return ''
  const d = detail
  if (d.from !== undefined && d.to !== undefined) return `${d.label || ''}：${d.from} → ${d.to}`
  if (d.before && d.after) return `${d.label || ''}：已更新`
  if (d.before) return `${d.label || ''}：删除一条记录`
  if (d.after) return `${d.label || ''}：新增一条记录`
  return JSON.stringify(d).slice(0, 120)
}

function startEdit(row) {
  editing.value = row.config_key
  editValue.value = row.value_type === 'json'
    ? JSON.stringify(row.config_value, null, 2) : row.raw_value
}
async function saveConfig(row) {
  try {
    await updateConfig(row.config_key, editValue.value, '财务主管-赵敏')
    ElMessage.success(`「${row.label}」已更新，重新评估后生效`)
    editing.value = ''
    await loadAll()
  } catch (e) {
    ElMessage.error('保存失败：' + (e.response?.data?.detail || e.message))
  }
}

function openCreate(spec) {
  currentSpec = spec
  editingId = null
  currentFields.value = spec.fields
  dialogTitle.value = `新增${spec.noun}`
  Object.keys(form).forEach((k) => delete form[k])
  spec.fields.forEach((f) => { form[f.prop] = f.type === 'bool' ? false : '' })
  dialogVisible.value = true
}
function openEdit(spec, row) {
  currentSpec = spec
  editingId = row.id
  currentFields.value = spec.fields
  dialogTitle.value = `编辑${spec.noun}`
  Object.keys(form).forEach((k) => delete form[k])
  spec.fields.forEach((f) => {
    form[f.prop] = f.prop === 'risk_tags'
      ? (row.risk_tags || []).join(',')
      : (row[f.prop] ?? '')
  })
  dialogVisible.value = true
}
function buildPayload() {
  const data = {}
  currentSpec.fields.forEach((f) => {
    let v = form[f.prop]
    if (f.prop === 'risk_tags' && typeof v === 'string') {
      v = v.replace(/，/g, ',').split(',').map((s) => s.trim()).filter(Boolean)
    }
    if (f.type === 'bool') v = Boolean(v)
    if (v !== '' && v !== undefined) data[f.prop] = v
  })
  return data
}
async function saveRow() {
  saving.value = true
  try {
    if (editingId) await updateCatalogRow(currentSpec.kind, editingId, buildPayload(), '财务主管-赵敏')
    else await createCatalogRow(currentSpec.kind, buildPayload(), '财务主管-赵敏')
    ElMessage.success('已保存，重新评估后生效')
    dialogVisible.value = false
    await Promise.all([loadCatalog(currentSpec.kind), loadAudit()])
  } catch (e) {
    ElMessage.error('保存失败：' + (e.response?.data?.detail || e.message))
  } finally {
    saving.value = false
  }
}
async function removeRow(spec, row) {
  const name = row.supplier_name || row.item_name || row.category || '该记录'
  try {
    await ElMessageBox.confirm(`确定删除「${name}」？此操作会写入变更审计。`, '确认删除', { type: 'warning' })
  } catch { return }
  try {
    await deleteCatalogRow(spec.kind, row.id, '财务主管-赵敏')
    ElMessage.success('已删除')
    await Promise.all([loadCatalog(spec.kind), loadAudit()])
  } catch (e) {
    ElMessage.error('删除失败：' + (e.response?.data?.detail || e.message))
  }
}

async function loadCatalog(kind) {
  catalogLoading[kind] = true
  try {
    const { data } = await listCatalog(kind)
    rows[kind] = data
  } catch (e) {
    ElMessage.error('加载失败：' + (e.response?.data?.detail || e.message))
  } finally {
    catalogLoading[kind] = false
  }
}
async function loadAudit() {
  auditLoading.value = true
  try {
    const { data } = await getConfigAudit()
    audits.value = data
  } finally {
    auditLoading.value = false
  }
}
async function loadAll() {
  loading.value = true
  try {
    const { data } = await getOverview()
    configs.value = data.configs
    flow.value = Array.isArray(data.approval_flow) ? data.approval_flow : []
    await Promise.all([...catalogs.map((s) => loadCatalog(s.kind)), loadAudit()])
  } catch (e) {
    ElMessage.error('配置加载失败：' + (e.response?.data?.detail || e.message))
  } finally {
    loading.value = false
  }
}

watch(activeTab, (tab) => { if (tab === 'audit') loadAudit() })
onMounted(loadAll)
</script>

<style scoped>
.page { padding: 20px 0 32px; }
.page-head { display: flex; justify-content: space-between; align-items: flex-end; margin-bottom: 14px; }
.page-head h2 { margin: 0 0 4px; font-size: 20px; font-weight: 600; }
.subtitle { margin: 0; color: #909399; font-size: 12px; }
.tip { margin-bottom: 14px; }
.tabs { min-height: 460px; }
.value-text { font-family: monospace; font-size: 13px; color: #303133; }
.section-title { margin: 22px 0 10px; font-size: 13px; font-weight: 600; color: #606266; }
.table-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.count { color: #909399; font-size: 12px; }
.tag { margin-right: 4px; }
.audit-detail { font-size: 11px; color: #606266; word-break: break-all; }
.empty-hint { text-align: center; color: #a8abb2; font-size: 12px; padding: 18px 0; }
.form-hint { color: #a8abb2; font-size: 11px; margin: 4px 0 0 130px; }
</style>
