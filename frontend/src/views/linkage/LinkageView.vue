<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { linkageApi, masterApi, type LinkageBatch, type LinkageTrace } from '@/api/xiangyang'
import { useChart } from '@/composables/useChart'
import { fmtNum } from '@/utils/format'

const brands = ref<{ brand_code: string; batch_count: number }[]>([])
const brand = ref('')
const batches = ref<LinkageBatch[]>([])
const trace = ref<LinkageTrace | null>(null)
const selectedBatch = ref('')
const loading = ref(false)
const chainChart = useChart()

async function loadBatches() {
  batches.value = await linkageApi.batches(brand.value || undefined)
}

function renderChain() {
  if (!trace.value) return
  const chain = trace.value.chain
  const finished = trace.value.finished?.moisture ?? null
  chainChart.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 50, right: 20, top: 30, bottom: 60 },
    xAxis: { type: 'category', data: chain.map((n) => n.process_name), axisLabel: { rotate: 20 } },
    yAxis: { type: 'value', name: '%' },
    series: [
      {
        name: '工序出口水分均值',
        type: 'line',
        data: chain.map((n) => n.steady_mean),
        smooth: true,
        markPoint: finished != null ? { data: [{ name: '成品', coord: [chain.length - 1, finished], value: '成品' }] } : undefined,
      },
    ],
  })
}

async function onSelect(row: LinkageBatch) {
  selectedBatch.value = row.batch_no
  trace.value = await linkageApi.trace(row.batch_no)
  renderChain()
}

watch(brand, loadBatches)

onMounted(async () => {
  loading.value = true
  try {
    brands.value = await masterApi.brands()
    await loadBatches()
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div v-loading="loading" class="linkage">
    <el-card class="block">
      <el-form inline>
        <el-form-item label="牌号">
          <el-select v-model="brand" clearable style="width: 160px">
            <el-option v-for="b in brands" :key="b.brand_code" :label="b.brand_code" :value="b.brand_code" />
          </el-select>
        </el-form-item>
      </el-form>
    </el-card>

    <el-row :gutter="16">
      <el-col :md="10">
        <el-card class="block" header="可追溯批次">
          <el-table :data="batches" stripe highlight-current-row height="420" @row-click="onSelect">
            <el-table-column prop="batch_no" label="批次号" min-width="170" />
            <el-table-column prop="brand_code" label="牌号" width="110" />
            <el-table-column label="成品水分(%)" width="110">
              <template #default="{ row }">{{ row.finished_moisture == null ? '未匹配' : fmtNum(row.finished_moisture) }}</template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
      <el-col :md="14">
        <el-card class="block" header="跨工序水分链路">
          <div v-if="trace" :ref="chainChart.setEl" class="chart-box"></div>
          <el-empty v-else description="请选择左侧批次查看链路" />
        </el-card>

        <el-card v-if="trace" class="block" header="链路测点明细">
          <el-table :data="trace.chain" stripe>
            <el-table-column prop="process_name" label="工序" width="120" />
            <el-table-column prop="metric_name" label="测点" min-width="200" show-overflow-tooltip />
            <el-table-column label="均值(%)" width="90">
              <template #default="{ row }">{{ fmtNum(row.steady_mean) }}</template>
            </el-table-column>
            <el-table-column label="最小" width="80">
              <template #default="{ row }">{{ fmtNum(row.steady_min) }}</template>
            </el-table-column>
            <el-table-column label="最大" width="80">
              <template #default="{ row }">{{ fmtNum(row.steady_max) }}</template>
            </el-table-column>
            <el-table-column label="标准差" width="80">
              <template #default="{ row }">{{ fmtNum(row.steady_std, 3) }}</template>
            </el-table-column>
          </el-table>
          <el-descriptions v-if="trace.finished" class="finished" :column="2" border>
            <el-descriptions-item label="成品牌号">{{ trace.finished.brand_code }}</el-descriptions-item>
            <el-descriptions-item label="成品烟支水分(%)">
              {{ fmtNum(trace.finished.moisture) }}
            </el-descriptions-item>
          </el-descriptions>
          <el-alert v-else type="info" :closable="false" title="该批次未匹配到成品烟支水分记录" />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.linkage {
  display: grid;
  gap: 16px;
}

.block {
  margin-bottom: 16px;
}

.chart-box {
  height: 300px;
}

.finished {
  margin-top: 12px;
}
</style>
