<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { governanceApi, type DirtyBatch, type GovernanceOverview, type Meter, type MetricInventory } from '@/api/xiangyang'
import { fmtNum } from '@/utils/format'

const overview = ref<GovernanceOverview | null>(null)
const inventory = ref<MetricInventory[]>([])
const meters = ref<Meter[]>([])
const dirtyBatches = ref<DirtyBatch[]>([])
const meterStatus = ref('')
const loading = ref(false)

const meterStatusOptions = [
  { label: '全部', value: '' },
  { label: '使用中', value: '使用中' },
  { label: '已停用', value: '已停用' },
]

async function loadOverview() {
  overview.value = await governanceApi.overview()
}

async function loadInventory() {
  inventory.value = await governanceApi.metricInventory()
}

async function loadMeters() {
  meters.value = await governanceApi.meters(meterStatus.value || undefined)
}

async function loadDirty() {
  dirtyBatches.value = await governanceApi.dirtyBatches()
}

watch(meterStatus, loadMeters)

onMounted(async () => {
  loading.value = true
  try {
    await Promise.all([loadOverview(), loadInventory(), loadMeters(), loadDirty()])
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div v-loading="loading" class="governance">
    <el-row :gutter="16">
      <el-col :xs="12" :sm="8" :md="6" v-for="card in [
        { label: '批次总数', value: overview?.batch_count },
        { label: '启用测点', value: overview?.metric_active },
        { label: '剔除测点', value: overview?.metric_inactive },
        { label: '稳态明细点', value: overview?.steady_points },
        { label: '含非稳态批次', value: overview?.batch_with_nonsteady },
        { label: '缺失测点记录', value: overview?.missing_points },
        { label: '使用中修正值', value: overview?.meter_active },
        { label: '停用修正值', value: overview?.meter_disabled },
      ]" :key="card.label">
        <el-card class="stat-card">
          <div class="stat-value">{{ card.value ?? '-' }}</div>
          <div class="stat-label">{{ card.label }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card class="block" header="测点台账（含剔除测点与缺失占比）">
      <el-table :data="inventory" stripe height="320">
        <el-table-column prop="process_name" label="工序" width="120" />
        <el-table-column prop="metric_name" label="测点" min-width="220" show-overflow-tooltip />
        <el-table-column prop="category" label="类别" width="100" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.is_active ? 'success' : 'info'">{{ row.is_active ? '启用' : '剔除' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="batch_count" label="覆盖批次" width="90" />
        <el-table-column label="平均缺失" width="100">
          <template #default="{ row }">{{ fmtNum(row.avg_missing, 1) }}</template>
        </el-table-column>
        <el-table-column prop="caliber_note" label="口径备注" min-width="180" show-overflow-tooltip />
      </el-table>
    </el-card>

    <el-row :gutter="16">
      <el-col :md="12">
        <el-card class="block" header="水分仪修正值台账">
          <el-select v-model="meterStatus" style="width: 130px; margin-bottom: 12px">
            <el-option v-for="o in meterStatusOptions" :key="o.value" :label="o.label" :value="o.value" />
          </el-select>
          <el-table :data="meters" stripe height="280">
            <el-table-column prop="production_unit" label="生产单元" width="130" />
            <el-table-column prop="param_code" label="参数代码" min-width="120" />
            <el-table-column label="基线值" width="90">
              <template #default="{ row }">{{ row.baseline_value ?? '-' }}</template>
            </el-table-column>
            <el-table-column label="修正值" width="90">
              <template #default="{ row }">{{ row.adjust_value ?? '-' }}</template>
            </el-table-column>
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-tag :type="row.status === '使用中' ? 'success' : 'info'">{{ row.status }}</el-tag>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
      <el-col :md="12">
        <el-card class="block" header="成品表异常批次号（仅标记，不删改）">
          <el-alert type="warning" :closable="false" title="以下批次号编码不规范，归属规则待厂方复核" style="margin-bottom: 12px" />
          <el-table :data="dirtyBatches" stripe height="280">
            <el-table-column prop="brand_code" label="牌号" width="120" />
            <el-table-column prop="batch_no" label="批次号" min-width="160" />
            <el-table-column label="水分(%)" width="100">
              <template #default="{ row }">{{ fmtNum(row.moisture) }}</template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.governance {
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

.stat-label {
  margin-top: 6px;
  font-size: 13px;
  color: var(--text-secondary);
}
</style>
