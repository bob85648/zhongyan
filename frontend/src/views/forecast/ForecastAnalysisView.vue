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
 * 4. 提供预测结果 CSV 上传导入入口。
 * 开发者：czd
 */
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  getForecastOptions,
  getForecastPoints,
  getTrainStatus,
  importForecastCsv,
  trainProcess,
  uploadRawExcel,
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

async function handleTrain(row: TrainStatusRow) {
  trainingKey.value = row.processKey
  try {
    const response = await trainProcess(row.processKey)
    const parts = response.data.results.map(
      (r) => `${r.horizonSeconds}秒: ${r.version} (${r.algo}, 技能分 ${r.cvSkillPct > 0 ? '+' : ''}${r.cvSkillPct}%)`,
    )
    ElMessage.success(`${row.processName} 训练完成 —— ${parts.join('；')}`)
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
        `模型 MAE ${r.maeModel.toFixed(4)}，入库 ${r.importedPoints} 个预测点`,
    )
    await Promise.all([loadOptions(), loadTrainStatus()])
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

  chart.setOption(
    {
      color: ['#48566b', '#d1495b'],
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(255,255,255,0.96)',
        borderColor: '#d8e6f5',
        textStyle: { color: '#36506e' },
      },
      legend: {
        top: 0,
        data: ['实际值', `提前${horizon}秒预测`],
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
      series: [
        {
          name: '实际值',
          type: 'line',
          showSymbol: false,
          data: points.value.map((p) => p.actualValue),
          lineStyle: { width: 2 },
        },
        {
          name: `提前${horizon}秒预测`,
          type: 'line',
          showSymbol: false,
          data: points.value.map((p) => p.predictedValue),
          lineStyle: { width: 2, type: 'dashed' },
        },
      ],
    },
    { notMerge: true },
  )
}

onMounted(() => {
  void loadOptions()
  void loadTrainStatus()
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
        </div>
      </div>
    </el-card>

    <el-card shadow="hover">
      <template #header>
        {{ selectedOption ? `${selectedOption.processName} · ${selectedOption.metricName}` : '实际 vs 预测对比' }}
      </template>
      <div ref="chartRef" class="chart-box"></div>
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

@media (max-width: 900px) {
  .page-banner {
    flex-direction: column;
  }

  .series-select {
    min-width: 100%;
  }
}
</style>
