<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { getInterstageStates, type InterstageState } from '@/api/interstage'
import { dataGroupsForLink } from '@/domain/interstageDataOptions'
import { interstageLinks, processStages, type InterstageLink } from '@/domain/processTopology'

const selectionStorageKey = 'interstage-planned-data-v1'
const selectedId = ref(interstageLinks[0].id)
const plannedData = ref<Record<string, string[]>>({})
const states = ref<InterstageState[]>([])
const loading = ref(false)
const loadError = ref('')

const selectedLink = computed<InterstageLink>(
  () => interstageLinks.find((link) => link.id === selectedId.value) ?? interstageLinks[0],
)
const selectedGroups = computed(() => dataGroupsForLink(selectedLink.value))
const selectedCount = computed(() => plannedData.value[selectedId.value]?.length ?? 0)
const totalCount = computed(() => selectedGroups.value.reduce((count, group) => count + group.options.length, 0))

function isPlanned(optionId: string): boolean {
  return plannedData.value[selectedId.value]?.includes(optionId) ?? false
}

function saveSelection(next: Record<string, string[]>) {
  plannedData.value = next
  try {
    localStorage.setItem(selectionStorageKey, JSON.stringify(next))
  } catch {
    // 浏览器禁用本地存储时，仍保留本次页面会话中的选择。
  }
}

function togglePlanned(optionId: string) {
  const current = plannedData.value[selectedId.value] ?? []
  const nextIds = current.includes(optionId)
    ? current.filter((id) => id !== optionId)
    : [...current, optionId]
  saveSelection({ ...plannedData.value, [selectedId.value]: nextIds })
}

function clearSelectedLink() {
  saveSelection({ ...plannedData.value, [selectedId.value]: [] })
}

function restoreSelection() {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(selectionStorageKey) ?? '{}')
    if (!stored || typeof stored !== 'object' || Array.isArray(stored)) return
    const restored: Record<string, string[]> = {}
    for (const link of interstageLinks) {
      const candidate = (stored as Record<string, unknown>)[link.id]
      if (!Array.isArray(candidate)) continue
      const validIds = new Set(dataGroupsForLink(link).flatMap((group) => group.options.map((option) => option.id)))
      restored[link.id] = [...new Set(candidate.filter((id): id is string => typeof id === 'string' && validIds.has(id)))]
    }
    plannedData.value = restored
  } catch {
    plannedData.value = {}
  }
}

function statusLabel(link: InterstageLink): string {
  if (loadError.value) return '状态未知'
  const state = states.value.find((item) => item.linkId === link.id)
  if (!state) return '待数据接入'
  if (state.status === 'READY') return '数据已接入'
  if (state.status === 'AWAITING_DATA') return '待数据接入'
  return state.status
}

async function loadStates() {
  loading.value = true
  loadError.value = ''
  try {
    const response = await getInterstageStates()
    states.value = response.data ?? []
  } catch {
    states.value = []
    loadError.value = '后端服务未启动或链路状态接口暂不可用'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  restoreSelection()
  void loadStates()
})
</script>

<template>
  <div class="interstage-page">
    <section class="intro-panel">
      <div>
        <p class="eyebrow">工序间预测控制</p>
        <h2>先把每段物料流转看清楚</h2>
        <p>沿用当前工艺图的 {{ processStages.length }} 个工序节点、{{ interstageLinks.length }} 段衔接。实际物流顺序和可调设备待烟厂现场核对。</p>
      </div>
      <el-button plain :loading="loading" @click="loadStates">刷新数据状态</el-button>
    </section>

    <el-alert
      v-if="loadError"
      type="error"
      :title="loadError"
      description="流程结构仍可查看；当前无法判断链路数据接入状态。"
      show-icon
      :closable="false"
    />
    <el-alert
      v-else
      type="info"
      title="逐段实测与模型尚未接入"
      description="现有预测分析页展示的是历史批次的稳态水分传递关系。本页预留传送、贮柜和环境条件下的下一工序入口预测位置。"
      show-icon
      :closable="false"
    />

    <el-card shadow="hover" v-loading="loading">
      <template #header>
        <div class="card-heading">
          <span>选择工序衔接段</span>
          <small>横向滚动查看全部 {{ interstageLinks.length }} 段</small>
        </div>
      </template>
      <div class="link-track" aria-label="工序间链路">
        <button
          v-for="link in interstageLinks"
          :key="link.id"
          type="button"
          class="link-button"
          :class="{ selected: link.id === selectedId }"
          :aria-pressed="link.id === selectedId"
          @click="selectedId = link.id"
        >
          <span class="link-code">{{ link.id }}</span>
          <strong>{{ link.from.name }} → {{ link.to.name }}</strong>
          <span class="link-status">拟采集 {{ plannedData[link.id]?.length ?? 0 }} 项 · {{ statusLabel(link) }}</span>
        </button>
      </div>
    </el-card>

    <div class="detail-grid">
      <el-card shadow="hover" class="measurement-card">
        <template #header>
          <div class="card-heading">
            <span>{{ selectedLink.from.name }} → {{ selectedLink.to.name }}</span>
            <el-tag type="info" effect="plain">{{ selectedLink.kind }}</el-tag>
          </div>
        </template>
        <p class="focus-text">{{ selectedLink.focus }}</p>
        <div class="selection-heading">
          <div>
            <h3>拟采集数据选择</h3>
            <p>已选 {{ selectedCount }}/{{ totalCount }} 项。勾选只记录调研计划，不代表测点已存在或数据已接入。</p>
          </div>
          <el-button text :disabled="selectedCount === 0" @click="clearSelectedLink">清空本段</el-button>
        </div>
        <div class="measure-grid">
          <div v-for="group in selectedGroups" :key="group.title" class="measure-group">
            <h3>{{ group.title }} <small>{{ group.purpose }}</small></h3>
            <button
              v-for="option in group.options"
              :key="option.id"
              type="button"
              class="data-option"
              :aria-pressed="isPlanned(option.id)"
              @click="togglePlanned(option.id)"
            >
              <span class="option-check" aria-hidden="true">{{ isPlanned(option.id) ? '✓' : '' }}</span>
              <span>{{ option.label }}</span>
            </button>
          </div>
        </div>
      </el-card>

      <el-card shadow="hover" class="model-card">
        <template #header>预测与控制位置</template>
        <div class="model-section">
          <span class="section-label">预测目标</span>
          <strong>到达 {{ selectedLink.to.name }} 时的物料温度与含水率</strong>
          <p>预测结果：{{ loadError ? '状态未知' : '待模型与实测数据接入' }}</p>
        </div>
        <div class="model-section">
          <span class="section-label">候选控制量 · 现场待确认</span>
          <div class="control-tags">
            <el-tag v-for="control in selectedLink.candidateControls" :key="control" type="info" effect="plain">
              {{ control }}
            </el-tag>
          </div>
          <p>控制建议须在测点、可调范围和模型效果确认后给出。</p>
        </div>
        <div class="read-only-note">当前仅展示数据与模型结构，不执行设备控制。</div>
      </el-card>
    </div>
  </div>
</template>

<style scoped>
.interstage-page { display: grid; gap: 20px; }
.intro-panel { display: flex; align-items: flex-start; justify-content: space-between; gap: 20px; padding: 24px 28px; border: 1px solid var(--line-color); border-radius: 16px; background: linear-gradient(115deg, #eaf3ff, #fff); }
.intro-panel h2 { margin: 4px 0 8px; font-size: 23px; color: var(--text-main); }
.intro-panel p { margin: 0; color: var(--text-secondary); line-height: 1.6; }
.intro-panel .eyebrow { color: var(--primary-color); font-size: 13px; font-weight: 700; }
.card-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.card-heading small { color: var(--text-secondary); font-weight: 400; }
.link-track { display: flex; gap: 10px; overflow-x: auto; padding: 2px 2px 10px; }
.link-button { display: grid; gap: 7px; flex: 0 0 180px; min-height: 104px; padding: 12px; text-align: left; border: 1px solid var(--line-color); border-radius: 12px; background: var(--panel-soft); color: var(--text-main); cursor: pointer; }
.link-button.selected { border-color: var(--primary-color); background: var(--primary-soft); box-shadow: 0 4px 12px rgba(74, 144, 226, .14); }
.link-button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
.link-button strong { font-size: 13px; line-height: 1.35; }
.link-code { color: var(--primary-color); font-size: 12px; font-weight: 700; }
.link-status { color: var(--text-secondary); font-size: 12px; }
.detail-grid { display: grid; grid-template-columns: minmax(0, 1.65fr) minmax(280px, 1fr); gap: 20px; align-items: start; }
.focus-text { margin: 0 0 18px; color: var(--text-secondary); line-height: 1.6; }
.measure-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.measure-group { padding: 14px; border: 1px solid var(--line-color); border-radius: 12px; background: var(--panel-soft); }
.selection-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
.selection-heading h3 { margin: 0 0 5px; color: var(--text-main); font-size: 15px; }
.selection-heading p { margin: 0; color: var(--text-secondary); font-size: 13px; line-height: 1.6; }
.measure-group h3 { display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 9px; color: var(--text-main); font-size: 14px; }
.measure-group h3 small { color: var(--text-secondary); font-size: 11px; font-weight: 400; }
.data-option { display: flex; align-items: flex-start; gap: 8px; width: 100%; margin: 9px 0; padding: 0; border: 0; background: transparent; color: var(--text-secondary); font: inherit; font-size: 13px; line-height: 1.5; text-align: left; cursor: pointer; }
.data-option:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
.option-check { display: inline-flex; flex: none; align-items: center; justify-content: center; width: 14px; height: 14px; margin-top: 2px; border: 1px solid #9aabc0; border-radius: 3px; color: #fff; font-size: 11px; line-height: 1; }
.data-option[aria-pressed="true"] .option-check { border-color: var(--primary-color); background: var(--primary-color); }
.model-section { padding: 4px 0 18px; border-bottom: 1px solid var(--line-color); }
.model-section + .model-section { padding-top: 18px; }
.model-section strong { display: block; margin: 8px 0; line-height: 1.5; color: var(--text-main); }
.model-section p { margin: 8px 0 0; color: var(--text-secondary); font-size: 13px; line-height: 1.6; }
.section-label { color: var(--primary-color); font-size: 13px; font-weight: 700; }
.control-tags { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.read-only-note { margin-top: 18px; padding: 12px; border-radius: 10px; background: var(--panel-soft); color: var(--text-secondary); font-size: 13px; }
@media (max-width: 900px) { .detail-grid { grid-template-columns: 1fr; } }
@media (max-width: 640px) { .intro-panel { flex-direction: column; padding: 18px; } .measure-grid { grid-template-columns: 1fr; } .card-heading { align-items: flex-start; flex-direction: column; } }
</style>
