<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { masterApi, type MasterBrand, type MasterMetric, type MasterProcess } from '@/api/xiangyang'

const processes = ref<MasterProcess[]>([])
const brands = ref<MasterBrand[]>([])
const metrics = ref<MasterMetric[]>([])
const processId = ref<number | undefined>(undefined)
const loading = ref(false)

async function loadProcesses() {
  processes.value = await masterApi.processes()
}

async function loadBrands() {
  brands.value = await masterApi.brands()
}

async function loadMetrics() {
  metrics.value = await masterApi.metrics(processId.value)
}

watch(processId, loadMetrics)

onMounted(async () => {
  loading.value = true
  try {
    await Promise.all([loadProcesses(), loadBrands(), loadMetrics()])
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div v-loading="loading" class="master">
    <el-row :gutter="16">
      <el-col :md="10">
        <el-card class="block" header="工序主数据">
          <el-table :data="processes" stripe>
            <el-table-column prop="stage_order" label="顺序" width="70" />
            <el-table-column prop="process_name" label="工序" width="130" />
            <el-table-column prop="process_code" label="编码" width="110" />
            <el-table-column prop="description" label="说明" min-width="140" show-overflow-tooltip />
          </el-table>
        </el-card>
      </el-col>
      <el-col :md="14">
        <el-card class="block" header="牌号主数据（按工序批次汇总）">
          <el-table :data="brands" stripe height="320">
            <el-table-column prop="brand_code" label="牌号" width="160" />
            <el-table-column prop="batch_count" label="批次" width="120" />
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <el-card class="block" header="测点字典">
      <el-select v-model="processId" clearable placeholder="全部工序" style="width: 200px; margin-bottom: 12px">
        <el-option v-for="p in processes" :key="p.id" :label="p.process_name" :value="p.id" />
      </el-select>
      <el-table :data="metrics" stripe height="360">
        <el-table-column prop="process_name" label="工序" width="120" />
        <el-table-column prop="metric_name" label="测点名称" min-width="220" show-overflow-tooltip />
        <el-table-column prop="unit" label="单位" width="70" />
        <el-table-column prop="category" label="类别" width="100" />
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-tag :type="row.is_active ? 'success' : 'info'">{{ row.is_active ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="合格区间" width="150">
          <template #default="{ row }">
            <span v-if="row.spec_low != null && row.spec_high != null">
              {{ row.spec_low }} ~ {{ row.spec_high }} {{ row.unit ?? '' }}
            </span>
            <span v-else>未单列</span>
          </template>
        </el-table-column>
        <el-table-column prop="caliber_note" label="口径备注" min-width="180" show-overflow-tooltip />
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
.master {
  display: grid;
  gap: 16px;
}

.block {
  margin-bottom: 16px;
}
</style>
