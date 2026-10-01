<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
const route = useRoute()
const collapsed = ref(false)
const mobileOpen = ref(false)
const pageTitle = computed(() => String(route.meta.title ?? '数据分析'))
const pageDescription = computed(() => String(route.meta.description ?? '制丝全流程水分链多维度稳态控制模型研究'))
watch(() => route.fullPath, () => { mobileOpen.value = false })
const groups = [
  { label: '数据分析', items: [
    { label: '数据看板', to: '/', icon: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z' },
    { label: '批次分析', to: '/batches', icon: 'M4 20V10 M12 20V4 M20 20v-7 M2 20h20' },
    { label: '质量分析', to: '/quality', icon: 'M12 3l8 3v6c0 5-8 9-8 9S4 17 4 12V6z M8 12l3 3 5-6' },
  ] },
  { label: '模型预测', items: [
    { label: '模型管理', to: '/model-management', icon: 'M12 3l9 5-9 5-9-5z M3 12l9 5 9-5 M3 16l9 5 9-5' },
    { label: '实时预测', to: '/realtime', icon: 'M2 12h4l3-8 6 16 3-8h4' },
    { label: '预测分析', to: '/forecast', icon: 'M3 19l6-7 4 3 8-11 M15 4h6v6 M3 3v18h18' },
    { label: '工序间预测控制', to: '/interstage-control', icon: 'M3 9h6v6H3z M15 9h6v6h-6z M9 12h6 M12 9l3 3-3 3' },
  ] },
  { label: '数据管理', items: [
    { label: '数据导入', to: '/imports', icon: 'M12 16V3 M7 8l5-5 5 5 M4 15v6h16v-6' },
    { label: '数据治理', to: '/data-governance', icon: 'M20 6c0 2-16 2-16 0s16-2 16 0z M4 6v6c0 2 16 2 16 0V6 M4 12v6c0 2 16 2 16 0v-6' },
    { label: '工艺流程', to: '/process-management', icon: 'M9 3h6v6H9z M3 15h6v6H3z M15 15h6v6h-6z M12 9v3 M6 15v-3h12v3' },
  ] },
]
</script>

<template>
  <div class="layout-shell" :class="{ collapsed }">
    <aside class="layout-side desktop-side">
      <div class="brand"><div class="brand-mark">水</div><div class="brand-copy"><strong>制丝水分稳态控制</strong><small>工业数据分析平台</small></div></div>
      <nav aria-label="主导航" class="menu-list">
        <div v-for="group in groups" :key="group.label" class="menu-group">
          <div class="group-label">{{ group.label }}</div>
          <router-link v-for="item in group.items" :key="item.to" :to="item.to" class="menu-item" :class="{ active: route.path === item.to }" :aria-current="route.path === item.to ? 'page' : undefined" :title="item.label">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="item.icon" /></svg><span>{{ item.label }}</span>
          </router-link>
        </div>
      </nav>
      <div class="side-footer"><span>制丝全流程水分链<br />多维度稳态控制模型研究</span></div>
      <button class="collapse-control" :aria-expanded="!collapsed" :aria-label="collapsed ? '展开导航' : '收起导航'" @click="collapsed = !collapsed">{{ collapsed ? '»' : '«' }}<span>收起导航</span></button>
    </aside>
    <el-drawer v-model="mobileOpen" title="制丝水分稳态控制" direction="ltr" size="280px" class="mobile-nav">
      <nav aria-label="移动导航" class="menu-list">
        <div v-for="group in groups" :key="group.label" class="menu-group"><div class="group-label">{{ group.label }}</div>
          <router-link v-for="item in group.items" :key="item.to" :to="item.to" class="menu-item" :class="{ active: route.path === item.to }" :aria-current="route.path === item.to ? 'page' : undefined">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="item.icon" /></svg><span>{{ item.label }}</span>
          </router-link>
        </div>
      </nav>
    </el-drawer>
    <main class="layout-main">
      <header class="topbar"><div class="heading-row"><button class="mobile-toggle" aria-label="打开导航" :aria-expanded="mobileOpen" @click="mobileOpen = true">☰</button><div><div class="page-eyebrow">制丝全流程 · 数据分析平台</div><h1>{{ pageTitle }}</h1></div><span class="platform-badge">工业分析</span></div><p>{{ pageDescription }}</p></header>
      <section class="content-panel"><router-view /></section>
    </main>
  </div>
</template>

<style scoped>
.layout-shell { display: grid; grid-template-columns: 232px minmax(0,1fr); min-height: 100vh; transition: grid-template-columns .2s ease; }
.layout-shell.collapsed { grid-template-columns: 76px minmax(0,1fr); }
.layout-side { position: sticky; top: 0; display: flex; flex-direction: column; height: 100vh; overflow-y: auto; padding: 24px 16px 16px; background: #0f172a; border-right: 1px solid var(--line-color); }
.brand { display: flex; gap: 12px; align-items: center; padding: 0 0 24px; border-bottom: 1px solid var(--line-color); white-space: nowrap; }
.brand-mark { display: grid; place-items: center; width: 40px; height: 40px; flex-shrink: 0; border-radius: 10px; border: 1px solid #20516c; background: var(--primary-soft); color: var(--primary-color); font-size: 20px; font-weight: 700; }
.brand-copy strong { font-size: 15px; }.brand-copy small { display: block; margin-top: 6px; color: var(--text-secondary); font-size: 11px; }
.menu-list { display: grid; gap: 24px; margin-top: 24px; }.menu-group { display: grid; gap: 6px; }.group-label { padding: 0 12px 6px; font-size: 11px; color: #8c9db5; letter-spacing: .08em; }
.menu-item { display: flex; align-items: center; gap: 12px; min-height: 42px; padding: 10px 12px; border-radius: 8px; color: var(--text-secondary); white-space: nowrap; border: 1px solid transparent; transition: background .15s,color .15s; }
.menu-item svg { width: 19px; height: 19px; flex-shrink: 0; }.menu-item:hover { background: #18253a; color: var(--text-main); }.menu-item.active { background: var(--primary-soft); border-color: #20516c; color: var(--primary-color); }
.side-footer { margin-top: auto; padding: 28px 10px 16px; font-size: 11px; line-height: 1.8; color: #8c9db5; }
.collapse-control { display: flex; gap: 12px; align-items: center; justify-content: center; padding: 10px; color: var(--text-secondary); background: transparent; border: 1px solid var(--line-color); border-radius: 8px; cursor: pointer; }
.collapsed .brand-copy, .collapsed .menu-item span, .collapsed .side-footer, .collapsed .collapse-control span { display: none; }.collapsed .group-label { height: 1px; overflow: hidden; padding: 0; background: var(--line-color); margin: 0 8px 8px; }.collapsed .menu-item { justify-content: center; padding: 10px; }.collapsed .collapse-control { margin-top: auto; }.collapsed .brand { justify-content: center; }
.layout-main { min-width: 0; padding: 24px 28px 32px; }.topbar { padding-bottom: 20px; border-bottom: 1px solid var(--line-color); }.heading-row { display: flex; align-items: center; gap: 12px; }.page-eyebrow { font-size: 11px; color: var(--text-secondary); margin-bottom: 6px; }.topbar h1 { margin: 0; font-size: 24px; line-height: 1.4; font-weight: 600; }.topbar p { margin: 10px 0 0; color: var(--text-secondary); font-size: 13px; line-height: 1.6; }.platform-badge { margin-left: auto; border: 1px solid var(--line-color); border-radius: 6px; padding: 6px 10px; font-size: 11px; color: var(--text-secondary); white-space: nowrap; }.content-panel { margin-top: 20px; }.mobile-toggle { display: none; background: var(--panel-bg); color: var(--text-main); border: 1px solid var(--line-color); border-radius: 8px; padding: 8px 12px; cursor: pointer; }
@media (max-width: 900px) { .layout-shell, .layout-shell.collapsed { grid-template-columns: minmax(0,1fr); }.desktop-side { display: none; }.mobile-toggle { display: block; }.layout-main { padding: 20px; } }
@media (max-width: 480px) { .layout-main { padding: 16px 12px; }.platform-badge { display: none; }.topbar h1 { font-size: 22px; } }
</style>
