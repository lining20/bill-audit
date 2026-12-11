<template>
  <div class="voucher-panel">
    <div class="section-head">
      <span>凭证附件与识别结果</span>
      <el-upload
        :auto-upload="false"
        :show-file-list="false"
        accept=".pdf,.png,.jpg,.jpeg"
        :on-change="onFileChange"
      >
        <el-button size="small" type="primary" plain>上传凭证</el-button>
      </el-upload>
    </div>

    <el-empty v-if="!vouchers.length" description="暂无凭证，点击右上角上传" :image-size="60" />

    <div v-for="v in vouchers" :key="v.id" class="voucher-card">
      <div class="voucher-head">
        <div class="voucher-title">
          <span class="file-icon">{{ v.file_type.toUpperCase() }}</span>
          <span>{{ v.file_name }}</span>
          <el-tag :type="statusType(v.parse_status)" size="small">{{ statusLabel(v.parse_status) }}</el-tag>
          <el-tag v-if="v.source" size="small" type="info">{{ v.source === 'fixture' ? '样例数据' : '云识别' }}</el-tag>
        </div>
        <div class="voucher-actions">
          <el-button size="small" @click="preview(v)">预览原件</el-button>
          <el-button
            size="small"
            type="primary"
            :loading="parsingId === v.id"
            :disabled="v.parse_status === 'parsed'"
            @click="parse(v)"
          >解析</el-button>
          <el-button size="small" type="danger" plain @click="remove(v)">删除</el-button>
        </div>
      </div>

      <div v-if="v.fields?.length" class="field-area">
        <el-table :data="v.fields" size="small" border>
          <el-table-column prop="field_name" label="字段" width="150">
            <template #default="{ row }">{{ fieldLabel(row.field_name) }}</template>
          </el-table-column>
          <el-table-column prop="field_value" label="识别值" min-width="160" />
          <el-table-column label="置信度" width="110">
            <template #default="{ row }">
              <el-tag :type="confType(row.confidence)" size="small">
                {{ (row.confidence * 100).toFixed(0) }}%
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="page" label="页码" width="70" align="center" />
          <el-table-column label="原文片段" min-width="200">
            <template #default="{ row }">
              <span class="raw-text">{{ row.raw_text || '-' }}</span>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <div v-else-if="v.parse_status === 'parsed'" class="no-fields">未识别到字段</div>
    </div>

    <el-dialog v-model="previewVisible" :title="previewName" width="70%">
      <div v-if="previewType === 'pdf'" class="pdf-holder">
        <iframe :src="previewUrl" width="100%" height="560" />
      </div>
      <div v-else class="img-holder">
        <img :src="previewUrl" alt="凭证原件" />
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  listVouchers, uploadVoucher, parseVoucher, deleteVoucher, voucherFileUrl,
} from '../api/vouchers'

const props = defineProps({ documentId: String })
const vouchers = ref([])
const parsingId = ref(null)
const previewVisible = ref(false)
const previewUrl = ref('')
const previewName = ref('')
const previewType = ref('')

const statusMap = { pending: '待解析', parsed: '已解析', failed: '解析失败' }
const statusTypeMap = { pending: 'warning', parsed: 'success', failed: 'danger' }
const statusType = (s) => statusTypeMap[s] || 'info'
const statusLabel = (s) => statusMap[s] || s

const fieldLabels = {
  invoice_code: '发票代码', invoice_no: '发票号码', total_amount: '价税合计',
  tax_amount: '税额', net_amount: '不含税金额', invoice_date: '开票日期',
  seller: '销售方', buyer: '购买方', seller_tax_no: '销售方税号', buyer_tax_no: '购买方税号',
  contract_no: '合同编号', contract_amount: '合同金额', payment_ratio: '付款比例',
  payment_stage: '付款阶段', payee_account: '收款账号', payee_bank: '开户银行',
  item_name: '项目名称', amount: '金额', date: '日期', remarks: '备注',
}
const fieldLabel = (name) => fieldLabels[name] || name

const confType = (c) => (c >= 0.9 ? 'success' : c >= 0.75 ? 'warning' : 'danger')

async function load() {
  if (!props.documentId) return
  const { data } = await listVouchers(props.documentId)
  vouchers.value = data.items.map((v) => ({ ...v, source: v._source || null }))
}

watch(() => props.documentId, load, { immediate: true })

async function onFileChange(file) {
  try {
    await uploadVoucher(props.documentId, file.raw)
    ElMessage.success('上传成功')
    await load()
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '上传失败')
  }
}

async function parse(v) {
  parsingId.value = v.id
  try {
    const { data } = await parseVoucher(v.id)
    const target = vouchers.value.find((x) => x.id === v.id)
    if (target) {
      target.parse_status = data.parse_status
      target.fields = data.fields
      target.source = data.source
    }
    if (data.warnings?.length) ElMessage.warning(data.warnings.join('；'))
    else ElMessage.success(`解析完成，抽出 ${data.field_count} 个字段`)
  } catch (err) {
    ElMessage.error(err.response?.data?.detail || '解析失败')
  } finally {
    parsingId.value = null
  }
}

async function remove(v) {
  try {
    await ElMessageBox.confirm(`删除凭证「${v.file_name}」？`, '提示', { type: 'warning' })
    await deleteVoucher(v.id)
    ElMessage.success('已删除')
    await load()
  } catch (err) {
    if (err !== 'cancel' && err?.message !== 'cancel') {
      ElMessage.error('删除失败')
    }
  }
}

function preview(v) {
  previewUrl.value = voucherFileUrl(v.id)
  previewName.value = v.file_name
  previewType.value = v.file_type
  previewVisible.value = true
}
</script>

<style scoped>
.voucher-panel { margin-top: 8px; }
.section-head {
  display: flex; align-items: center; justify-content: space-between;
  font-size: 14px; font-weight: 500; margin-bottom: 12px;
}
.voucher-card { border: 1px solid var(--el-border-color); border-radius: 6px; padding: 12px; margin-bottom: 12px; }
.voucher-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.voucher-title { display: flex; align-items: center; gap: 8px; font-size: 13px; }
.file-icon { font-size: 11px; background: var(--el-fill-color-light); padding: 2px 6px; border-radius: 3px; }
.voucher-actions { display: flex; gap: 6px; }
.field-area { margin-top: 12px; }
.raw-text { color: var(--el-text-color-secondary); font-size: 12px; }
.no-fields { color: var(--el-text-color-secondary); font-size: 12px; margin-top: 8px; }
.img-holder { text-align: center; }
.img-holder img { max-width: 100%; max-height: 560px; }
.pdf-holder { height: 560px; }
</style>
