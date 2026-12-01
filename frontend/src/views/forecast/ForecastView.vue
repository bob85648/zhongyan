<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { forecastApi, type ForecastStatus } from '@/api/xiangyang'

const status = ref<ForecastStatus | null>(null)

onMounted(async () => {
  status.value = await forecastApi.status()
})
</script>

<template>
  <div class="forecast">
    <el-card>
      <el-result icon="info" title="水分预测模型（本期预留入口）" :sub-title="status?.message ?? ''">
        <template #extra>
          <el-tag :type="status?.enabled ? 'success' : 'info'">
            {{ status?.enabled ? '已启用' : '未启用' }}
          </el-tag>
        </template>
      </el-result>
    </el-card>

    <el-card class="block" header="规划接入的模型">
      <el-timeline>
        <el-timeline-item v-for="(m, i) in status?.plannedModels ?? []" :key="m" :timestamp="`规划 ${i + 1}`">
          {{ m }}
        </el-timeline-item>
      </el-timeline>
    </el-card>

    <el-alert type="warning" :closable="false" title="本期仅完成数据治理与统计展示；时序预测模型将在口径复核通过后离线训练、离线评估，不直接在 Web 端出预测结论。" />
  </div>
</template>

<style scoped>
.forecast {
  display: grid;
  gap: 16px;
}

.block {
  margin-bottom: 16px;
}
</style>
