<template>
  <el-drawer
    :model-value="modelValue"
    :title="isEdit ? '编辑单据' : '新建单据'"
    size="640px"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <el-alert
      v-if="prefillResult"
      class="prefill-note"
      :title="prefillResult.message"
      :type="prefillResult.success ? 'success' : 'warning'"
      :closable="true"
      @close="clearPrefill"
    >
      <template #default>
        <div class="prefill-summary">
          <span v-for="w in prefillResult.warnings" :key="w">{{ w }}</span>
          <span v-if="prefillResult.fields?.length">
            已填入 {{ prefillResult.fields.length }} 个字段，请核对黄色标记的项
          </span>
        </div>
      </template>
    </el-alert>

    <div v-if="!isEdit" class="prefill-bar">
      <div class="prefill-hint">有现成的单据图片？上传后自动填表</div>
      <el-upload
        :auto-upload="false"
        :show-file-list="false"
        accept=".png,.jpg,.jpeg"
        :on-change="onPrefillFile"
      >
        <el-button size="small" type="primary" plain :loading="prefillLoading">
          图片识别填入
        </el-button>
      </el-upload>
    </div>

    <el-form :model="form" label-width="92px" size="small">
      <el-form-item label="单据类型">
        <el-select v-model="form.doc_type" style="width: 100%">
          <el-option v-for="t in types" :key="t.value" :label="t.label" :value="t.value" />
        </el-select>
      </el-form-item>
      <el-form-item label="申请人" :class="{ 'low-conf': isLow('applicant') }"><el-input v-model="form.applicant" /></el-form-item>
      <el-form-item label="所属部门" :class="{ 'low-conf': isLow('department') }"><el-input v-model="form.department" /></el-form-item>
      <el-form-item label="收款单位" :class="{ 'low-conf': isLow('payee') }"><el-input v-model="form.payee" /></el-form-item>
      <el-form-item label="申报金额" :class="{ 'low-conf': isLow('amount') }">
        <el-input-number v-model="form.amount" :min="0" :precision="2" style="width: 100%" />
      </el-form-item>
      <el-form-item label="币种">
        <el-select v-model="form.currency" style="width: 100%">
          <el-option label="人民币 CNY" value="CNY" />
          <el-option label="美元 USD" value="USD" />
        </el-select>
      </el-form-item>
      <el-form-item label="申请事由"><el-input v-model="form.subject" type="textarea" :rows="2" /></el-form-item>
      <el-form-item label="合同编号"><el-input v-model="form.contract_no" /></el-form-item>
    </el-form>

    <div class="section-head">
      <span>支出明细</span>
      <el-button size="small" @click="addRow">添加一行</el-button>
    </div>
    <div v-for="(row, i) in items" :key="i" class="item-row">
      <el-input v-model="row.name" placeholder="费用项" size="small" />
      <el-input-number v-model="row.quantity" :min="0" :precision="2" size="small" controls-position="right" />
      <el-input-number v-model="row.unit_price" :min="0" :precision="2" size="small" controls-position="right" />
      <el-input-number v-model="row.amount" :min="0" :precision="2" size="small" controls-position="right" />
      <el-button size="small" @click="items.splice(i, 1)">删</el-button>
    </div>

    <el-alert
      class="sum-note"
      :title="`明细合计 ¥${itemsTotal.toFixed(2)} / 申报金额 ¥${Number(form.amount || 0).toFixed(2)}`"
      :type="Math.abs(itemsTotal - Number(form.amount || 0)) < 0.01 ? 'success' : 'warning'"
      :closable="false"
    />

    <template #footer>
      <el-button size="small" @click="emit('update:modelValue', false)">取消</el-button>
      <el-button size="small" type="primary" :loading="saving" @click="save">保存草稿</el-button>
    </template>
  </el-drawer>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { createDocument, updateDocument } from '../api/documents'
import { prefillFromImage } from '../api/vouchers'
import { currentActor } from '../stores/identity'

const props = defineProps({ modelValue: Boolean, doc: Object })
const emit = defineEmits(['update:modelValue', 'saved'])

const types = [
  { value: 'payment', label: '对公付款单' },
  { value: 'advance', label: '预付款单' },
  { value: 'batch_payment', label: '批量付款单' },
  { value: 'expense', label: '费用报销单' },
  { value: 'travel', label: '差旅报销单' },
]

const saving = ref(false)
const prefillLoading = ref(false)
const prefillResult = ref(null)
const lowConfFields = ref(new Set())

const isLow = (field) => lowConfFields.value.has(field)
function clearPrefill() {
  prefillResult.value = null
  lowConfFields.value = new Set()
}

const form = reactive({
  doc_type: 'payment', applicant: '', department: '', payee: '', bank_account: '',
  amount: 0, currency: 'CNY', subject: '', contract_no: '',
})
const items = ref([])
const isEdit = computed(() => !!props.doc?.id)

watch(() => props.modelValue, (open) => {
  if (!open) return
  clearPrefill()
  const d = props.doc
  Object.assign(form, {
    doc_type: d?.doc_type || 'payment',
    applicant: d?.applicant || '',
    department: d?.department || '',
    payee: d?.payee || '',
    amount: d?.amount || 0,
    currency: d?.currency || 'CNY',
    subject: d?.subject || '',
    contract_no: d?.extra?.contract_no || '',
  })
  items.value = d?.items?.map((i) => ({ ...i })) || []
})

const itemsTotal = computed(() =>
  items.value.reduce((sum, row) => sum + Number(row.amount || 0), 0)
)

function addRow() {
  items.value.push({ name: '', spec: '', quantity: 1, unit_price: 0, amount: 0, category: '' })
}

async function onPrefillFile(file) {
  prefillLoading.value = true
  try {
    const { data } = await prefillFromImage(file.raw)
    prefillResult.value = data
    const low = new Set()
    for (const f of data.fields || []) {
      if (f.value === null || f.value === undefined) continue
      switch (f.field) {
        case 'doc_type':
          if (types.some((t) => t.value === f.value)) form.doc_type = f.value
          break
        case 'applicant': form.applicant = f.value; break
        case 'department': form.department = f.value; break
        case 'payee': form.payee = f.value; break
        case 'bank_account': form.bank_account = f.value; break
        case 'purpose': form.subject = f.value; break
        case 'amount': form.amount = Number(f.value) || 0; break
        case 'currency': form.currency = f.value || 'CNY'; break
        case 'contract_no': form.contract_no = f.value; break
        default: break
      }
      if (f.low_confidence) low.add(f.field)
    }
    // 识别金额但明细为空时，自动补一行明细，方便核对
    if (form.amount > 0 && items.value.length === 0) {
      items.value.push({
        name: form.subject || '费用项', spec: '', quantity: 1,
        unit_price: form.amount, amount: form.amount, category: '',
      })
    }
    lowConfFields.value = low
    if (data.success) ElMessage.success(data.message || '已填入，请核对')
    else ElMessage.warning(data.message || '未识别到有效字段')
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '识别失败，请手工填写')
  } finally {
    prefillLoading.value = false
  }
}

async function save() {
  saving.value = true
  try {
    const payload = {
      doc_type: form.doc_type,
      applicant: form.applicant,
      department: form.department,
      payee: form.payee,
      amount: Number(form.amount || 0),
      currency: form.currency,
      subject: form.subject,
      extra: { contract_no: form.contract_no },
      items: items.value.map((row) => ({
        name: row.name,
        spec: row.spec || '',
        quantity: Number(row.quantity || 0),
        unit_price: Number(row.unit_price || 0),
        amount: Number(row.amount || 0),
        category: row.category || '',
      })),
    }
    if (isEdit.value) await updateDocument(props.doc.id, payload, currentActor())
    else await createDocument(payload, currentActor())
    ElMessage.success(isEdit.value ? '单据已更新' : '单据已创建')
    emit('saved')
    emit('update:modelValue', false)
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  font-weight: 500;
  margin: 8px 0 10px;
}
.item-row {
  display: grid;
  grid-template-columns: 1.6fr 0.8fr 0.9fr 0.9fr 44px;
  gap: 6px;
  margin-bottom: 6px;
}
.sum-note {
  margin-top: 12px;
}
.prefill-bar {
  display: flex; align-items: center; justify-content: space-between;
  background: var(--el-fill-color-light); border-radius: 6px;
  padding: 8px 10px; margin-bottom: 14px;
}
.prefill-hint { font-size: 12px; color: var(--el-text-color-secondary); }
.prefill-note { margin-bottom: 14px; }
.prefill-summary { display: flex; flex-direction: column; gap: 2px; font-size: 12px; }
:deep(.low-conf .el-form-item__label) { color: var(--el-color-warning); }
:deep(.low-conf .el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--el-color-warning) inset;
}
</style>
