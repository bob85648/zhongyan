<script setup lang="ts">
/**
 * 文件名称：HomeView
 * 文件说明：系统首页（分析概览），负责展示正式库概览、多批次对比图与批次统计表。
 * 业务职责：
 * 1. 筛选链路为 工序 -> 数据类别；单批次趋势与异常明细统一收敛在"批次分析"页，
 *    首页不再重复承载，避免两页功能雷同。
 * 2. 工序或数据类别切换时刷新多批次对比与统计表。
 * 3. 对无数据场景进行显式提示，确保首页分析结果对业务人员可理解、可判断。
 * 开发者：czd
 */
import * as echarts from '@/charts/runtime'
import { initChart, useChartResize } from '@/charts/theme'
import { ElMessage } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  getBatchStatistics,
  getComparison,
  getOverview,
  getProcesses,
  getVariables,
  type BatchStatistic,
  type ComparisonPoint,
  type DemoOverview,
  type ProcessOption,
  type VariableOption,
} from '@/api/demo'
import { getHealth } from '@/api/system'
import { useSystemStore } from '@/stores/system'

const systemStore = useSystemStore()

const healthStatus = ref('检测中...')
const overview = ref<DemoOverview | null>(null)
const processes = ref<ProcessOption[]>([])
const variables = ref<VariableOption[]>([])
const comparisonPoints = ref<ComparisonPoint[]>([])
const batchStatistics = ref<BatchStatistic[]>([])

const selectedProcessId = ref<number>()
const selectedVariableId = ref<string>()

const loadingProcessScoped = ref(false)
const loadingChartData = ref(false)

const comparisonChartRef = ref<HTMLDivElement>()

let comparisonChart: echarts.ECharts | null = null
let processRequestToken = 0
let chartRequestToken = 0

const selectedVariableLabel = computed(() => {
  return variables.value.find((item) => item.id === selectedVariableId.value)?.variableName ?? '未选择数据类别'
})

async function loadPage() {
  try {
    const [health, , overviewResponse, processResponse] = await Promise.all([
      getHealth(),
      systemStore.fetchInfo(),
      getOverview(),
      getProcesses(),
    ])

    healthStatus.value = health.data.status
    overview.value = overviewResponse.data
    processes.value = processResponse.data

    if (!processes.value.length) {
      return
    }

    selectedProcessId.value = processes.value[0].id
    await loadProcessScopedData(processes.value[0].id)
  } catch (error) {
    healthStatus.value = 'DOWN'
    ElMessage.error('首页初始化失败，请检查后端服务、数据库连接和正式库初始化状态')
  }
}

async function loadProcessScopedData(processId: number) {
  const currentToken = ++processRequestToken
  loadingProcessScoped.value = true
  variables.value = []
  comparisonPoints.value = []
  batchStatistics.value = []
  selectedVariableId.value = undefined

  try {
    const [variableResponse, statisticResponse] = await Promise.all([
      getVariables(processId),
      getBatchStatistics(processId),
    ])

    if (currentToken !== processRequestToken) {
      return
    }

    variables.value = variableResponse.data
    batchStatistics.value = statisticResponse.data
    selectedVariableId.value = variables.value[0]?.id

    if (!selectedVariableId.value) {
      await nextTick()
      renderComparisonChart()
      return
    }

    await loadComparison(processId, selectedVariableId.value)
  } catch (error) {
    ElMessage.error('首页筛选数据加载失败，请确认当前工序已完成正式数据导入')
  } finally {
    if (currentToken === processRequestToken) {
      loadingProcessScoped.value = false
    }
  }
}

async function loadComparison(processId: number, variableId: string) {
  const currentToken = ++chartRequestToken
  loadingChartData.value = true

  try {
    const comparisonResponse = await getComparison(processId, variableId)
    if (currentToken !== chartRequestToken) {
      return
    }
    comparisonPoints.value = comparisonResponse.data
    await nextTick()
    renderComparisonChart()
  } catch (error) {
    if (currentToken === chartRequestToken) {
      comparisonPoints.value = []
      await nextTick()
      renderComparisonChart()
    }
    ElMessage.error('多批次对比加载失败，请确认当前筛选条件存在可分析的数据点')
  } finally {
    if (currentToken === chartRequestToken) {
      loadingChartData.value = false
    }
  }
}

/** 比率字段（0~1）统一转百分比展示，数值字段固定 3 位小数，避免裸浮点刷屏 */
function formatRatePercent(value: number | null | undefined) {
  return value === null || value === undefined ? '--' : `${(value * 100).toFixed(2)}%`
}

function formatMetricNumber(value: number | null | undefined) {
  return value === null || value === undefined ? '--' : Number(value).toFixed(3)
}

function renderComparisonChart() {
  if (!comparisonChartRef.value) {
    return
  }

  comparisonChart ??= initChart(comparisonChartRef.value)
  const hasData = comparisonPoints.value.length > 0

  comparisonChart.setOption({
    color: ['#a78bfa', '#38bdf8'],
    tooltip: {
      trigger: 'axis',
      backgroundColor: '#1c293e',
      borderColor: '#29364b',
      textStyle: { color: '#9aaac0' },
    },
    legend: {
      type: 'scroll',
      top: 0,
      data: ['均值', '标准差'],
      textStyle: { color: '#9aaac0' },
    },
    grid: { left: 12, right: 20, top: 44, bottom: 40, containLabel: true },
    xAxis: {
      type: 'category',
      data: comparisonPoints.value.map((item) => item.batchCode),
      axisLine: { lineStyle: { color: '#29364b' } },
      axisLabel: { color: '#9aaac0' },
    },
    yAxis: [
      {
        type: 'value',
        name: '均值',
        nameTextStyle: { color: '#9aaac0' },
        axisLabel: { color: '#9aaac0' },
        splitLine: { lineStyle: { color: '#29364b' } },
      },
      {
        type: 'value',
        name: '标准差',
        nameTextStyle: { color: '#9aaac0' },
        axisLabel: { color: '#9aaac0' },
        splitLine: { show: false },
      },
    ],
    graphic: hasData
      ? []
      : [
          {
            type: 'text',
            left: 'center',
            top: 'middle',
            style: {
              text: '当前数据类别暂无多批次对比结果',
              fill: '#7dd3fc',
              fontSize: 16,
            },
          },
        ],
    series: [
      {
        name: '均值',
        type: 'bar',
        data: comparisonPoints.value.map((item) => item.meanValue),
        barMaxWidth: 36,
        itemStyle: {
          borderRadius: [10, 10, 0, 0],
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: '#7dd3fc' },
            { offset: 1, color: '#38bdf8' },
          ]),
        },
      },
      {
        name: '标准差',
        type: 'line',
        yAxisIndex: 1,
        data: comparisonPoints.value.map((item) => item.stdValue),
        lineStyle: { width: 3, color: '#a78bfa' },
        itemStyle: { color: '#a78bfa' },
        symbolSize: 7,
        smooth: true,
      },
    ],
  })
}

watch(selectedProcessId, async (processId, oldProcessId) => {
  if (!processId || oldProcessId === undefined || processId === oldProcessId) {
    return
  }
  await loadProcessScopedData(processId)
})

watch(selectedVariableId, async (variableId, oldVariableId) => {
  if (!selectedProcessId.value || !variableId || variableId === oldVariableId) {
    return
  }
  if (loadingProcessScoped.value) {
    return
  }
  await loadComparison(selectedProcessId.value, variableId)
})

function handleResize() {
  comparisonChart?.resize()
}

onMounted(() => {
  void loadPage()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  comparisonChart?.dispose()
  comparisonChart = null
})

useChartResize([comparisonChartRef], () => [comparisonChart])
</script>

<template>
  <div class="home-grid">
    <section class="hero-card">
      <div class="hero-copy">
        <span class="hero-tag">历史数据总览</span>
        <h2>生产数据概况</h2>
        <p>
          首页聚焦正式库历史数据的快速浏览与筛选分析，帮助业务人员从工序、批次和数据类别三个维度快速定位问题批次与关键指标。
        </p>
      </div>
      <div class="hero-metrics">
        <div class="metric-card">
          <span class="metric-label">服务状态</span>
          <strong>{{ healthStatus }}</strong>
        </div>
        <div class="metric-card">
          <span class="metric-label">系统名称</span>
          <strong>{{ systemStore.info?.systemName ?? '--' }}</strong>
        </div>
        <div class="metric-card">
          <span class="metric-label">运行环境</span>
          <strong>{{ systemStore.info?.environment ?? '--' }}</strong>
        </div>
        <div class="metric-card">
          <span class="metric-label">接入工序</span>
          <strong>{{ overview?.processCount ?? 0 }}</strong>
        </div>
      </div>
    </section>

    <section class="stats-grid">
      <el-card shadow="hover">
        <template #header>正式库数据概览</template>
        <div class="stats-row">
          <div><strong>{{ overview?.processCount ?? 0 }}</strong><span>工序</span></div>
          <div><strong>{{ overview?.variableCount ?? 0 }}</strong><span>指标</span></div>
          <div><strong>{{ overview?.batchCount ?? 0 }}</strong><span>批次</span></div>
          <div><strong>{{ overview?.dataPointCount ?? 0 }}</strong><span>数据点</span></div>
        </div>
        <div class="process-tags">
          <el-tag v-for="name in overview?.processNames ?? []" :key="name" effect="plain">{{ name }}</el-tag>
        </div>
      </el-card>

      <el-card shadow="hover">
        <template #header>分析筛选</template>
        <div class="filter-grid">
          <el-select v-model="selectedProcessId" placeholder="请选择工序" :loading="loadingProcessScoped">
            <el-option v-for="item in processes" :key="item.id" :label="item.processName" :value="item.id" />
          </el-select>
          <el-select v-model="selectedVariableId" placeholder="请选择数据类别" :loading="loadingChartData">
            <el-option
              v-for="item in variables"
              :key="item.id"
              :label="item.variableName"
              :value="item.id"
            />
          </el-select>
        </div>
      </el-card>
    </section>

    <section class="chart-grid">
      <el-card shadow="hover">
        <template #header>{{ selectedVariableLabel }} 多批次对比</template>
        <div ref="comparisonChartRef" class="chart-box"></div>
      </el-card>

      <el-card shadow="hover" class="nav-card">
        <template #header>深入分析入口</template>
        <p class="nav-tip">按批次、质量、预测和数据完整性继续查看分析结果。</p>
        <div class="nav-actions">
          <router-link to="/batches">
            <el-button type="primary" plain>批次分析：单批次趋势 / 异常明细</el-button>
          </router-link>
          <router-link to="/quality">
            <el-button plain>质量分析：等级分层 / 缺失异常率</el-button>
          </router-link>
          <router-link to="/forecast">
            <el-button plain>预测分析：提前预测 / 预警 / 传递链</el-button>
          </router-link>
          <router-link to="/data-governance">
            <el-button plain>数据治理：完整性得分 / 导入健康度</el-button>
          </router-link>
        </div>
      </el-card>
    </section>

    <el-card shadow="hover">
      <template #header>批次统计明细</template>
      <el-table :data="batchStatistics" stripe>
        <el-table-column prop="batchCode" label="批次" min-width="160" />
        <el-table-column prop="variableName" label="指标" min-width="220" />
        <el-table-column label="均值">
          <template #default="{ row }">{{ formatMetricNumber(row.meanValue) }}</template>
        </el-table-column>
        <el-table-column label="标准差">
          <template #default="{ row }">{{ formatMetricNumber(row.stdValue) }}</template>
        </el-table-column>
        <el-table-column label="最小值">
          <template #default="{ row }">{{ formatMetricNumber(row.minValue) }}</template>
        </el-table-column>
        <el-table-column label="最大值">
          <template #default="{ row }">{{ formatMetricNumber(row.maxValue) }}</template>
        </el-table-column>
        <el-table-column label="缺失率">
          <template #default="{ row }">{{ formatRatePercent(row.missingRate) }}</template>
        </el-table-column>
        <el-table-column label="统计异常率">
          <template #default="{ row }">{{ formatRatePercent(row.statOutlierRate) }}</template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
.home-grid {
  display: grid;
  gap: 20px;
}

.hero-card {
  display: grid;
  grid-template-columns: minmax(0,1.4fr) minmax(0,1fr);
  gap: 20px;
  padding: 28px;
  border-radius: 12px;
  background: var(--panel-bg);
  border: 1px solid var(--line-color);
  box-shadow: var(--shadow-soft);
}

.hero-tag {
  display: inline-block;
  padding: 6px 12px;
  border-radius: 999px;
  background: var(--primary-soft);
  color: var(--primary-color);
  font-size: 12px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.hero-copy h2 {
  margin: 18px 0 12px;
  font-size: 20px;
  color: var(--text-main);
}

.hero-copy p {
  margin: 0;
  line-height: 1.7;
  color: var(--text-secondary);
}

.hero-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.metric-card {
  display: grid;
  gap: 10px;
  padding: 18px 20px;
  border-radius: 10px;
  background: #162033;
  border: 1px solid var(--line-color);
}

.metric-label {
  font-size: 13px;
  color: var(--text-secondary);
}

.metric-card strong {
  overflow-wrap: anywhere;
  font-size: 18px;
  color: var(--text-main);
}

.stats-grid {
  display: grid;
  grid-template-columns: minmax(0,1.2fr) minmax(0,1fr);
  gap: 20px;
}

.chart-grid {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(260px, 1fr);
  gap: 20px;
}

.stats-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.stats-row div {
  display: grid;
  gap: 8px;
  padding: 16px;
  border-radius: 16px;
  background: var(--panel-soft);
  border: 1px solid var(--line-color);
}

.stats-row strong {
  font-size: 26px;
  color: var(--primary-color);
}

.stats-row span {
  color: var(--text-secondary);
}

.process-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 18px;
}

.filter-grid {
  display: grid;
  gap: 14px;
}

.nav-tip {
  margin: 0 0 14px;
  color: var(--text-secondary);
  line-height: 1.7;
}

.nav-actions {
  display: grid;
  gap: 12px;
}

.nav-actions :deep(.el-button) {
  width: 100%;
  justify-content: flex-start;
}

.chart-box {
  height: 340px;
  border-radius: 16px;
}

@media (max-width: 1100px) {
  .hero-card,
  .stats-grid,
  .chart-grid {
    grid-template-columns: 1fr;
  }

  .stats-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
