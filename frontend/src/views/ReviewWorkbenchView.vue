<template>
  <div class="workbench" v-loading="loading">
    <div class="topbar">
      <el-button size="small" @click="$router.back()">返回台账</el-button>
      <h2>{{ wb.document?.doc_no || '审核工作台' }}</h2>
      <el-tag :type="statusType(wb.document?.status)" size="small">
        {{ statusLabel(wb.document?.status) }}
      </el-tag>
      <el-tag :type="levelType(wb.document?.risk_level)" size="small">
        {{ levelLabel(wb.document?.risk_level) }}
      </el-tag>
      <span class="topbar-spacer" />
      <el-button
        v-if="wb.document?.status === 'submitted'"
        size="small" plain @click="start"
      >开始复核</el-button>
      <el-button size="small" type="primary" plain :loading="generating" @click="generate">
        生成审查报告
      </el-button>
      <el-button size="small" @click="reload">刷新</el-button>
    </div>

    <div class="columns">
      <!-- 左：单据结构化详情 -->
      <section class="col left-col">
        <div class="col-head">单据详情</div>
        <el-descriptions :column="1" border size="small" class="doc-desc">
          <el-descriptions-item label="单据类型">{{ typeLabel(wb.document?.doc_type) }}</el-descriptions-item>
          <el-descriptions-item label="申请人">{{ wb.document?.applicant }}</el-descriptions-item>
          <el-descriptions-item label="所属部门">{{ wb.document?.department }}</el-descriptions-item>
          <el-descriptions-item label="收款单位">{{ wb.document?.payee }}</el-descriptions-item>
          <el-descriptions-item label="申报金额">
            <b class="amount">¥{{ money(wb.document?.amount) }} {{ wb.document?.currency }}</b>
          </el-descriptions-item>
          <el-descriptions-item label="申请事由">{{ wb.document?.subject || '-' }}</el-descriptions-item>
          <el-descriptions-item label="当前状态">{{ statusLabel(wb.document?.status) }}</el-descriptions-item>
        </el-descriptions>

        <div class="sub-head">支出明细</div>
        <el-table :data="wb.document?.items || []" size="small" border>
          <el-table-column prop="name" label="费用项" min-width="90" />
          <el-table-column label="金额" width="100" align="right">
            <template #default="{ row }">¥{{ money(row.amount) }}</template>
          </el-table-column>
        </el-table>
        <div class="sum-line">明细合计 ¥{{ money(itemsTotal) }}</div>

        <div class="sub-head">流转节点</div>
        <ol class="timeline">
          <li v-for="(r, i) in wb.reviews" :key="r.id || i">
            <b>{{ reviewLabel(r.action) }}</b>
            <span>{{ r.reviewer }} · {{ (r.created_at || '').slice(5, 16) }}</span>
            <p v-if="r.comment">{{ r.comment }}</p>
          </li>
          <li v-if="!wb.reviews?.length" class="muted">暂无复核记录</li>
        </ol>
      </section>

      <!-- 中：凭证原文 + 坐标锚点高亮 -->
      <section class="col mid-col">
        <VoucherAnchorViewer
          :vouchers="wb.vouchers || []"
          :active-field-id="activeFieldId"
          @update:activeFieldId="activeFieldId = $event"
        />
      </section>

      <!-- 右：风控诊断与审批 -->
      <section class="col right-col">
        <div class="col-head">
          风控诊断
          <el-tag v-if="wb.document?.risk_level" :type="levelType(wb.document.risk_level)" size="small">
            综合评级：{{ levelLabel(wb.document.risk_level) }}
          </el-tag>
        </div>

        <div class="sub-head">金额多方交叉核对</div>
        <el-table :data="amountRules" size="small" border class="amt-table">
          <el-table-column label="核对项" min-width="118">
            <template #default="{ row }">{{ amountLabel(row.rule_id) }}</template>
          </el-table-column>
          <el-table-column label="实测" min-width="120">
            <template #default="{ row }">{{ row.actual || '-' }}</template>
          </el-table-column>
          <el-table-column label="结果" width="64" align="center">
            <template #default="{ row }">
              <el-tag :type="levelType(row.level)" size="small">{{ levelLabel(row.level) }}</el-tag>
            </template>
          </el-table-column>
        </el-table>

        <div class="sub-head">风险项（{{ wb.rules?.length || 0 }}）</div>
        <div class="rule-list">
          <div
            v-for="r in wb.rules || []"
            :key="r.id"
            class="rule-card"
            :class="`level-${r.level}`"
          >
            <div class="rule-top">
              <el-tag :type="levelType(r.level)" size="small">{{ levelLabel(r.level) }}</el-tag>
              <span class="rule-msg" @click="jumpToEvidence(r)">{{ r.message }}</span>
            </div>
            <div v-if="r.actual || r.threshold" class="rule-meta">
              <span v-if="r.actual">实测：{{ r.actual }}</span>
              <span v-if="r.threshold">阈值：{{ r.threshold }}</span>
            </div>
            <div v-if="r.suggestion" class="rule-suggestion">建议：{{ r.suggestion }}</div>
            <div class="rule-actions">
              <el-button
                v-if="r.evidence_refs?.length"
                link size="small" type="danger"
                @click="jumpToEvidence(r)"
              >定位凭证</el-button>
              <el-select
                :model-value="r.status"
                size="small"
                style="width: 96px"
                @change="(v) => setStatus(r, v)"
              >
                <el-option label="待定" value="pending" />
                <el-option label="已确认" value="confirmed" />
                <el-option label="已忽略" value="ignored" />
              </el-select>
            </div>
          </div>
          <div v-if="!wb.rules?.length" class="muted pad">暂无风险项，可先触发规则评估</div>
        </div>

        <div class="sub-head">人工复核批注</div>
        <el-input
          v-model="comment"
          type="textarea"
          :rows="2"
          size="small"
          placeholder="录入复核意见，退回/驳回时必填"
        />
        <el-button size="small" plain style="margin-top: 6px" :loading="savingComment" @click="saveComment">
          保存批注
        </el-button>

        <div class="sub-head">审批操作</div>
        <div class="decision-row">
          <el-button v-if="canApprove" size="small" type="success" :loading="deciding" @click="submitDecision('approve')">
            审批通过
          </el-button>
          <el-button size="small" type="warning" :loading="deciding" @click="submitDecision('return')">
            退回补充材料
          </el-button>
          <el-button size="small" type="danger" :loading="deciding" @click="submitDecision('reject')">
            驳回
          </el-button>
        </div>
        <div v-if="wb.document?.snapshot_fingerprint" class="fingerprint">
          归档指纹 {{ wb.document.snapshot_fingerprint.slice(0, 16) }}…
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import VoucherAnchorViewer from '../components/VoucherAnchorViewer.vue'
import {
  getWorkbench, updateRuleStatus, addReviewComment, startReview, decide,
} from '../api/reviews'
import { generateReport, reportPreviewUrl } from '../api/reports'
import { currentActor, identity } from '../stores/identity'

const canApprove = computed(() => ['manager', 'admin'].includes(identity.key))

const route = useRoute()
const router = useRouter()
const wb = ref({ document: {}, rules: [], vouchers: [], reviews: [], audit: [] })
const loading = ref(false)
const activeFieldId = ref('')
const comment = ref('')
const savingComment = ref(false)
const deciding = ref(false)
const generating = ref(false)

const itemsTotal = computed(() =>
  (wb.value.document?.items || []).reduce((s, i) => s + Number(i.amount || 0), 0)
)
const amountRules = computed(() =>
  (wb.value.rules || []).filter((r) => r.rule_id.startsWith('AMT_'))
)

const typeOptions = {
  payment: '对公付款单', advance: '预付款单', batch_payment: '批量付款单',
  expense: '费用报销单', travel: '差旅报销单',
}
const typeLabel = (v) => typeOptions[v] || v
const money = (v) => Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
const levelType = (l) => ({ severe: 'danger', moderate: 'warning', info: 'info', high: 'danger', medium: 'warning', low: 'info', unverified: 'info', none: 'success' }[l] || 'info')
const levelLabel = (l) => ({ severe: '严重', moderate: '中度', info: '提示', high: '高风险', medium: '中风险', low: '低风险', unverified: '未核对', none: '无风险' }[l] || l)
const statusType = (s) => ({ draft: 'info', submitted: 'primary', reviewing: 'info', returned: 'warning', approved: 'success', rejected: 'danger', void: 'info' }[s] || 'info')
const statusLabel = (s) => ({ draft: '草稿', submitted: '待审', reviewing: '复核中', returned: '已退回', approved: '已通过', rejected: '已驳回', void: '已作废' }[s] || s)
const reviewLabel = (a) => ({ comment: '复核批注', rule_status: '风险项标记', approve: '审批通过', return: '退回补充', reject: '驳回', submit: '提交单据' }[a] || a)
const amountLabel = (id) => ({
  AMT_DOC_VS_INVOICE: '单据 vs 发票', AMT_ITEMS_VS_TOTAL: '明细 vs 总额',
  AMT_CONTRACT_PAYMENT: '合同付款核验', AMT_BATCH_DEDUP: '批量防重',
}[id] || id)

async function reload() {
  loading.value = true
  try {
    const { data } = await getWorkbench(route.params.id)
    wb.value = data
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '加载工作台失败')
  } finally {
    loading.value = false
  }
}

function jumpToEvidence(rule) {
  const ref = rule.evidence_refs?.[0]
  if (!ref) {
    ElMessage.info('该风险项没有凭证锚点')
    return
  }
  activeFieldId.value = ref
}

async function setStatus(rule, status) {
  try {
    await updateRuleStatus(rule.id, {
      status, actor: currentActor(),
      comment: `工作台标记为${{ pending: '待定', confirmed: '已确认', ignored: '已忽略' }[status]}`,
    })
    rule.status = status
    ElMessage.success('风险项状态已更新')
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '标记失败')
    await reload()
  }
}

async function saveComment() {
  if (!comment.value.trim()) {
    ElMessage.warning('请先填写批注内容')
    return
  }
  savingComment.value = true
  try {
    await addReviewComment(route.params.id, {
      action: 'comment', actor: currentActor(), comment: comment.value,
    })
    comment.value = ''
    ElMessage.success('批注已保存')
    await reload()
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '保存批注失败')
  } finally {
    savingComment.value = false
  }
}

async function start() {
  try {
    const { data } = await startReview(route.params.id)
    ElMessage.success(`已切换为${statusLabel(data.status)}`)
    await reload()
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '操作失败')
  }
}

async function generate() {
  generating.value = true
  try {
    const { data } = await generateReport(route.params.id)
    ElMessage.success(`报告 ${data.report_no} 已归档`)
    window.open(reportPreviewUrl(data.id), '_blank')
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '生成报告失败')
  } finally {
    generating.value = false
  }
}

async function submitDecision(action) {
  if (action !== 'approve' && !comment.value.trim()) {
    ElMessage.warning('退回或驳回必须填写审批意见')
    return
  }
  try {
    await ElMessageBox.confirm(
      `确认执行「${action === 'approve' ? '审批通过' : action === 'return' ? '退回补充材料' : '驳回'}」？`,
      '审批确认', { type: 'warning' },
    )
  } catch {
    return
  }
  deciding.value = true
  try {
    const { data } = await decide(route.params.id, {
      action, actor: currentActor(), comment: comment.value,
    })
    ElMessage.success(data.message)
    comment.value = ''
    await reload()
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '审批操作失败')
  } finally {
    deciding.value = false
  }
}

onMounted(reload)
</script>

<style scoped>
.workbench { padding: 12px 0 0; }
.topbar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.topbar h2 { margin: 0; font-size: 17px; font-weight: 600; }
.topbar-spacer { flex: 1; }
.columns {
  display: grid; grid-template-columns: 1fr 1.15fr 1.2fr; gap: 12px;
  height: calc(100vh - 148px); min-height: 620px;
}
.col {
  background: #fff; border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px; padding: 12px; overflow: auto;
}
.col-head {
  display: flex; align-items: center; justify-content: space-between;
  font-size: 14px; font-weight: 600; margin-bottom: 10px;
}
.sub-head {
  font-size: 12px; font-weight: 600; color: var(--el-text-color-regular);
  margin: 14px 0 7px; padding-top: 8px; border-top: 1px solid var(--el-border-color-lighter);
}
.doc-desc :deep(.el-descriptions__label) { width: 84px; }
.amount { color: #f56c6c; }
.sum-line { text-align: right; font-size: 12px; margin-top: 6px; }
.timeline { list-style: none; padding: 0; margin: 0; font-size: 12px; }
.timeline li { padding: 5px 0 5px 10px; border-left: 2px solid var(--el-color-primary-light-5); margin-left: 4px; }
.timeline li span { color: var(--el-text-color-secondary); margin-left: 6px; }
.timeline li p { margin: 3px 0 0; color: var(--el-text-color-regular); }
.muted { color: var(--el-text-color-secondary); }
.pad { padding: 10px; }
.amt-table { font-size: 12px; }
.rule-list { display: flex; flex-direction: column; gap: 8px; }
.rule-card {
  border: 1px solid var(--el-border-color-lighter); border-left-width: 3px;
  border-radius: 5px; padding: 8px 10px;
}
.rule-card.level-severe { border-left-color: var(--el-color-danger); }
.rule-card.level-moderate { border-left-color: var(--el-color-warning); }
.rule-card.level-info { border-left-color: var(--el-color-info); }
.rule-top { display: flex; align-items: flex-start; gap: 6px; }
.rule-msg { font-size: 12px; line-height: 20px; cursor: pointer; }
.rule-meta { display: flex; flex-wrap: wrap; gap: 10px; font-size: 11px; color: var(--el-text-color-secondary); margin-top: 5px; }
.rule-suggestion { font-size: 11px; color: #e6a23c; margin-top: 4px; }
.rule-actions { display: flex; align-items: center; justify-content: space-between; margin-top: 6px; }
.decision-row { display: flex; gap: 6px; flex-wrap: wrap; }
.fingerprint { font-size: 11px; color: var(--el-text-color-secondary); margin-top: 10px; }
</style>
