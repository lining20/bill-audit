<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>风控总览大盘</h2>
        <p class="subtitle">全量单据的风险分布、高频命中规则与待办任务 · 规则版本 {{ data.rule_version || '-' }}</p>
      </div>
      <div class="head-right">
        <span class="stamp">更新于 {{ fmt(data.generated_at) }}</span>
        <el-button size="small" type="primary" :loading="loading" @click="load">刷新</el-button>
      </div>
    </div>

    <!-- 指标卡 -->
    <el-row :gutter="16" class="metrics">
      <el-col :span="6" v-for="m in metricCards" :key="m.label">
        <el-card shadow="never" class="metric-card" :style="{ borderTopColor: m.color }">
          <div class="metric-label">{{ m.label }}</div>
          <div class="metric-value" :style="{ color: m.color }">{{ m.value }}</div>
          <div class="metric-hint">{{ m.hint }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16" class="charts">
      <el-col :span="8">
        <el-card shadow="never">
          <template #header><span class="card-title">风险等级分布</span></template>
          <div ref="riskChart" class="chart"></div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="never">
          <template #header><span class="card-title">高频风险类型 TOP</span></template>
          <div ref="rankChart" class="chart"></div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="never">
          <template #header><span class="card-title">单据金额分布</span></template>
          <div ref="amountChart" class="chart"></div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16" class="lists">
      <el-col :span="14">
        <el-card shadow="never">
          <template #header>
            <span class="card-title">待办任务</span>
            <span class="card-extra">待审 / 复核中，按提交时间倒序</span>
          </template>
          <el-table :data="data.todos || []" size="small" border>
            <el-table-column prop="doc_no" label="单据编号" width="150" />
            <el-table-column prop="doc_type_label" label="类型" width="120" />
            <el-table-column prop="department" label="部门" width="100" />
            <el-table-column prop="applicant" label="申请人" width="90" />
            <el-table-column label="金额" width="130" align="right">
              <template #default="{ row }">¥{{ money(row.amount) }}</template>
            </el-table-column>
            <el-table-column label="风险" width="90" align="center">
              <template #default="{ row }">
                <el-tag :type="levelType(row.risk_level)" size="small">{{ levelLabel(row.risk_level) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90" align="center">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="goReview(row.id)">去审核</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div v-if="!(data.todos || []).length" class="empty-hint">暂无待办任务</div>
        </el-card>
      </el-col>
      <el-col :span="10">
        <el-card shadow="never">
          <template #header><span class="card-title">最近动态</span></template>
          <el-timeline v-if="(data.activity || []).length">
            <el-timeline-item
              v-for="(a, i) in data.activity" :key="i"
              :timestamp="fmt(a.created_at)" placement="top" size="small"
            >
              <div class="activity-line">
                <el-tag
                  v-if="a.doc_no" size="small" class="doc-no" effect="plain"
                  :title="`查看 ${a.doc_no}`" @click="goDocument(a.document_id)"
                >{{ a.doc_no }}</el-tag>
                <span class="actor">{{ a.actor }}</span>
                <span class="action">{{ actionLabel(a.action) }}</span>
              </div>
              <div class="activity-detail" v-if="briefText(a)">{{ briefText(a) }}</div>
            </el-timeline-item>
          </el-timeline>
          <div v-else class="empty-hint">暂无动态</div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { getDashboardSummary } from '../api/dashboard'

const router = useRouter()
const loading = ref(false)
const data = ref({})
const riskChart = ref(null)
const rankChart = ref(null)
const amountChart = ref(null)
let charts = []

const metricCards = computed(() => {
  const m = data.value.metrics || {}
  return [
    { label: '待审单据', value: m.pending_count ?? 0, hint: '待审 + 复核中', color: '#409eff' },
    { label: '高风险单据', value: m.high_risk_count ?? 0, hint: '需优先处置', color: '#f56c6c' },
    { label: '单据总金额', value: '¥' + wan(m.total_amount), hint: `共 ${m.document_count ?? 0} 张单据`, color: '#67c23a' },
    { label: '拦截违规金额', value: '¥' + wan(m.intercepted_amount), hint: `规则命中 ${m.rule_hit_count ?? 0} 次`, color: '#e6a23c' },
  ]
})

function wan(v) {
  const n = Number(v || 0)
  return n >= 10000 ? (n / 10000).toFixed(2) + ' 万' : n.toLocaleString('zh-CN', { minimumFractionDigits: 2 })
}
function money(v) { return Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 }) }
function fmt(s) {
  if (!s) return '-'
  const d = new Date(s)
  return isNaN(d.getTime()) ? s : d.toLocaleString('zh-CN', { hour12: false })
}
function levelType(l) {
  return { high: 'danger', medium: 'warning', low: 'success', unverified: 'info', none: 'info' }[l] || 'info'
}
function levelLabel(l) {
  return { high: '高风险', medium: '中风险', low: '低风险', unverified: '未核对', none: '无风险' }[l] || l
}
function actionLabel(a) {
  const map = {
    'document.create': '新建单据', 'document.update': '修改单据',
    'document.submit': '提交单据', 'document.void': '作废单据',
    'document.start_review': '进入复核', 'document.approve': '审批通过',
    'document.reject': '驳回单据', 'document.return': '退回补充',
    'document.resubmit': '重新提交', 'document.withdraw': '撤回单据',
    'voucher.upload': '上传凭证', 'voucher.parse': '解析凭证',
    'voucher.delete': '删除凭证',
    'rules.evaluate': '执行风险评估', 'report.generate': '生成审查报告',
    'review.comment': '录入批注', 'review.rule_status': '标记风险项',
    'config.update': '修改规则配置',
  }
  return map[a] || a
}
// 动态里已单独展示单据编号，明细中不再重复；指纹只留前 8 位，避免撑满两行
function briefText(a) {
  const detail = { ...(a.detail || {}) }
  delete detail.doc_no
  const parts = []
  for (const [k, v] of Object.entries(detail)) {
    if (v === null || v === undefined || v === '') continue
    if (Array.isArray(v) && !v.length) continue
    let text = typeof v === 'object' ? JSON.stringify(v) : String(v)
    if (k.includes('fingerprint') && text.length > 8) text = text.slice(0, 8) + '…'
    parts.push(k.includes('fingerprint') ? `指纹 ${text}` : `${k}: ${text}`)
  }
  return parts.slice(0, 3).join(' · ').slice(0, 90)
}
function goReview(id) { router.push(`/review/${id}`) }
function goDocument(id) { if (id) router.push(`/documents/${id}`) }

function renderCharts() {
  charts.forEach((c) => c.dispose())
  charts = []
  const d = data.value

  if (riskChart.value) {
    const c = echarts.init(riskChart.value)
    c.setOption({
      tooltip: { trigger: 'item', formatter: '{b}: {c} 张 ({d}%)' },
      legend: { bottom: 0, itemWidth: 10, itemHeight: 10, textStyle: { fontSize: 11 } },
      color: ['#f56c6c', '#e6a23c', '#67c23a', '#909399'],
      series: [{
        type: 'pie', radius: ['42%', '66%'], center: ['50%', '44%'],
        avoidLabelOverlap: true,
        label: { formatter: '{b}\n{c}', fontSize: 11 },
        data: (d.risk_distribution || []).map((x) => ({ name: x.label, value: x.count })),
      }],
    })
    charts.push(c)
  }

  if (rankChart.value) {
    const ranking = [...(d.risk_ranking || [])].slice(0, 6).reverse()
    const c = echarts.init(rankChart.value)
    c.setOption({
      grid: { left: 110, right: 24, top: 12, bottom: 24 },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      xAxis: { type: 'value', minInterval: 1, splitLine: { lineStyle: { type: 'dashed' } } },
      yAxis: {
        type: 'category', data: ranking.map((x) => x.label),
        axisLabel: { fontSize: 11, width: 100, overflow: 'truncate' },
      },
      series: [{
        type: 'bar', barWidth: 14,
        data: ranking.map((x) => ({
          value: x.count,
          itemStyle: { color: x.level === 'severe' ? '#f56c6c' : x.level === 'moderate' ? '#e6a23c' : '#409eff' },
        })),
        label: { show: true, position: 'right', fontSize: 11 },
      }],
    })
    charts.push(c)
  }

  if (amountChart.value) {
    const buckets = d.amount_distribution || []
    const c = echarts.init(amountChart.value)
    c.setOption({
      grid: { left: 52, right: 20, top: 16, bottom: 30 },
      tooltip: {
        trigger: 'axis',
        formatter: (ps) => {
          const p = ps[0]
          const item = buckets[p.dataIndex] || {}
          return `${p.name}<br/>单据 ${item.count || 0} 张<br/>合计 ¥${money(item.amount)}`
        },
      },
      xAxis: { type: 'category', data: buckets.map((x) => x.label), axisLabel: { fontSize: 10, interval: 0 } },
      yAxis: { type: 'value', minInterval: 1, splitLine: { lineStyle: { type: 'dashed' } } },
      series: [{
        type: 'bar', barWidth: '50%',
        itemStyle: { color: '#409eff', borderRadius: [3, 3, 0, 0] },
        data: buckets.map((x) => x.count),
        label: { show: true, position: 'top', fontSize: 11 },
      }],
    })
    charts.push(c)
  }
}

async function load() {
  loading.value = true
  try {
    const { data: res } = await getDashboardSummary()
    data.value = res
    await nextTick()
    renderCharts()
  } catch (e) {
    ElMessage.error('大盘数据加载失败：' + (e.response?.data?.detail || e.message))
  } finally {
    loading.value = false
  }
}

function onResize() { charts.forEach((c) => c.resize()) }
onMounted(() => { load(); window.addEventListener('resize', onResize) })
onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  charts.forEach((c) => c.dispose())
})
</script>

<style scoped>
.page { padding: 20px 0 32px; }
.page-head { display: flex; justify-content: space-between; align-items: flex-end; margin-bottom: 18px; }
.page-head h2 { margin: 0 0 4px; font-size: 20px; font-weight: 600; }
.subtitle { margin: 0; color: #909399; font-size: 12px; }
.head-right { display: flex; align-items: center; gap: 12px; }
.stamp { color: #a8abb2; font-size: 11px; }
.metrics { margin-bottom: 16px; }
.metric-card { border-top: 3px solid #409eff; border-radius: 4px; }
.metric-label { color: #606266; font-size: 12px; }
.metric-value { font-size: 26px; font-weight: 600; margin: 8px 0 4px; }
.metric-hint { color: #a8abb2; font-size: 11px; }
.charts { margin-bottom: 16px; }
.card-title { font-size: 14px; font-weight: 600; }
.card-extra { float: right; color: #a8abb2; font-size: 11px; font-weight: 400; }
.chart { height: 240px; width: 100%; }
.activity-line { font-size: 12px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.doc-no {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11px; height: 18px; padding: 0 5px; cursor: pointer;
  color: #606266; background: #f4f4f5; border-color: #e9e9eb;
}
.doc-no:hover { color: #409eff; border-color: #c6e2ff; background: #ecf5ff; }
.actor { font-weight: 600; }
.action { color: #409eff; }
.activity-detail { color: #909399; font-size: 11px; margin-top: 3px; word-break: break-all; }
.empty-hint { text-align: center; color: #a8abb2; font-size: 12px; padding: 18px 0; }
</style>
