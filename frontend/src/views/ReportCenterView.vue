<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>报告中心与审计追溯</h2>
        <p class="subtitle">审查报告归档、在线预览、PDF/Excel 导出与全链路操作轨迹</p>
      </div>
      <el-button size="small" @click="load">刷新</el-button>
    </div>

    <div class="filters">
      <el-input v-model="keyword" placeholder="报告编号 / 单据编号" style="width: 210px" clearable />
      <el-button size="small" type="primary" @click="load">查询</el-button>
      <el-button size="small" @click="keyword = ''; load()">重置</el-button>
    </div>

    <el-table :data="filtered" v-loading="loading" size="small" border style="width: 100%">
      <el-table-column prop="report_no" label="报告编号" width="150" />
      <el-table-column label="关联单据" min-width="180">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click="openDoc(row.document_id)">
            {{ docNo(row.document_id) }}
          </el-button>
        </template>
      </el-table-column>
      <el-table-column label="风险等级" width="100" align="center">
        <template #default="{ row }">
          <el-tag :type="levelType(riskOf(row.document_id))" size="small">
            {{ levelLabel(riskOf(row.document_id)) }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="生成时间" width="180">
        <template #default="{ row }">{{ fmt(row.generated_at) }}</template>
      </el-table-column>
      <el-table-column label="归档指纹" min-width="180">
        <template #default="{ row }">
          <span class="fp" :title="row.fingerprint">{{ row.fingerprint?.slice(0, 20) }}…</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="260">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click="preview(row)">在线预览</el-button>
          <el-button link size="small" @click="download(row, 'pdf')">PDF</el-button>
          <el-button link size="small" @click="download(row, 'excel')">Excel</el-button>
          <el-button link size="small" @click="openAudit(row)">审计</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="empty-hint" v-if="!filtered.length && !loading">
      暂无归档报告。可在单据详情页或审核工作台点击「生成审查报告」。
    </div>

    <el-dialog v-model="previewVisible" title="审查报告在线预览" width="78%" top="3vh">
      <div v-if="previewUrl" class="preview-frame">
        <iframe :src="previewUrl" width="100%" height="640" frameborder="0" />
      </div>
      <template #footer>
        <el-button @click="previewVisible = false">关闭</el-button>
        <el-button type="primary" v-if="current" @click="download(current, 'pdf')">导出 PDF</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="auditVisible" title="全链路审计轨迹" size="46%">
      <div class="audit-head">
        <span>{{ auditDocNo }}</span>
        <el-tag size="small">共 {{ auditRows.length }} 条操作</el-tag>
      </div>
      <el-timeline>
        <el-timeline-item
          v-for="a in auditRows"
          :key="a.id"
          :timestamp="fmt(a.created_at)"
          placement="top"
          :color="auditColor(a.action)"
        >
          <div class="audit-item">
            <b>{{ actionLabel(a.action) }}</b>
            <span class="actor">{{ a.actor }}</span>
            <p v-if="a.detail && Object.keys(a.detail).length" class="detail">
              {{ detailText(a.detail) }}
            </p>
            <p v-if="a.rule_version" class="meta">规则版本 {{ a.rule_version }}</p>
            <p v-if="a.snapshot_fingerprint" class="meta">
              快照指纹 {{ a.snapshot_fingerprint.slice(0, 20) }}…
            </p>
          </div>
        </el-timeline-item>
      </el-timeline>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { listDocuments } from '../api/documents'
import {
  listReports, getAuditTrail, reportPreviewUrl, reportPdfUrl, reportExcelUrl,
} from '../api/reports'

const router = useRouter()
const reports = ref([])
const docs = ref({})
const keyword = ref('')
const loading = ref(false)
const previewVisible = ref(false)
const previewUrl = ref('')
const current = ref(null)
const auditVisible = ref(false)
const auditRows = ref([])
const auditDocNo = ref('')

const filtered = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  if (!kw) return reports.value
  return reports.value.filter((r) =>
    r.report_no.toLowerCase().includes(kw) ||
    docNo(r.document_id).toLowerCase().includes(kw))
})

const levelType = (l) => ({ high: 'danger', medium: 'warning', low: 'info', unverified: 'info', none: 'success' }[l] || 'info')
const levelLabel = (l) => ({ high: '高风险', medium: '中风险', low: '低风险', unverified: '未核对', none: '无风险' }[l] || l || '-')
const fmt = (v) => (v || '').replace('T', ' ').slice(0, 19)
const docNo = (id) => docs.value[id]?.doc_no || id?.slice(0, 12) || '-'
const riskOf = (id) => docs.value[id]?.risk_level || 'none'
const actionLabel = (a) => ({
  'document.create': '创建单据', 'document.update': '编辑单据',
  'document.submit': '提交单据', 'document.withdraw': '撤回单据',
  'document.void': '作废单据', 'document.resubmit': '重新提交',
  'rules.evaluate': '规则评估', 'review.comment': '复核批注',
  'review.rule_status': '风险项标记', 'review.approve': '审批通过',
  'review.return': '退回补充材料', 'review.reject': '驳回',
  'report.generate': '生成报告', 'voucher.upload': '上传凭证',
  'voucher.parse': '解析凭证', 'voucher.delete': '删除凭证',
}[a] || a)
const auditColor = (a) => (a.includes('reject') || a.includes('return') ? '#f56c6c'
  : a.includes('approve') ? '#67c23a' : '#409eff')
const detailText = (d) => Object.entries(d)
  .filter(([k]) => !['comment'].includes(k))
  .map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`)
  .join(' · ').slice(0, 200)

async function load() {
  loading.value = true
  try {
    const [{ data: list }, { data: docList }] = await Promise.all([
      listReports(),
      listDocuments({ page: 1, page_size: 100 }),
    ])
    reports.value = list
    docs.value = Object.fromEntries(docList.items.map((d) => [d.id, d]))
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '加载报告列表失败')
  } finally {
    loading.value = false
  }
}

function openDoc(id) {
  router.push({ name: 'review-workbench', params: { id } })
}

function preview(row) {
  current.value = row
  previewUrl.value = reportPreviewUrl(row.id)
  previewVisible.value = true
}

function download(row, type) {
  const url = type === 'pdf' ? reportPdfUrl(row.id) : reportExcelUrl(row.id)
  window.open(url, '_blank')
}

async function openAudit(row) {
  auditDocNo.value = docNo(row.document_id)
  try {
    const { data } = await getAuditTrail(row.document_id)
    auditRows.value = data
    auditVisible.value = true
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '加载审计轨迹失败')
  }
}

onMounted(load)
</script>

<style scoped>
.page { padding: 20px 0; }
.page-head { display: flex; align-items: flex-start; justify-content: space-between; margin-bottom: 16px; }
h2 { margin: 0 0 4px; font-size: 18px; font-weight: 500; }
.subtitle { margin: 0; font-size: 13px; color: var(--el-text-color-secondary); }
.filters { display: flex; gap: 8px; margin-bottom: 14px; }
.fp { font-family: monospace; font-size: 11px; color: var(--el-text-color-secondary); }
.empty-hint { margin-top: 20px; text-align: center; color: var(--el-text-color-secondary); font-size: 13px; }
.preview-frame { height: 640px; overflow: auto; }
.audit-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 18px; font-weight: 500; }
.audit-item b { font-size: 13px; }
.actor { margin-left: 8px; font-size: 12px; color: var(--el-text-color-secondary); }
.detail { margin: 4px 0; font-size: 12px; color: var(--el-text-color-regular); }
.meta { margin: 2px 0; font-size: 11px; color: var(--el-text-color-secondary); font-family: monospace; }
</style>
