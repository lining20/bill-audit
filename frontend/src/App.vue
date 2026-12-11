<template>
  <el-container class="layout">
    <el-aside width="210px" class="aside">
      <div class="logo">财务风控系统</div>
      <el-menu
        :default-active="route.path"
        router
        background-color="#1f2d3d"
        text-color="#c8d2de"
        active-text-color="#ffffff"
      >
        <el-menu-item v-for="menu in visibleMenus" :key="menu.path" :index="menu.path">
          {{ menu.label }}
        </el-menu-item>
      </el-menu>
    </el-aside>

    <el-container>
      <el-header class="header">
        <div class="head-left">
          <div class="brand">财务单据智能风险审核系统</div>
          <div class="meta">{{ identity.duty }}</div>
        </div>
        <el-dropdown trigger="click" @command="onSwitch">
          <div class="identity">
            <span class="identity-label">当前身份</span>
            <el-tag :type="roleTagType" size="small" effect="dark">{{ identity.role }}</el-tag>
            <span class="identity-name">{{ identity.name }}</span>
            <span class="identity-dept">{{ identity.dept }}</span>
            <span class="identity-arrow">切换</span>
          </div>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item
                v-for="item in IDENTITIES"
                :key="item.key"
                :command="item.key"
                :disabled="item.key === identity.key"
              >
                <span class="opt-name">{{ item.name }}</span>
                <span class="opt-role">{{ item.role }}</span>
                <span class="opt-dept">{{ item.dept }}</span>
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </el-header>
      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  IDENTITIES,
  canAccess,
  identity,
  visibleMenus,
  switchIdentity,
} from './stores/identity'

const route = useRoute()
const router = useRouter()

const roleTagType = computed(() => ({
  applicant: 'info',
  reviewer: 'warning',
  manager: 'danger',
  admin: 'success',
}[identity.key] || 'info'))

function onSwitch(key) {
  if (!switchIdentity(key)) return
  ElMessage.success(`已切换为 ${identity.name}（${identity.role}）`)
  if (!canAccess(route.path)) {
    router.push(identity.home)
  }
}
</script>

<style scoped>
.layout { min-height: 100vh; }
.aside { background: #1f2d3d; }
.logo {
  height: 60px;
  display: flex;
  align-items: center;
  padding: 0 20px;
  color: #fff;
  font-size: 16px;
  font-weight: 500;
  border-bottom: 0.5px solid rgba(255, 255, 255, 0.15);
}
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #fff;
  border-bottom: 0.5px solid #e4e7ed;
}
.head-left { display: flex; flex-direction: column; gap: 2px; }
.brand { font-size: 16px; font-weight: 500; }
.meta { font-size: 12px; color: #909399; }
.main { padding: 0 24px; background: #f5f7fa; }

.identity {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border: 0.5px solid #dcdfe6;
  border-radius: 8px;
  cursor: pointer;
  transition: border-color 0.15s;
}
.identity:hover { border-color: #409eff; }
.identity-label { font-size: 12px; color: #909399; }
.identity-name { font-size: 14px; font-weight: 500; color: #303133; }
.identity-dept { font-size: 12px; color: #909399; }
.identity-arrow { font-size: 12px; color: #409eff; }

.opt-name { font-weight: 500; }
.opt-role { margin-left: 8px; font-size: 12px; color: #909399; }
.opt-dept { margin-left: 4px; font-size: 12px; color: #c0c4cc; }
</style>
