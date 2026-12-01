<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { masterApi, qualityApi, type BrandRank, type MasterMetric, type MasterProcess, type QualityMetric } from '@/api/xiangyang'
import { useChart } from '@/composables/useChart'
import { fmtNum, fmtRate } from '@/utils/format'

const processes = ref<MasterProcess[]>([])
const metrics = ref<MasterMetric[]>([])
const brands = ref<{ brand_code: string; batch_count: number }[]>([])
const seasons = ['春', '夏', '秋', '冬']

const processId = ref<number>(1)
const metricName = ref('')
const brand = ref('')
const season = ref('')

const quality = ref<QualityMetric | null>(null)
const ranking = ref<BrandRank[]>([])
const loading = ref(false)
const rankChart = useChart()

async function loadProcesses() {
  processes.value = await masterApi.processes()
  brands.value = await masterApi.brands()
}

async function loadMetrics() {
  metrics.value = await masterApi.metrics(processId.value)
  const active = metrics.value.filter((m) => m.is_active)
  metricName.value =
    active.find((m) => m.critical)?.metric_name ??
    active.find((m) => m.metric_name.includes('含水率'))?.metric_name ??
    active[0]?.metric_name ??
    ''
}

function renderRank() {
  rankChart.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 90, right: 20, top: 20, bottom: 30 },
    xAxis: { type: 'value' },
    yAxis: { type: 'category', data: ranking.value.map((r) => r.brand_code) },
    series: [{ type: 'bar', data: ranking.value.map((r) => r.mean_value) }],
  })
}

async function loadQuality() {
  if (!metricName.value) return
  quality.value = await qualityApi.metricQuality({
    processId: processId.value,
    metricName: metricName.value,
    brand: brand.value || undefined,
    season: season.value || undefined,
  })
  ranking.value = await qualityApi.brandRanking({
    processId: processId.value,
    metricName: metricName.value,
    season: season.value || undefined,
  })
  renderRank()
}

watch(processId, async () => { await loadMetrics(); await loadQuality() })
watch([metricName, brand, season], loadQuality)

onMounted(async () => {
  loading.value = true
  try {
    await loadProcesses()
    await loadMetrics()
    await loadQuality()
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div v-loading="loading" class="quality">
    <el-card class="block">
      <el-form inline>
        <el-form-item label="工序">
          <el-select v-model="processId" style="width: 150px">
            <el-option v-for="p in processes" :key="p.id" :label="p.process_name" :value="p.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="测点">
          <el-select v-model="metricName" style="width: 260px">
            <el-option v-for="m in metrics" :key="m.metric_name" :label="m.metric_name" :value="m.metric_name" />
          </el-select>
        </el-form-item>
        <el-form-item label="牌号">
          <el-select v-model="brand" clearable style="width: 140px">
            <el-option v-for="b in brands" :key="b.brand_code" :label="b.brand_code" :value="b.brand_code" />
          </el-select>
        </el-form-item>
        <el-form-item label="季节">
          <el-select v-model="season" clearable style="width: 100px">
            <el-option v-for="s in seasons" :key="s" :label="s" :value="s" />
          </el-select>
        </el-form-item>
      </el-form>
    </el-card>

    <el-row :gutter="16" v-if="quality">
      <el-col :xs="12" :sm="8" :md="4">
        <el-card class="stat-card">
          <div class="stat-value">{{ quality.batch_count }}</div>
          <div class="stat-label">批次</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :sm="8" :md="4">
        <el-card class="stat-card">
          <div class="stat-value">{{ fmtNum(quality.mean_value) }}</div>
          <div class="stat-label">均值</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :sm="8" :md="4">
        <el-card class="stat-card">
          <div class="stat-value">{{ fmtNum(quality.avg_std, 3) }}</div>
          <div class="stat-label">平均波动(标准差)</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :sm="8" :md="4">
        <el-card class="stat-card">
          <div class="stat-value">{{ quality.missing_rate == null ? '-' : fmtRate(quality.missing_rate) }}</div>
          <div class="stat-label">缺失率</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :sm="8" :md="4">
        <el-card class="stat-card">
          <div class="stat-value">{{ fmtRate(quality.in_spec_rate) }}</div>
          <div class="stat-label">达标率</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :sm="8" :md="4">
        <el-card class="stat-card">
          <div class="stat-note">{{ quality.spec_note || '未单列公差，不判定达标' }}</div>
          <div class="stat-label">判据备注</div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16">
      <el-col :md="12">
        <el-card class="block" header="分牌号均值排名">
          <div :ref="rankChart.setEl" class="chart-box"></div>
        </el-card>
      </el-col>
      <el-col :md="12">
        <el-card class="block" header="分牌号质量明细">
          <el-table :data="ranking" stripe height="320">
            <el-table-column prop="brand_code" label="牌号" width="120" />
            <el-table-column prop="batch_count" label="批次" width="90" />
            <el-table-column label="均值" width="100">
              <template #default="{ row }">{{ fmtNum(row.mean_value) }}</template>
            </el-table-column>
            <el-table-column label="平均波动" width="100">
              <template #default="{ row }">{{ fmtNum(row.avg_std, 3) }}</template>
            </el-table-column>
            <el-table-column label="达标率" width="100">
              <template #default="{ row }">{{ fmtRate(row.in_spec_rate) }}</template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.quality {
  display: grid;
  gap: 16px;
}

.block {
  margin-bottom: 16px;
}

.stat-card {
  text-align: center;
  margin-bottom: 16px;
}

.stat-value {
  font-size: 24px;
  font-weight: 700;
  color: var(--primary-color);
}

.stat-note {
  font-size: 13px;
  color: var(--text-secondary);
  min-height: 24px;
}

.stat-label {
  margin-top: 6px;
  font-size: 13px;
  color: var(--text-secondary);
}

.chart-box {
  height: 320px;
}
</style>
