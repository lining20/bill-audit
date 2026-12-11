<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>系统健康检查</h2>
        <p class="subtitle">S0 骨架验收：前后端通信、PostgreSQL 真实连接、配置脱敏</p>
      </div>
      <el-button type="primary" :loading="loading" @click="load">重新检测</el-button>
    </div>

    <el-row :gutter="16">
      <el-col :span="8">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span>后端服务</span>
              <el-tag :type="tagType(service)">{{ tagText(service) }}</el-tag>
            </div>
          </template>
          <el-descriptions :column="1" size="small">
            <el-descriptions-item label="状态">{{ service.data?.status || service.error || '检测中' }}</el-descriptions-item>
            <el-descriptions-item label="服务名">{{ service.data?.service || '-' }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span>PostgreSQL</span>
              <el-tag :type="tagType(database)">{{ tagText(database) }}</el-tag>
            </div>
          </template>
          <el-descriptions :column="1" size="small">
            <el-descriptions-item label="状态">{{ database.data?.status || database.error || '检测中' }}</el-descriptions-item>
            <el-descriptions-item label="库名">{{ database.data?.db_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="版本">{{ shortVersion(database.data?.version) }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="never">
          <template #header>
            <div class="card-head">
              <span>模型与配置</span>
              <el-tag :type="tagType(config)">{{ tagText(config) }}</el-tag>
            </div>
          </template>
          <el-descriptions :column="1" size="small">
            <el-descriptions-item label="模型">{{ config.data?.model || '-' }}</el-descriptions-item>
            <el-descriptions-item label="接口">{{ config.data?.base_url || '-' }}</el-descriptions-item>
            <el-descriptions-item label="Key">{{ config.data?.api_key || config.error || '-' }}</el-descriptions-item>
            <el-descriptions-item label="样例模式">{{ config.data?.fixture_mode ? '开' : '关' }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>
    </el-row>

    <el-alert
      class="note"
      title="说明"
      type="info"
      :closable="false"
      description="S0 只验证基础设施连通性；单据 CRUD、凭证解析与风控工作台将在 S1~S4 逐步接入。"
    />
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { getHealth, getDbHealth, getConfigHealth } from '../api/health'

const service = reactive({ loading: true, data: null, error: '' })
const database = reactive({ loading: true, data: null, error: '' })
const config = reactive({ loading: true, data: null, error: '' })
const loading = ref(false)

function tagType(item) {
  if (item.loading) return 'info'
  return item.data ? 'success' : 'danger'
}

function tagText(item) {
  if (item.loading) return '检测中'
  return item.data ? '正常' : '异常'
}

function shortVersion(version) {
  if (!version) return '-'
  return version.split(',')[0]
}

async function check(target, api) {
  target.loading = true
  target.error = ''
  try {
    const res = await api()
    target.data = res.data
  } catch (err) {
    target.error = err.response?.data?.detail || err.message || '请求失败'
  } finally {
    target.loading = false
  }
}

async function load() {
  loading.value = true
  await Promise.all([
    check(service, getHealth),
    check(database, getDbHealth),
    check(config, getConfigHealth),
  ])
  loading.value = false
}

onMounted(load)
</script>

<style scoped>
.page {
  padding: 24px 0;
}
.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 20px;
}
h2 {
  margin: 0 0 6px;
  font-size: 20px;
  font-weight: 500;
}
.subtitle {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.note {
  margin-top: 20px;
}
</style>
