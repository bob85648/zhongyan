<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { overviewApi, type OverviewSummary, type ProcessStat, type SeasonStat, type EnvOverview } from '@/api/xiangyang'
import { useChart } from '@/composables/useChart'
import { fmtNum } from '@/utils/format'

const summary = ref<OverviewSummary | null>(null)
const processStats = ref<ProcessStat[]>([])
const seasonStats = ref<SeasonStat[]>([])
const envOverview = ref<EnvOverview[]>([])
const loading = ref(false)

const seasonChart = useChart()

const seasonMetrics = computed(() => [...new Set(seasonStats.value.map((s) => s.metric_name))])
const seasons = computed(() => ['春', '夏', '秋', '冬'].filter((s) => seasonStats.value.some((r) => r.season === s)))

function renderSeasonChart() {
  seasonChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { top: 0, type: 'scroll' },
    grid: { left: 40, right: 20, top: 40, bottom: 30 },
    xAxis: { type: 'category', data: seasons.value },
    yAxis: { type: 'value', name: '%' },
    series: seasonMetrics.value.map((m) => ({
      name: m,
      type: 'bar',
      data: seasons.value.map((s) => {
        const row = seasonStats.value.find((r) => r.season === s && r.metric_name === m)
        return row ? row.mean_value : null
      }),
    })),
  })
}

async function load() {
  loading.value = true
  try {
    const [s, p, sea, env] = await Promise.all([
      overviewApi.summary(),
      overviewApi.processStats(),
      overviewApi.seasonStats(),
      overviewApi.envOverview(),
    ])
    summary.value = s
    processStats.value = p
    seasonStats.value = sea
    envOverview.value = env
    renderSeasonChart()
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div v-loading="loading" class="overview">
    <el-row :gutter="16">
      <el-col :xs="12" :sm="8" :md="4" v-for="card in [
        { label: '工序数', value: summary?.process_count },
        { label: '批次数', value: summary?.batch_count },
        { label: '测点数', value: summary?.metric_count },
        { label: '成品批次', value: summary?.finished_count },
        { label: '稳态明细点', value: summary?.steady_points },
        { label: '链路匹配批次', value: summary?.linked_count },
      ]" :key="card.label">
        <el-card class="stat-card">
          <div class="stat-value">{{ card.value ?? '-' }}</div>
          <div class="stat-label">{{ card.label }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card class="block" header="各工序关键水分指标（稳态批次均值）">
      <el-table :data="processStats" stripe>
        <el-table-column prop="process_name" label="工序" width="120" />
        <el-table-column prop="batch_count" label="批次" width="90" />
        <el-table-column prop="steady_points" label="稳态点数" width="110" />
        <el-table-column prop="key_metric" label="关键测点" min-width="200" show-overflow-tooltip />
        <el-table-column label="批次均值(%)" width="110">
          <template #default="{ row }">{{ fmtNum(row.metric_stat?.mean_value) }}</template>
        </el-table-column>
        <el-table-column label="极差(%)" width="110">
          <template #default="{ row }">
            <span v-if="row.metric_stat?.min_value != null">
              {{ fmtNum(row.metric_stat.min_value) }} ~ {{ fmtNum(row.metric_stat.max_value) }}
            </span>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column label="达标批次" width="100">
          <template #default="{ row }">{{ row.metric_stat?.in_spec_count ?? '不判定' }}</template>
        </el-table-column>
        <el-table-column prop="metric_stat.spec_note" label="判据备注" min-width="220" show-overflow-tooltip />
      </el-table>
    </el-card>

    <el-row :gutter="16">
      <el-col :md="14">
        <el-card class="block" header="季节分层 · 关键水分批次均值">
          <div :ref="seasonChart.setEl" class="chart-box"></div>
        </el-card>
      </el-col>
      <el-col :md="10">
        <el-card class="block" header="车间环境概览（按日聚合）">
          <el-table :data="envOverview" stripe>
            <el-table-column prop="room_name" label="房间" min-width="110" />
            <el-table-column prop="day_count" label="天数" width="80" />
            <el-table-column label="均温(℃)" width="90">
              <template #default="{ row }">{{ fmtNum(row.temp_mean, 1) }}</template>
            </el-table-column>
            <el-table-column label="均湿(%RH)" width="90">
              <template #default="{ row }">{{ fmtNum(row.humidity_mean, 1) }}</template>
            </el-table-column>
            <el-table-column prop="latest_day" label="最新日期" width="110" />
          </el-table>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.overview {
  display: grid;
  gap: 16px;
}

.stat-card {
  text-align: center;
  margin-bottom: 16px;
}

.stat-value {
  font-size: 26px;
  font-weight: 700;
  color: var(--primary-color);
}

.stat-label {
  margin-top: 6px;
  font-size: 13px;
  color: var(--text-secondary);
}

.block {
  margin-bottom: 16px;
}

.chart-box {
  height: 300px;
}
</style>
