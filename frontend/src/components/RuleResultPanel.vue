<template>
  <div class="rule-panel">
    <div class="section-head">
      <span>风控诊断结果</span>
      <div class="head-actions">
        <el-tag v-if="riskLevel" :type="levelType(riskLevel)" size="small">
          综合评级：{{ levelLabel(riskLevel) }}
        </el-tag>
        <el-button size="small" type="primary" plain :loading="evaluating" @click="evaluate">
          重新评估
        </el-button>
      </div>
    </div>

    <el-empty v-if="!results.length && !evaluating" description="尚未评估，点击右上角触发" :image-size="60" />

    <div v-for="r in results" :key="r.id" class="rule-row" :class="`level-${r.level}`">
      <div class="rule-main">
        <el-tag :type="levelType(r.level)" size="small">{{ levelLabel(r.level) }}</el-tag>
        <span class="rule-message">{{ r.message }}</span>
      </div>
      <div class="rule-meta">
        <span v-if="r.actual">实际值：{{ r.actual }}</span>
        <span v-if="r.threshold">阈值：{{ r.threshold }}</span>
        <span v-if="r.suggestion">建议：{{ r.suggestion }}</span>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { evaluateRules, getRuleResults } from '../api/rules'

const props = defineProps({ documentId: String, riskLevel: String })
const emit = defineEmits(['evaluated'])
const results = ref([])
const evaluating = ref(false)

const levelType = (l) => ({ severe: 'danger', moderate: 'warning', info: 'info', high: 'danger', medium: 'warning', low: 'info', unverified: 'info', none: 'success' }[l] || 'info')
const levelLabel = (l) => ({ severe: '严重', moderate: '中度', info: '提示', high: '高风险', medium: '中风险', low: '低风险', unverified: '未核对', none: '无风险' }[l] || l)

async function load() {
  if (!props.documentId) return
  const { data } = await getRuleResults(props.documentId)
  results.value = data.items
}

watch(() => props.documentId, load, { immediate: true })

async function evaluate() {
  evaluating.value = true
  try {
    const { data } = await evaluateRules(props.documentId)
    await load()
    emit('evaluated', data.risk_level)
    ElMessage.success(`评估完成：${data.result_count} 项结果，评级 ${levelLabel(data.risk_level)}`)
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '评估失败')
  } finally {
    evaluating.value = false
  }
}
</script>

<style scoped>
.section-head { display: flex; align-items: center; justify-content: space-between; font-size: 14px; font-weight: 500; margin-bottom: 12px; }
.head-actions { display: flex; align-items: center; gap: 10px; }
.rule-row { border: 1px solid var(--el-border-color); border-left-width: 3px; border-radius: 4px; padding: 10px 12px; margin-bottom: 8px; }
.rule-row.level-severe { border-left-color: var(--el-color-danger); }
.rule-row.level-moderate { border-left-color: var(--el-color-warning); }
.rule-row.level-info { border-left-color: var(--el-color-info); }
.rule-main { display: flex; align-items: center; gap: 10px; }
.rule-message { font-size: 13px; }
.rule-meta { display: flex; flex-direction: column; gap: 3px; margin-top: 6px; font-size: 12px; color: var(--el-text-color-secondary); }
</style>
