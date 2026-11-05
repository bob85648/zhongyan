<script setup lang="ts">
/**
 * 文件名称：DataGovernanceView
 * 文件说明：数据治理页。全部指标来自正式库实时计算（/api/governance/overview），
 * 无任何演示占位数据：数据资产盘点、各工序完整性（缺失率/统计异常率/得分）、
 * 导入任务健康度与最近导入记录。库内无数据时展示引导空态。
 * 主要职责：
 * 1. 加载治理总览并渲染指标卡、完整性图表与明细表。
 * 2. 完整性得分 = 100 × (1−缺失率) × (1−统计异常率)，口径与质量分析一致（3σ）。
 * 开发者：czd
 */
import * as echarts from '@/charts/runtime'
import { initChart, useChartResize } from '@/charts/theme'
import { ElMessage } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { getGovernanceOverview, type GovernanceOverview } from '@/api/governance'

const overview = ref<GovernanceOverview | null>(null)
const loading = ref(false)

const scoreChartRef = ref<HTMLDivElement>()
const rateChartRef = ref<HTMLDivElement>()
let scoreChart: echarts.ECharts | null = null
let rateChart: echarts.ECharts | null = null

const hasData = computed(() => (overview.value?.dataPointCount ?? 0) > 0)

const metricCards = computed(() => {
  const data = overview.value
  if (!data) {
    return []
  }
  return [
    {
      label: '数据类别资产',
      value: data.metricCount,
      helper: `覆盖 ${data.processCount} 个已配置工序`,
      tone: 'blue',
    },
    {
      label: '批次',
      value: data.batchCount,
      helper: '正式库批次统计表实时计数',
      tone: 'green',
    },
    {
      label: '数据点',
      value: data.dataPointCount,
      helper: '事实表全部测点记录',
      tone: 'orange',
    },
    {
      label: '导入任务',
      value: data.importTaskTotal,
      helper: `成功 ${data.importTaskSuccess} · 失败 ${data.importTaskFailed}`,
      tone: data.importTaskFailed > 0 ? 'red' : 'green',
    },
  ]
})

function formatPercent(value: number | null | undefined) {
  return value === null || value === undefined ? '--' : `${(value * 100).toFixed(2)}%`
}

function formatScore(value: number | null | undefined) {
  return value === null || value === undefined ? '--' : value.toFixed(1)
}

function scoreTagType(score: number | null): 'success' | 'warning' | 'danger' | 'info' {
  if (score === null) return 'info'
  if (score >= 95) return 'success'
  if (score >= 85) return 'warning'
  return 'danger'
}

function taskTagType(status: string): 'success' | 'warning' | 'danger' {
  if (status === '成功') return 'success'
  if (status === '部分成功') return 'warning'
  return 'danger'
}

async function loadOverview() {
  loading.value = true
  try {
    const response = await getGovernanceOverview()
    overview.value = response.data
    await nextTick()
    renderCharts()
  } catch (error) {
    overview.value = null
    ElMessage.error(error instanceof Error ? error.message : '数据治理总览加载失败，请检查后端服务')
  } finally {
    loading.value = false
  }
}

function renderCharts() {
  renderScoreChart()
  renderRateChart()
}

function renderScoreChart() {
  if (!scoreChartRef.value) return
  scoreChart ??= initChart(scoreChartRef.value)
  const rows = overview.value?.processRows ?? []
  scoreChart.setOption(
    {
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#1c293e',
        borderColor: '#29364b',
        textStyle: { color: '#9aaac0' },
        valueFormatter: (value: unknown) => (value === null ? '暂无数据' : `${value} 分`),
      },
      grid: { left: 48, right: 20, top: 36, bottom: 36 },
      xAxis: {
        type: 'category',
        data: rows.map((row) => row.processName),
        axisLine: { lineStyle: { color: '#29364b' } },
        axisLabel: { color: '#9aaac0' },
      },
      yAxis: {
        type: 'value',
        min: 0,
        max: 100,
        name: '得分',
        nameTextStyle: { color: '#9aaac0' },
        axisLabel: { color: '#9aaac0' },
        splitLine: { lineStyle: { color: '#29364b' } },
      },
      series: [
        {
          name: '完整性得分',
          type: 'bar',
          barMaxWidth: 46,
          data: rows.map((row) => row.score),
          itemStyle: {
            borderRadius: [8, 8, 0, 0],
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: '#7dd3fc' },
              { offset: 1, color: '#38bdf8' },
            ]),
          },
          label: { show: true, position: 'top', color: '#9aaac0' },
        },
      ],
    },
    { notMerge: true },
  )
}

function renderRateChart() {
  if (!rateChartRef.value) return
  rateChart ??= initChart(rateChartRef.value)
  const rows = overview.value?.processRows ?? []
  rateChart.setOption(
    {
      color: ['#38bdf8', '#fbbf24'],
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#1c293e',
        borderColor: '#29364b',
        textStyle: { color: '#9aaac0' },
        valueFormatter: (value: unknown) =>
          value === null || value === undefined ? '暂无数据' : `${((value as number) * 100).toFixed(2)}%`,
      },
      legend: { type: 'scroll', top: 0, textStyle: { color: '#9aaac0' } },
      grid: { left: 56, right: 20, top: 40, bottom: 36 },
      xAxis: {
        type: 'category',
        data: rows.map((row) => row.processName),
        axisLine: { lineStyle: { color: '#29364b' } },
        axisLabel: { color: '#9aaac0' },
      },
      yAxis: {
        type: 'value',
        axisLabel: {
          color: '#9aaac0',
          formatter: (value: number) => `${(value * 100).toFixed(1)}%`,
        },
        splitLine: { lineStyle: { color: '#29364b' } },
      },
      series: [
        { name: '缺失率', type: 'bar', barMaxWidth: 28, data: rows.map((row) => row.missingRate) },
        { name: '统计异常率', type: 'bar', barMaxWidth: 28, data: rows.map((row) => row.statOutlierRate) },
      ],
    },
    { notMerge: true },
  )
}

function handleResize() {
  scoreChart?.resize()
  rateChart?.resize()
}

onMounted(() => {
  void loadOverview()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  scoreChart?.dispose()
  scoreChart = null
  rateChart?.dispose()
  rateChart = null
})

useChartResize([scoreChartRef, rateChartRef], () => [scoreChart, rateChart])
</script>

<template>
  <div class="governance-page" v-loading="loading">
    <section class="page-banner">
      <div class="banner-copy">
        <span class="banner-tag">DATA GOVERNANCE</span>
        <h2>数据治理总览</h2>
        <p>
          基于正式库实时盘点数据资产与完整性：缺失率、统计异常率（|值−批次均值|&gt;3σ，与质量分析同口径）
          与导入任务健康度，定位需要治理的工序与批次。
        </p>
      </div>
      <div class="banner-score">
        <span>全库完整性得分</span>
        <strong>{{ formatScore(overview?.overallScore ?? null) }}</strong>
        <small>
          缺失率 {{ formatPercent(overview?.overallMissingRate) }} ·
          异常率 {{ formatPercent(overview?.overallStatOutlierRate) }}
        </small>
      </div>
    </section>

    <section class="metric-grid">
      <el-card v-for="item in metricCards" :key="item.label" shadow="hover" class="metric-card">
        <span class="metric-label">{{ item.label }}</span>
        <strong class="metric-value" :class="`tone-${item.tone}`">{{ item.value }}</strong>
        <span class="metric-helper">{{ item.helper }}</span>
      </el-card>
    </section>

    <el-empty
      v-if="!loading && overview && !hasData"
      description="正式库暂无数据，请先在「导入任务」页上传原始批次宽表，治理指标将自动计算"
    />

    <template v-if="hasData">
      <section class="chart-grid">
        <el-card shadow="hover">
          <template #header>各工序完整性得分（100 ×（1−缺失率）×（1−异常率））</template>
          <div ref="scoreChartRef" class="chart-box"></div>
        </el-card>
        <el-card shadow="hover">
          <template #header>各工序缺失率与统计异常率</template>
          <div ref="rateChartRef" class="chart-box"></div>
        </el-card>
      </section>

      <el-card shadow="hover">
        <template #header>工序数据资产明细</template>
        <el-table :data="overview?.processRows ?? []" stripe>
          <el-table-column prop="processName" label="工序" min-width="140" />
          <el-table-column prop="metricCount" label="数据类别数" width="110" />
          <el-table-column prop="batchCount" label="批次数" width="100" />
          <el-table-column prop="dataPointCount" label="数据点" width="120" />
          <el-table-column label="缺失率" width="110">
            <template #default="{ row }">{{ formatPercent(row.missingRate) }}</template>
          </el-table-column>
          <el-table-column label="统计异常率" width="120">
            <template #default="{ row }">{{ formatPercent(row.statOutlierRate) }}</template>
          </el-table-column>
          <el-table-column label="完整性得分" min-width="120">
            <template #default="{ row }">
              <el-tag :type="scoreTagType(row.score)" effect="light">
                {{ row.score === null ? '暂无数据' : row.score.toFixed(1) }}
              </el-tag>
            </template>
          </el-table-column>
        </el-table>
      </el-card>
    </template>

    <el-card v-if="overview?.recentTasks?.length" shadow="hover">
      <template #header>最近导入任务</template>
      <el-table :data="overview?.recentTasks ?? []" stripe>
        <el-table-column prop="createdAt" label="时间" min-width="160" />
        <el-table-column prop="processName" label="工序" min-width="120" />
        <el-table-column prop="fileName" label="文件" min-width="220" show-overflow-tooltip />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="taskTagType(row.status)" size="small">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="totalRows" label="总行数" width="90" />
        <el-table-column prop="successRows" label="成功行" width="90" />
        <el-table-column prop="failedRows" label="失败行" width="90" />
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
.governance-page {
  display: grid;
  gap: 20px;
}

.page-banner {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  align-items: flex-start;
  padding: 28px;
  border-radius: 12px;
  background: var(--panel-bg);
  border: 1px solid var(--line-color);
  box-shadow: var(--shadow-soft);
}

.banner-tag {
  display: inline-block;
  padding: 6px 14px;
  border-radius: 999px;
  background: var(--primary-soft);
  color: var(--primary-color);
  font-size: 12px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.banner-copy h2 {
  margin: 16px 0 10px;
  font-size: 20px;
  color: var(--text-main);
}

.banner-copy p {
  margin: 0;
  line-height: 1.7;
  color: var(--text-secondary);
  max-width: 640px;
}

.banner-score {
  min-width: 220px;
  padding: 18px 22px;
  border-radius: 10px;
  border: 1px solid var(--line-color);
  background: #162033;
  display: grid;
  gap: 6px;
}

.banner-score span {
  color: var(--text-secondary);
  font-size: 13px;
}

.banner-score strong {
  font-size: 20px;
  color: #4ade80;
}

.banner-score small {
  color: var(--text-secondary);
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}

.metric-card :deep(.el-card__body) {
  display: grid;
  gap: 8px;
}

.metric-label {
  color: var(--text-secondary);
  font-size: 13px;
}

.metric-value {
  font-size: 30px;
  color: var(--text-main);
}

.metric-value.tone-green {
  color: #4ade80;
}

.metric-value.tone-orange {
  color: #fbbf24;
}

.metric-value.tone-red {
  color: #fb7185;
}

.metric-value.tone-blue {
  color: #9aaac0;
}

.metric-helper {
  color: var(--text-secondary);
  font-size: 12px;
}

.chart-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.chart-box {
  height: 320px;
}

@media (max-width: 1100px) {
  .metric-grid,
  .chart-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .page-banner {
    flex-direction: column;
  }

  .metric-grid,
  .chart-grid {
    grid-template-columns: 1fr;
  }
}
</style>
