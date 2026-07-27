<script setup lang="ts">
/**
 * 文件名称：ForecastAnalysisView
 * 文件说明：预测分析页面，展示时序模型对出口含水率的提前预测结果。支持按
 * 工序/批次/预测时域选择序列，绘制实际值与预测值对比曲线及预测偏差，
 * 并支持上传 Python 侧导出的预测结果 CSV 完成数据更新。
 * 主要职责：
 * 1. 加载可展示的预测序列筛选项并联动查询数据点。
 * 2. 绘制实际 vs 预测对比曲线与偏差曲线。
 * 3. 展示序列级误差统计（MAE / 最大偏差）。
 * 4. 预测偏差预警：预测轨迹越出工艺容差带的时段图上标红并列出明细，
 *    |预测-实际| 超失准带的时刻以橙色散点提示模型输出不可信。
 * 5. 提供预测结果 CSV 上传导入入口。
 * 开发者：czd
 */
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  getAlertConfig,
  getChainAnalysis,
  getChainWhatIf,
  getForecastOptions,
  getForecastPoints,
  getTrainStatus,
  importForecastCsv,
  trainProcess,
  uploadRawExcel,
  type AlertConfigRow,
  type ChainAnalysis,
  type ChainLink,
  type WhatIfResult,
  type ForecastOption,
  type ForecastPoint,
  type TrainStatusRow,
} from '@/api/forecast'

const options = ref<ForecastOption[]>([])
const selectedIndex = ref<number>()
const points = ref<ForecastPoint[]>([])
const loading = ref(false)
const importing = ref(false)
const rawImporting = ref(false)
const trainStatus = ref<TrainStatusRow[]>([])
const trainingKey = ref('')
const alertConfigs = ref<AlertConfigRow[]>([])
const chain = ref<ChainAnalysis | null>(null)
const chainLoading = ref(false)
const whatIfFrom = ref('')
const whatIfDelta = ref(0.5)
const whatIfLoading = ref(false)
const whatIfResult = ref<WhatIfResult | null>(null)

const chartRef = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null

const selectedOption = computed(() =>
  selectedIndex.value === undefined ? null : options.value[selectedIndex.value] ?? null,
)

const errorStats = computed(() => {
  const paired = points.value.filter((p) => p.actualValue !== null)
  if (!paired.length) {
    return null
  }
  const absErrors = paired.map((p) => Math.abs(p.predictedValue - (p.actualValue as number)))
  const mae = absErrors.reduce((sum, v) => sum + v, 0) / absErrors.length
  return {
    pointCount: paired.length,
    mae: mae.toFixed(4),
    maxError: Math.max(...absErrors).toFixed(4),
  }
})

interface AlertEpisode {
  startLabel: string
  endLabel: string
  durationSeconds: number
  maxDeviation: number
  direction: string
}

const ALERT_MIN_POINTS = 3 // 越限需持续≥3个点（约30秒）才记为一段预警，抑制单点抖动
const ALERT_BRIDGE_GAP = 1 // 段内允许≤1个点短暂回落，视为同一段

const alertAnalysis = computed(() => {
  const option = selectedOption.value
  if (!option || !points.value.length) {
    return null
  }
  const cfg = alertConfigs.value.find((c) => c.processKey === option.processKey)
  if (!cfg) {
    return null
  }
  const actuals = points.value
    .map((p) => p.actualValue)
    .filter((v): v is number => v !== null)
    .sort((a, b) => a - b)
  if (!actuals.length) {
    return null
  }
  const mid = Math.floor(actuals.length / 2)
  const baseline = actuals.length % 2 ? actuals[mid] : (actuals[mid - 1] + actuals[mid]) / 2
  const band = cfg.alertBand
  const modelErrorBand = cfg.modelErrorBand[String(option.horizonSeconds)] ?? null

  // 越限段合并：预测值偏离稳态基准超容差带的连续时段
  const flags = points.value.map((p) => Math.abs(p.predictedValue - baseline) > band)
  const runs: Array<[number, number]> = []
  let runStart = -1
  let lastFlagged = -1
  flags.forEach((flag, i) => {
    if (flag) {
      if (runStart === -1) {
        runStart = i
      }
      lastFlagged = i
    } else if (runStart !== -1 && i - lastFlagged > ALERT_BRIDGE_GAP) {
      runs.push([runStart, lastFlagged])
      runStart = -1
    }
  })
  if (runStart !== -1) {
    runs.push([runStart, lastFlagged])
  }

  const episodes: AlertEpisode[] = runs
    .filter(([s, e]) => e - s + 1 >= ALERT_MIN_POINTS)
    .map(([s, e]) => {
      let maxDeviation = 0
      for (let i = s; i <= e; i += 1) {
        const dev = points.value[i].predictedValue - baseline
        if (Math.abs(dev) > Math.abs(maxDeviation)) {
          maxDeviation = dev
        }
      }
      const startTime = points.value[s].forecastTime
      const endTime = points.value[e].forecastTime
      const durationSeconds =
        Math.round(
          (Date.parse(endTime.replace(' ', 'T')) - Date.parse(startTime.replace(' ', 'T'))) / 1000,
        ) + 10
      return {
        startLabel: startTime.slice(11),
        endLabel: endTime.slice(11),
        durationSeconds,
        maxDeviation,
        direction: maxDeviation > 0 ? '偏高' : '偏低',
      }
    })

  const modelErrorIdx =
    modelErrorBand === null
      ? []
      : points.value
          .map((p, i) =>
            p.actualValue !== null && Math.abs(p.predictedValue - p.actualValue) > modelErrorBand
              ? i
              : -1,
          )
          .filter((i) => i >= 0)

  return { baseline, band, modelErrorBand, episodes, modelErrorIdx }
})

async function loadOptions() {
  try {
    const response = await getForecastOptions()
    options.value = response.data
    if (options.value.length) {
      selectedIndex.value = 0
      await loadPoints()
    }
  } catch (error) {
    ElMessage.error('预测序列加载失败，请检查后端服务与预测结果表状态')
  }
}

async function loadPoints() {
  const option = selectedOption.value
  if (!option) {
    return
  }
  loading.value = true
  try {
    const response = await getForecastPoints(
      option.processKey,
      option.batchNo,
      option.horizonSeconds,
    )
    points.value = response.data
    await nextTick()
    renderChart()
  } catch (error) {
    ElMessage.error('预测数据点加载失败')
  } finally {
    loading.value = false
  }
}

async function loadTrainStatus() {
  try {
    const response = await getTrainStatus()
    trainStatus.value = response.data
  } catch (error) {
    // Python 服务未启动时静默降级，训练卡片显示为空
    trainStatus.value = []
  }
}

async function loadAlertConfig() {
  try {
    const response = await getAlertConfig()
    alertConfigs.value = response.data
    renderChart()
  } catch (error) {
    // Python 服务未启动时静默降级，预警功能隐藏
    alertConfigs.value = []
  }
}

async function loadChain() {
  chainLoading.value = true
  try {
    const response = await getChainAnalysis()
    chain.value = response.data
    if (!whatIfFrom.value && chain.value?.links.length) {
      whatIfFrom.value = chain.value.links[0].fromKey
    }
  } catch (error) {
    // Python 服务未启动或归档为空时静默降级，传递链卡片隐藏
    chain.value = null
  } finally {
    chainLoading.value = false
  }
}

const chainProcessOptions = computed(() => {
  if (!chain.value?.links.length) {
    return []
  }
  const links = chain.value.links
  const options = [{ key: links[0].fromKey, name: links[0].fromName }]
  links.forEach((link) => options.push({ key: link.toKey, name: link.toName }))
  // 链尾工序没有下游，不作为推演起点
  return options.slice(0, -1)
})

async function runWhatIf() {
  if (!whatIfFrom.value) {
    ElMessage.warning('请选择扰动起点工序')
    return
  }
  whatIfLoading.value = true
  try {
    const response = await getChainWhatIf(whatIfFrom.value, whatIfDelta.value)
    whatIfResult.value = response.data
  } catch (error) {
    whatIfResult.value = null
    ElMessage.error(error instanceof Error ? error.message : '链式推演失败')
  } finally {
    whatIfLoading.value = false
  }
}

/** 链节耦合强度判定：n≈24 时 |r|≥0.41 才具统计显著性（p<0.05） */
function linkStrength(link: ChainLink): { label: string; type: 'danger' | 'warning' | 'info' } {
  if (!link.regression) {
    return { label: '批次不足', type: 'info' }
  }
  const absR = Math.abs(link.regression.r)
  if (absR >= 0.6) {
    return { label: '强传递', type: 'danger' }
  }
  if (absR >= 0.41) {
    return { label: '中等相关', type: 'warning' }
  }
  return { label: '已解耦', type: 'info' }
}

const chainSummary = computed(() => {
  if (!chain.value) {
    return ''
  }
  const strong = chain.value.links.filter(
    (l) => l.regression && Math.abs(l.regression.r) >= 0.6 && l.regression.gain > 0,
  )
  const e2e = chain.value.endToEnd
  const parts: string[] = []
  if (strong.length) {
    parts.push(
      strong
        .map(
          (l) =>
            `${l.fromName}→${l.toName} 为强传递链节（上游 +1% 对应下游 ${l.regression!.gain > 0 ? '+' : ''}${l.regression!.gain.toFixed(2)}%，r=${l.regression!.r.toFixed(2)}），控住${l.fromName}出口即控住${l.toName}出口的批间一致性`,
        )
        .join('；'),
    )
  }
  if (e2e.regression) {
    parts.push(
      `端到端（${e2e.fromName}出口→${e2e.toName}出口）r=${e2e.regression.r.toFixed(2)}，批间波动经全链路后${Math.abs(e2e.regression.r) < 0.41 ? '基本被各工序闭环与贮柜平衡吸收，不会传导到成品' : '仍有残留传导，需关注'}`,
    )
  }
  return parts.join('。')
})

async function handleTrain(row: TrainStatusRow) {
  trainingKey.value = row.processKey
  try {
    const response = await trainProcess(row.processKey)
    const parts = response.data.results.map(
      (r) =>
        `${r.horizonSeconds}秒: ${r.version} (${r.algo}, 技能分 ${r.cvSkillPct > 0 ? '+' : ''}${r.cvSkillPct}%)` +
        (r.published === false ? `【未发布：${r.note ?? '未通过发布闸门'}】` : ''),
    )
    const message = `${row.processName} 训练完成 —— ${parts.join('；')}`
    if (response.data.results.some((result) => result.published === false)) {
      ElMessage.warning(message)
    } else {
      ElMessage.success(message)
    }
    await loadTrainStatus()
  } catch (error) {
    ElMessage.error('训练失败：归档批次不足 2 个，或 Python 服务未启动')
  } finally {
    trainingKey.value = ''
  }
}

async function handleRawImport(file: File) {
  rawImporting.value = true
  try {
    const response = await uploadRawExcel(file)
    const r = response.data
    ElMessage.success(
      `${r.processName} 批次 ${r.batchNo} 清洗预测完成：正常段 ${r.normalRows}/${r.totalRows} 行` +
        `（料头 ${r.headRows}、料尾 ${r.tailRows}、超范围 ${r.outOfRangeRows}），` +
        `模型 MAE ${r.maeModel.toFixed(4)}，入库 ${r.importedPoints} 个预测点` +
        (r.libraryMessage ? `；${r.libraryMessage}` : ''),
    )
    await Promise.all([loadOptions(), loadTrainStatus()])
    // 自动切换到刚导入的序列，预警标红立即可见
    const imported = options.value.findIndex(
      (o) => o.processName === r.processName && o.batchNo === r.batchNo,
    )
    if (imported >= 0 && imported !== selectedIndex.value) {
      selectedIndex.value = imported
      await loadPoints()
    }
  } catch (error) {
    ElMessage.error('清洗预测失败，请确认文件为原始批次宽表且 Python 清洗服务已启动')
  } finally {
    rawImporting.value = false
  }
  return false
}

async function handleImport(file: File) {
  importing.value = true
  try {
    const response = await importForecastCsv(file)
    ElMessage.success(
      `导入成功：新增 ${response.data.importedRows} 行，替换历史 ${response.data.replacedRows} 行`,
    )
    await loadOptions()
  } catch (error) {
    ElMessage.error('预测结果导入失败，请检查文件格式是否为约定的 CSV 模板')
  } finally {
    importing.value = false
  }
  return false
}

function renderChart() {
  if (!chartRef.value) {
    return
  }
  chart ??= echarts.init(chartRef.value)
  const hasData = points.value.length > 0
  const horizon = selectedOption.value?.horizonSeconds ?? 0
  const analysis = alertAnalysis.value

  const predictedSeries: echarts.LineSeriesOption = {
    name: `提前${horizon}秒预测`,
    type: 'line',
    showSymbol: false,
    data: points.value.map((p) => p.predictedValue),
    lineStyle: { width: 2, type: 'dashed' },
  }
  if (analysis) {
    predictedSeries.markLine = {
      silent: true,
      symbol: 'none',
      label: { position: 'insideEndTop' },
      data: [
        {
          yAxis: analysis.baseline,
          lineStyle: { color: '#8da5bf', type: 'dashed' },
          label: { formatter: '稳态基准', color: '#8da5bf' },
        },
        {
          yAxis: analysis.baseline + analysis.band,
          lineStyle: { color: '#d1495b', type: 'dotted' },
          label: { formatter: '预警上限', color: '#d1495b' },
        },
        {
          yAxis: analysis.baseline - analysis.band,
          lineStyle: { color: '#d1495b', type: 'dotted' },
          label: { formatter: '预警下限', color: '#d1495b' },
        },
      ],
    }
    if (analysis.episodes.length) {
      predictedSeries.markArea = {
        silent: true,
        itemStyle: { color: 'rgba(209, 73, 91, 0.14)' },
        data: analysis.episodes.map((ep) => [{ xAxis: ep.startLabel }, { xAxis: ep.endLabel }]),
      }
    }
  }

  const series: echarts.SeriesOption[] = [
    {
      name: '实际值',
      type: 'line',
      showSymbol: false,
      data: points.value.map((p) => p.actualValue),
      lineStyle: { width: 2 },
    },
    predictedSeries,
  ]
  const legendData = ['实际值', `提前${horizon}秒预测`]
  if (analysis && analysis.modelErrorIdx.length) {
    series.push({
      name: '失准点',
      type: 'scatter',
      symbolSize: 7,
      itemStyle: { color: '#e8871e' },
      data: analysis.modelErrorIdx.map((i) => [i, points.value[i].predictedValue]),
    })
    legendData.push('失准点')
  }

  chart.setOption(
    {
      color: ['#48566b', '#d1495b', '#e8871e'],
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(255,255,255,0.96)',
        borderColor: '#d8e6f5',
        textStyle: { color: '#36506e' },
      },
      legend: {
        top: 0,
        data: legendData,
        textStyle: { color: '#5f7c9d' },
      },
      grid: { left: 56, right: 20, top: 44, bottom: 42 },
      xAxis: {
        type: 'category',
        data: points.value.map((p) => p.forecastTime.slice(11)),
        axisLine: { lineStyle: { color: '#c9d9ea' } },
        axisLabel: { color: '#6b85a3' },
      },
      yAxis: {
        type: 'value',
        name: '含水率(%)',
        scale: true,
        nameTextStyle: { color: '#6b85a3' },
        axisLabel: { color: '#6b85a3' },
        splitLine: { lineStyle: { color: '#eaf1f8' } },
      },
      graphic: hasData
        ? []
        : [
            {
              type: 'text',
              left: 'center',
              top: 'middle',
              style: {
                text: '暂无预测数据，请先上传预测结果 CSV',
                fill: '#8da5bf',
                fontSize: 16,
              },
            },
          ],
      series,
    },
    { notMerge: true },
  )
}

onMounted(() => {
  void loadOptions()
  void loadTrainStatus()
  void loadAlertConfig()
  void loadChain()
})

onBeforeUnmount(() => {
  chart?.dispose()
  chart = null
})
</script>

<template>
  <div class="forecast-page">
    <section class="page-banner">
      <div class="banner-copy">
        <span class="banner-tag">TIME SERIES</span>
        <h2>出口含水率提前预测</h2>
        <p>
          展示时序模型基于当前工况对出口含水率的提前预测结果，预测值与实际值的偏差可作为过程异常的预警信号。
        </p>
      </div>
      <div class="banner-actions">
        <el-upload
          :show-file-list="false"
          :before-upload="handleRawImport"
          accept=".xlsx,.xls"
        >
          <el-button type="primary" :loading="rawImporting">导入原始批次数据（自动清洗+预测）</el-button>
        </el-upload>
        <el-upload
          :show-file-list="false"
          :before-upload="handleImport"
          accept=".csv"
        >
          <el-button :loading="importing">上传预测结果 CSV</el-button>
        </el-upload>
      </div>
    </section>

    <el-card shadow="hover">
      <template #header>预测序列选择</template>
      <div class="filter-row">
        <el-select
          v-model="selectedIndex"
          placeholder="请选择预测序列"
          :loading="loading"
          class="series-select"
          @change="loadPoints"
        >
          <el-option
            v-for="(item, index) in options"
            :key="`${item.processKey}-${item.batchNo}-${item.horizonSeconds}`"
            :label="`${item.processName} / 批次 ${item.batchNo} / 提前${item.horizonSeconds}秒 / ${item.algo}`"
            :value="index"
          />
        </el-select>
        <div v-if="errorStats" class="stat-chips">
          <el-tag effect="plain">评估点数 {{ errorStats.pointCount }}</el-tag>
          <el-tag effect="plain" type="success">MAE {{ errorStats.mae }}</el-tag>
          <el-tag effect="plain" type="warning">最大偏差 {{ errorStats.maxError }}</el-tag>
          <el-tag
            v-if="alertAnalysis"
            :effect="alertAnalysis.episodes.length ? 'dark' : 'plain'"
            :type="alertAnalysis.episodes.length ? 'danger' : 'success'"
          >
            {{ alertAnalysis.episodes.length ? `预警 ${alertAnalysis.episodes.length} 段` : '无预警' }}
          </el-tag>
        </div>
      </div>
    </el-card>

    <el-card shadow="hover">
      <template #header>
        {{ selectedOption ? `${selectedOption.processName} · ${selectedOption.metricName}` : '实际 vs 预测对比' }}
      </template>
      <div ref="chartRef" class="chart-box"></div>
    </el-card>

    <el-card v-if="alertAnalysis" shadow="hover">
      <template #header>
        预测偏差预警（稳态基准 {{ alertAnalysis.baseline.toFixed(2) }}%，容差 ±{{ alertAnalysis.band.toFixed(2) }}%）
      </template>
      <el-alert
        v-if="alertAnalysis.episodes.length"
        type="error"
        show-icon
        :closable="false"
        :title="`预测轨迹越出容差带 ${alertAnalysis.episodes.length} 段（图中红色区域），请关注对应时段工况`"
      />
      <el-alert v-else type="success" show-icon :closable="false" title="全程预测未越出容差带" />
      <el-table
        v-if="alertAnalysis.episodes.length"
        :data="alertAnalysis.episodes"
        stripe
        size="small"
        class="alert-table"
      >
        <el-table-column type="index" label="#" width="48" />
        <el-table-column prop="startLabel" label="开始" width="110" />
        <el-table-column prop="endLabel" label="结束" width="110" />
        <el-table-column label="持续" width="90">
          <template #default="{ row }">{{ row.durationSeconds }} 秒</template>
        </el-table-column>
        <el-table-column label="最大偏差" min-width="110">
          <template #default="{ row }">
            {{ row.maxDeviation > 0 ? '+' : '' }}{{ row.maxDeviation.toFixed(3) }}%
          </template>
        </el-table-column>
        <el-table-column label="方向" min-width="80">
          <template #default="{ row }">
            <el-tag :type="row.direction === '偏高' ? 'danger' : 'warning'" size="small">
              {{ row.direction }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
      <p class="alert-note">
        规则：|预测值 − 稳态基准（批次实际值中位数）| 超出容差带且持续≥30秒记为一段预警；
        橙色散点为失准点（|预测−实际| 超过模型交叉验证误差 4
        倍{{ alertAnalysis.modelErrorBand !== null ? `，当前失准带 ±${alertAnalysis.modelErrorBand}%` : '' }}，提示该时段模型输出不可信）。
        各工序容差带随预警阈值配置下发，可按工艺标准调整。
      </p>
    </el-card>

    <el-card v-if="chainLoading || chain" shadow="hover" v-loading="chainLoading">
      <template #header>
        工序间传递链（真实数据 · 批次级稳态传递{{ chain ? `，${chain.endToEnd.pairedBatches} 个同批次链条` : '' }}）
      </template>
      <template v-if="chain">
        <el-table :data="chain.links" stripe size="small">
          <el-table-column label="链节" min-width="170">
            <template #default="{ row }">{{ row.fromName }} → {{ row.toName }}</template>
          </el-table-column>
          <el-table-column prop="relation" label="配对方式" width="100" />
          <el-table-column prop="pairedBatches" label="批次" width="60" />
          <el-table-column label="贮柜间隔" width="90">
            <template #default="{ row }">
              {{ row.gapHoursMedian !== null ? `${row.gapHoursMedian} 小时` : '--' }}
            </template>
          </el-table-column>
          <el-table-column label="传递增益" width="110">
            <template #default="{ row }">
              <template v-if="row.regression">
                {{ row.regression.gain > 0 ? '+' : '' }}{{ row.regression.gain.toFixed(2) }}%/1%
              </template>
              <template v-else>--</template>
            </template>
          </el-table-column>
          <el-table-column label="相关 r" width="80">
            <template #default="{ row }">
              {{ row.regression ? row.regression.r.toFixed(2) : '--' }}
            </template>
          </el-table-column>
          <el-table-column label="判定" min-width="90">
            <template #default="{ row }">
              <el-tag :type="linkStrength(row).type" size="small">{{ linkStrength(row).label }}</el-tag>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="chain.internals.length" class="chain-internals">
          段内吸收：
          <span v-for="item in chain.internals" :key="item.processKey" class="chain-internal-item">
            {{ item.processName }}入口→出口增益 {{ item.regression.gain.toFixed(2) }}
            （入口批间波动被吸收约 {{ Math.max(0, Math.round((1 - Math.abs(item.regression.gain)) * 100)) }}%）
          </span>
        </div>
        <p v-if="chainSummary" class="alert-note">解读：{{ chainSummary }}。</p>
        <div class="whatif-panel">
          <div class="whatif-form">
            <span class="whatif-label">what-if 沙盘推演：假设</span>
            <el-select v-model="whatIfFrom" class="whatif-select" size="small">
              <el-option
                v-for="item in chainProcessOptions"
                :key="item.key"
                :label="item.name"
                :value="item.key"
              />
            </el-select>
            <span class="whatif-label">出口稳态偏移</span>
            <el-input-number
              v-model="whatIfDelta"
              :step="0.1"
              :min="-3"
              :max="3"
              size="small"
              class="whatif-input"
            />
            <span class="whatif-label">%</span>
            <el-button type="primary" size="small" :loading="whatIfLoading" @click="runWhatIf">
              推演下游响应
            </el-button>
          </div>
          <el-table v-if="whatIfResult" :data="whatIfResult.steps" size="small" class="alert-table">
            <el-table-column label="工序" min-width="110">
              <template #default="{ row }">{{ row.processName }}</template>
            </el-table-column>
            <el-table-column label="入口变化" width="110">
              <template #default="{ row }">
                {{ row.deltaInlet === null ? '--' : `${row.deltaInlet > 0 ? '+' : ''}${row.deltaInlet.toFixed(3)}%` }}
              </template>
            </el-table-column>
            <el-table-column label="出口变化" width="110">
              <template #default="{ row }">
                {{ row.deltaExit === null ? '--' : `${row.deltaExit > 0 ? '+' : ''}${row.deltaExit.toFixed(3)}%` }}
              </template>
            </el-table-column>
            <el-table-column label="判定" width="110">
              <template #default="{ row }">
                <el-tag
                  size="small"
                  :type="row.verdict === '显著传递' ? 'danger' : row.verdict === '已解耦' ? 'info' : row.verdict === '无法推演' ? 'warning' : 'primary'"
                >
                  {{ row.verdict }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="detail" label="依据" min-width="320" show-overflow-tooltip />
          </el-table>
          <p v-if="whatIfResult" class="alert-note">{{ whatIfResult.method }}。</p>
        </div>
        <p class="alert-note">
          方法：同批次号在各工序正常段的稳态水分（中位数）跨批次回归；相邻工序间隔贮柜停留为小时级，
          链路量化的是批次均值层面的传递强度，段内瞬时波动由各工序 60/300 秒预测模型负责。
          链路顺序与入口测点在 PROCESS_SPECS 配置（含预留字段），新增工序段自动进入链路。
        </p>
      </template>
    </el-card>

    <el-card v-if="trainStatus.length" shadow="hover">
      <template #header>模型训练（数据随导入自动归档，批次≥2 可训练）</template>
      <el-table :data="trainStatus" stripe>
        <el-table-column prop="processName" label="工序" min-width="130" />
        <el-table-column prop="archivedBatches" label="已归档批次" width="110" />
        <el-table-column label="最新模型" min-width="220">
          <template #default="{ row }">
            <template v-if="row.latestModel">
              {{ row.latestModel.version }} ({{ row.latestModel.algo }},
              {{ row.latestModel.trainBatches }} 批次, 技能分
              {{ row.latestModel.cvSkillPct != null ? `${row.latestModel.cvSkillPct > 0 ? '+' : ''}${row.latestModel.cvSkillPct}%` : '--' }})
            </template>
            <template v-else>尚未训练</template>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <el-button
              type="primary"
              link
              :disabled="row.archivedBatches < 2"
              :loading="trainingKey === row.processKey"
              @click="handleTrain(row)"
            >
              训练模型
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
.forecast-page {
  display: grid;
  gap: 20px;
}

.page-banner {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  align-items: flex-start;
  padding: 28px;
  border-radius: 24px;
  background: linear-gradient(180deg, #ffffff 0%, #f4f9ff 100%);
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
  font-size: 34px;
  color: var(--text-main);
}

.banner-copy p {
  margin: 0;
  line-height: 1.7;
  color: var(--text-secondary);
}

.filter-row {
  display: flex;
  gap: 16px;
  align-items: center;
  flex-wrap: wrap;
}

.series-select {
  min-width: 420px;
}

.stat-chips {
  display: flex;
  gap: 10px;
}

.chart-box {
  height: 380px;
}

.alert-table {
  margin-top: 12px;
}

.alert-note {
  margin: 12px 0 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-secondary);
}

.whatif-panel {
  margin-top: 16px;
  padding: 14px 16px;
  border: 1px dashed var(--line-color, #d8e6f5);
  border-radius: 12px;
  background: #fafcff;
}

.whatif-form {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.whatif-label {
  color: var(--text-secondary);
  font-size: 13px;
}

.whatif-select {
  width: 130px;
}

.whatif-input {
  width: 130px;
}

.chain-internals {
  margin-top: 12px;
  font-size: 13px;
  color: var(--text-main);
}

.chain-internal-item {
  margin-right: 18px;
}

@media (max-width: 900px) {
  .page-banner {
    flex-direction: column;
  }

  .series-select {
    min-width: 100%;
  }
}
</style>
