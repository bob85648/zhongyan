<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { masterApi, processApi, type BatchRow, type BatchMetric, type ComparisonRow, type MasterMetric, type MasterProcess } from '@/api/xiangyang'
import { useChart } from '@/composables/useChart'
import { fmtNum } from '@/utils/format'

const processes = ref<MasterProcess[]>([])
const brands = ref<{ brand_code: string; batch_count: number }[]>([])
const metrics = ref<MasterMetric[]>([])

const processId = ref<number>(1)
const brand = ref('')
const season = ref('')
const seasons = ['春', '夏', '秋', '冬']

const batches = ref<BatchRow[]>([])
const batchMetrics = ref<BatchMetric[]>([])
const selectedBatch = ref('')
const selectedMetric = ref('')
const trendPoints = ref<{ time: string; value: number | null }[]>([])
const comparison = ref<ComparisonRow[]>([])

const loading = ref(false)
const trendChart = useChart()
const compareChart = useChart()

const activeMetrics = computed(() => metrics.value.filter((m) => m.is_active))

async function loadProcesses() {
  processes.value = await masterApi.processes()
  brands.value = await masterApi.brands()
}

async function loadMetrics() {
  metrics.value = await masterApi.metrics(processId.value)
}

async function loadBatches() {
  batches.value = await processApi.batches({ processId: processId.value, brand: brand.value || undefined, season: season.value || undefined })
}

async function loadBatchMetrics() {
  if (!selectedBatch.value) return
  batchMetrics.value = await processApi.batchMetrics(processId.value, selectedBatch.value)
  if (!batchMetrics.value.some((m) => m.metric_name === selectedMetric.value)) {
    selectedMetric.value =
      batchMetrics.value.find((m) => m.metric_name.includes('含水率'))?.metric_name ??
      batchMetrics.value[0]?.metric_name ??
      ''
  }
}

async function loadTrend() {
  if (!selectedBatch.value || !selectedMetric.value) return
  trendPoints.value = await processApi.trend(processId.value, selectedBatch.value, selectedMetric.value)
  trendChart.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 50, right: 20, top: 20, bottom: 30 },
    xAxis: { type: 'category', data: trendPoints.value.map((p) => p.time) },
    yAxis: { type: 'value', name: selectedMetric.value.includes('温度') ? '℃' : selectedMetric.value.includes('含水率') || selectedMetric.value.includes('水分') ? '%' : '' },
    series: [{ type: 'line', data: trendPoints.value.map((p) => p.value), showSymbol: false, smooth: true }],
  })
}

async function loadComparison() {
  if (!selectedMetric.value) return
  comparison.value = await processApi.comparison({
    processId: processId.value,
    metricName: selectedMetric.value,
    brand: brand.value || undefined,
    season: season.value || undefined,
  })
  compareChart.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 50, right: 20, top: 20, bottom: 60 },
    xAxis: { type: 'category', data: comparison.value.map((c) => c.batch_no), axisLabel: { rotate: 45 } },
    yAxis: { type: 'value' },
    series: [{ type: 'bar', data: comparison.value.map((c) => c.steady_mean) }],
  })
}

watch(processId, async () => {
  selectedBatch.value = ''
  selectedMetric.value = ''
  batchMetrics.value = []
  trendPoints.value = []
  await Promise.all([loadMetrics(), loadBatches()])
})
watch([brand, season], loadBatches)
watch(selectedMetric, () => { loadTrend(); loadComparison() })

async function onSelectBatch(row: BatchRow) {
  selectedBatch.value = row.batch_no
  await loadBatchMetrics()
}

onMounted(async () => {
  loading.value = true
  try {
    await loadProcesses()
    await Promise.all([loadMetrics(), loadBatches()])
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div v-loading="loading" class="process">
    <el-card class="block">
      <el-form inline>
        <el-form-item label="工序">
          <el-select v-model="processId" style="width: 160px">
            <el-option v-for="p in processes" :key="p.id" :label="p.process_name" :value="p.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="牌号">
          <el-select v-model="brand" clearable style="width: 150px">
            <el-option v-for="b in brands" :key="b.brand_code" :label="b.brand_code" :value="b.brand_code" />
          </el-select>
        </el-form-item>
        <el-form-item label="季节">
          <el-select v-model="season" clearable style="width: 110px">
            <el-option v-for="s in seasons" :key="s" :label="s" :value="s" />
          </el-select>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card class="block" header="批次列表（稳态段统计）">
      <el-table :data="batches" stripe highlight-current-row @row-click="onSelectBatch" height="280">
        <el-table-column prop="batch_no" label="批次号" min-width="180" />
        <el-table-column prop="brand_code" label="牌号" width="110" />
        <el-table-column prop="start_time" label="开始时间" width="160" />
        <el-table-column prop="steady_count" label="稳态点数" width="100" />
        <el-table-column prop="nonsteady_count" label="非稳态点数" width="100" />
        <el-table-column label="成品对照" width="90">
          <template #default="{ row }">
            <el-tag v-if="row.matched_finished" type="success">已匹配</el-tag>
            <el-tag v-else type="info">未匹配</el-tag>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-row :gutter="16">
      <el-col :md="12">
        <el-card class="block" header="单批次测点趋势">
          <el-select v-model="selectedMetric" placeholder="选择测点" style="width: 100%; margin-bottom: 12px">
            <el-option v-for="m in batchMetrics" :key="m.metric_name" :label="m.metric_name" :value="m.metric_name" />
          </el-select>
          <div v-if="selectedBatch" :ref="trendChart.setEl" class="chart-box"></div>
          <el-empty v-else description="请先选择左侧批次" />
        </el-card>
      </el-col>
      <el-col :md="12">
        <el-card class="block" header="多批次测点均值对比">
          <div :ref="compareChart.setEl" class="chart-box"></div>
        </el-card>
      </el-col>
    </el-row>

    <el-card v-if="batchMetrics.length" class="block" header="批次×测点稳态统计">
      <el-table :data="batchMetrics" stripe height="280">
        <el-table-column prop="metric_name" label="测点" min-width="220" show-overflow-tooltip />
        <el-table-column prop="category" label="类别" width="100" />
        <el-table-column prop="steady_count" label="稳态点数" width="90" />
        <el-table-column label="均值" width="90">
          <template #default="{ row }">{{ fmtNum(row.steady_mean) }}</template>
        </el-table-column>
        <el-table-column label="最小" width="90">
          <template #default="{ row }">{{ fmtNum(row.steady_min) }}</template>
        </el-table-column>
        <el-table-column label="最大" width="90">
          <template #default="{ row }">{{ fmtNum(row.steady_max) }}</template>
        </el-table-column>
        <el-table-column label="标准差" width="90">
          <template #default="{ row }">{{ fmtNum(row.steady_std, 3) }}</template>
        </el-table-column>
        <el-table-column label="达标" width="80">
          <template #default="{ row }">
            <el-tag v-if="row.in_spec === true" type="success">达标</el-tag>
            <el-tag v-else-if="row.in_spec === false" type="danger">超差</el-tag>
            <span v-else>-</span>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
.process {
  display: grid;
  gap: 16px;
}

.block {
  margin-bottom: 16px;
}

.chart-box {
  height: 300px;
}
</style>
