<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()

const pageTitle = computed(() => String(route.meta.title ?? '襄阳卷烟厂制丝水分链路分析系统'))
const pageDescription = computed(() => String(route.meta.description ?? ''))

const navItems = [
  { label: '制丝总览看板', to: '/' },
  { label: '工序过程分析', to: '/process' },
  { label: '水分链路追溯', to: '/linkage' },
  { label: '质量指标分析', to: '/quality' },
  { label: '数据治理台账', to: '/governance' },
  { label: '基础数据字典', to: '/master' },
  { label: '水分预测模型', to: '/forecast' },
]
</script>

<template>
  <div class="layout-shell">
    <aside class="layout-side">
      <div class="brand">
        <div class="brand-title">襄阳卷烟厂</div>
        <div class="brand-subtitle">制丝水分链路分析系统</div>
      </div>
      <nav class="menu-list">
        <router-link
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="menu-item"
          active-class="active"
        >
          {{ item.label }}
        </router-link>
      </nav>
    </aside>

    <main class="layout-main">
      <header class="topbar">
        <h1>{{ pageTitle }}</h1>
        <p>{{ pageDescription }}</p>
      </header>
      <section class="content-panel">
        <router-view />
      </section>
    </main>
  </div>
</template>

<style scoped>
.layout-shell {
  display: grid;
  grid-template-columns: 240px 1fr;
  height: 100vh;
  overflow: hidden;
}

.layout-side {
  height: 100vh;
  overflow-y: auto;
  padding: 24px 16px;
  background: linear-gradient(180deg, #dcecff 0%, #cfe3fb 100%);
  color: var(--text-main);
  border-right: 1px solid var(--line-color);
}

.brand {
  padding: 8px 8px 24px;
  border-bottom: 1px solid rgba(74, 144, 226, 0.16);
}

.brand-title {
  font-size: 22px;
  font-weight: 700;
  color: #244c7a;
}

.brand-subtitle {
  margin-top: 6px;
  font-size: 12px;
  color: #6887ab;
}

.menu-list {
  margin-top: 20px;
  display: grid;
  gap: 10px;
}

.menu-item {
  padding: 11px 14px;
  border-radius: 12px;
  color: #426488;
  background: rgba(255, 255, 255, 0.72);
  border: 1px solid rgba(134, 178, 228, 0.3);
  transition: all 0.2s ease;
}

.menu-item.active {
  background: linear-gradient(180deg, #ffffff 0%, #eef6ff 100%);
  color: var(--primary-color);
  border-color: rgba(74, 144, 226, 0.4);
  box-shadow: 0 8px 18px rgba(74, 144, 226, 0.12);
}

.layout-main {
  height: 100vh;
  overflow-y: auto;
  padding: 24px 28px;
}

.topbar h1 {
  margin: 0;
  font-size: 26px;
  color: var(--text-main);
}

.topbar p {
  margin: 8px 0 0;
  color: var(--text-secondary);
}

.content-panel {
  margin-top: 20px;
}

@media (max-width: 900px) {
  .layout-shell {
    grid-template-columns: 1fr;
  }

  .layout-side {
    height: auto;
    overflow: visible;
  }
}
</style>
