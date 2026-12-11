<template>
  <div class="anchor-viewer">
    <div class="viewer-head">
      <span class="viewer-title">凭证原文与 OCR 证据</span>
      <el-select v-model="activeVoucherId" size="small" style="width: 200px" placeholder="选择凭证">
        <el-option
          v-for="v in vouchers"
          :key="v.id"
          :label="v.file_name"
          :value="v.id"
        />
      </el-select>
    </div>

    <el-empty v-if="!vouchers.length" description="该单据暂无凭证" :image-size="60" />

    <template v-else>
      <div class="doc-stage">
        <div v-if="activeVoucher?.file_type === 'pdf'" class="pdf-tip">
          PDF 凭证可查看原件；坐标高亮请使用 PNG / JPG 凭证
        </div>
        <div v-else class="image-wrap">
          <img :src="voucherFileUrl(activeVoucher.id)" :alt="activeVoucher.file_name" />
          <div
            v-if="activeBox"
            :key="activeFieldId"
            class="anchor-box"
            :style="activeBox"
          >
            <span class="box-label">{{ fieldLabel(activeField?.field_name) }}</span>
          </div>
        </div>
        <div class="stage-foot">
          <span v-if="activeField" class="jump-note">
            已定位：{{ fieldLabel(activeField.field_name) }}
            <b>{{ activeField.field_value }}</b>
            <span v-if="activeField.page > 1"> · 第 {{ activeField.page }} 页</span>
          </span>
          <span v-else class="jump-note muted">点击右侧风险项，自动定位到凭证原文</span>
          <el-button size="small" link @click="openOriginal">打开原件</el-button>
        </div>
      </div>

      <div class="field-list">
        <div class="field-head">抽取字段（{{ activeVoucher.fields?.length || 0 }}）</div>
        <div
          v-for="f in activeVoucher.fields || []"
          :key="f.id"
          class="field-row"
          :class="{ active: f.id === activeFieldId }"
          @click="selectField(f)"
        >
          <span class="field-name">{{ fieldLabel(f.field_name) }}</span>
          <span class="field-value">{{ f.field_value }}</span>
          <el-tag :type="confType(f.confidence)" size="small">
            {{ (f.confidence * 100).toFixed(0) }}%
          </el-tag>
        </div>
        <div v-if="!activeVoucher.fields?.length" class="no-field">未识别到字段</div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { voucherFileUrl } from '../api/vouchers'

const props = defineProps({
  vouchers: { type: Array, default: () => [] },
  activeFieldId: { type: String, default: '' },
})
const emit = defineEmits(['update:activeFieldId'])
const activeVoucherId = ref('')

const activeVoucher = computed(() =>
  props.vouchers.find((v) => v.id === activeVoucherId.value) || props.vouchers[0] || null
)
const activeField = computed(() =>
  activeVoucher.value?.fields?.find((f) => f.id === props.activeFieldId) || null
)
const activeBox = computed(() => {
  const box = activeField.value?.bbox
  if (!Array.isArray(box) || box.length !== 4) return null
  const [x1, y1, x2, y2] = box
  return {
    left: `${x1 * 100}%`,
    top: `${y1 * 100}%`,
    width: `${(x2 - x1) * 100}%`,
    height: `${(y2 - y1) * 100}%`,
  }
})

const fieldLabels = {
  invoice_code: '发票代码', invoice_no: '发票号码', total_amount: '价税合计',
  tax_amount: '税额', net_amount: '不含税金额', invoice_date: '开票日期',
  seller: '销售方', buyer: '购买方', contract_no: '合同编号',
  contract_amount: '合同金额', payment_ratio: '付款比例', payment_stage: '付款阶段',
  payee_account: '收款账号', payee_bank: '开户银行', item_name: '项目名称',
  amount: '金额', date: '日期', remarks: '备注',
}
const fieldLabel = (name) => fieldLabels[name] || name
const confType = (c) => (c >= 0.9 ? 'success' : c >= 0.75 ? 'warning' : 'danger')

function selectField(f) {
  emit('update:activeFieldId', f.id)
}

function openOriginal() {
  if (activeVoucher.value) window.open(voucherFileUrl(activeVoucher.value.id), '_blank')
}

// 外部（风控面板）点风险项时，自动切到包含该锚点的凭证
watch(
  () => props.activeFieldId,
  (id) => {
    if (!id) return
    const owner = props.vouchers.find((v) => v.fields?.some((f) => f.id === id))
    if (owner) activeVoucherId.value = owner.id
  },
  { immediate: true },
)
watch(
  () => props.vouchers,
  (list) => {
    if (!list.some((v) => v.id === activeVoucherId.value)) {
      activeVoucherId.value = list[0]?.id || ''
    }
  },
  { immediate: true },
)
</script>

<style scoped>
.anchor-viewer { display: flex; flex-direction: column; height: 100%; min-height: 0; }
.viewer-head {
  display: flex; align-items: center; justify-content: space-between;
  margin-bottom: 10px; gap: 10px;
}
.viewer-title { font-size: 14px; font-weight: 600; }
.doc-stage {
  border: 1px solid var(--el-border-color); border-radius: 6px;
  background: #f5f7fa; padding: 8px; flex: 0 0 auto;
}
.image-wrap { position: relative; width: 100%; line-height: 0; }
.image-wrap img { width: 100%; display: block; border-radius: 4px; }
.anchor-box {
  position: absolute; box-sizing: border-box;
  border: 2px solid #f56c6c; background: rgba(245, 108, 108, 0.12);
  border-radius: 3px; pointer-events: none;
  animation: flash 1.1s ease-out 2;
}
.box-label {
  position: absolute; top: -18px; left: -2px;
  background: #f56c6c; color: #fff; font-size: 11px;
  padding: 1px 5px; border-radius: 3px 3px 0 0; line-height: 16px;
  white-space: nowrap;
}
@keyframes flash {
  0%, 100% { background: rgba(245, 108, 108, 0.12); }
  50% { background: rgba(245, 108, 108, 0.35); }
}
.pdf-tip { font-size: 12px; color: var(--el-text-color-secondary); padding: 24px 8px; text-align: center; }
.stage-foot {
  display: flex; align-items: center; justify-content: space-between;
  margin-top: 8px; gap: 8px; font-size: 12px;
}
.jump-note { color: #f56c6c; }
.jump-note.muted { color: var(--el-text-color-secondary); }
.jump-note b { color: var(--el-text-color-primary); }
.field-list { margin-top: 10px; overflow: auto; flex: 1 1 auto; }
.field-head { font-size: 12px; color: var(--el-text-color-secondary); margin-bottom: 6px; }
.field-row {
  display: flex; align-items: center; gap: 8px;
  padding: 6px 8px; border-bottom: 1px solid var(--el-border-color-lighter);
  cursor: pointer; font-size: 12px;
}
.field-row:hover { background: var(--el-fill-color-light); }
.field-row.active { background: #fef0f0; }
.field-name { width: 78px; color: var(--el-text-color-secondary); flex: 0 0 auto; }
.field-value { flex: 1 1 auto; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.no-field { font-size: 12px; color: var(--el-text-color-secondary); padding: 8px; }
</style>
