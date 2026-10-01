<script setup lang="ts">
import { statusTone } from '@/domain/statusTone'
import * as echarts from '@/charts/runtime'
import { initChart, useChartResize } from '@/charts/theme'
import { ElMessage } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  cancelExperiment, createExperiment, downloadExperimentReport, downloadModel,
  getExperiment, getExperiments, getModels, getTrainingCapabilities, getTrainStatus,
  previewModel, publishExperiment, type ExperimentInfo, type ModelInfo,
  type ModelPreview, type RankingRow, type TrainingCapabilities, type TrainStatusRow,
} from '@/api/forecast'

const router = useRouter()
const route = useRoute()
const activeTab = ref('compare')
const capabilities = ref<TrainingCapabilities | null>(null)
const trainStatus = ref<TrainStatusRow[]>([])
const models = ref<ModelInfo[]>([])
const experiments = ref<ExperimentInfo[]>([])
const selectedProcess = ref('')
const selectedHorizon = ref(60)
const currentExperiment = ref<ExperimentInfo | null>(null)
const loading = ref(false)
const starting = ref(false)
const publishing = ref(false)
const downloadingKey = ref('')
const errorMessage = ref('')
const previewVisible = ref(false)
const previewLoading = ref(false)
const previewData = ref<ModelPreview | null>(null)
const previewModelRow = ref<ModelInfo | null>(null)
const previewBatch = ref('')
const previewChartRef = ref<HTMLDivElement>()
let previewChart: echarts.ECharts | null = null
let pollTimer: number | undefined

const runningStatuses = new Set(['QUEUED', 'RUNNING', 'PUBLISHING'])
const processRow = computed(() => trainStatus.value.find((row) => row.processKey === selectedProcess.value))
const canStart = computed(() => Boolean(capabilities.value?.torchAvailable)
  && (processRow.value?.archivedBatches ?? 0) >= 2
  && !experiments.value.some((item) => runningStatuses.has(item.status)))

const algorithmNames: Record<string, string> = {
  persistence: 'Persistence 基线', ridge: 'Ridge', hgbdt: 'HGBDT',
  dlinear: 'DLinear', gru: 'GRU', cnn_tcn: 'CNN-TCN', patchtst: 'PatchTST',
}
function algorithmName(key?: string | null) { return key ? algorithmNames[key] ?? key : '--' }
function displayAlgorithm(experiment: ExperimentInfo) {
  return experiment.publication?.algorithm ?? experiment.currentAlgorithm
}
function publicationMessage(experiment: ExperimentInfo) {
  const publication = experiment.publication
  if (!publication?.published) return ''
  const winner = publication.validation?.rankingRows?.find(
    (row) => row.algorithm === publication.algorithm,
  )
  return `发布成功：${algorithmName(publication.algorithm ?? '')} ${publication.version ?? ''}`
    + (winner ? `；完整验证 MAE ${winner.mae}，相对 Persistence 提升 ${winner.skillPct}%` : '')
}

function rankingRows(experiment: ExperimentInfo | null): RankingRow[] {
  if (!experiment?.result) return []
  if (experiment.result.rankingRows?.length) return experiment.result.rankingRows
  const historical = experiment.result.results?.find(
    (item) => item.processKey === selectedProcess.value || selectedProcess.value === '',
  ) as { ranking?: string[]; meanMae?: Record<string, number>; skillPct?: Record<string, number> } | undefined
  return (historical?.ranking ?? []).map((algorithm) => ({
    algorithm, mae: historical?.meanMae?.[algorithm] ?? 0, rmse: 0,
    skillPct: historical?.skillPct?.[algorithm] ?? 0, seconds: 0,
  }))
}
function fullRankingRows(experiment: ExperimentInfo | null): RankingRow[] {
  return experiment?.publication?.validation?.rankingRows ?? []
}

async function refresh() {
  loading.value = true
  errorMessage.value = ''
  try {
    const [capabilityResponse, statusResponse, modelResponse, experimentResponse] = await Promise.all([
      getTrainingCapabilities(), getTrainStatus(), getModels(), getExperiments(),
    ])
    capabilities.value = capabilityResponse.data
    trainStatus.value = statusResponse.data
    models.value = modelResponse.data
    experiments.value = experimentResponse.data
    if (!selectedProcess.value) {
      const requested = typeof route.query.processKey === 'string' ? route.query.processKey : ''
      selectedProcess.value = trainStatus.value.find((row) => row.archivedBatches >= 2)?.processKey
        ?? trainStatus.value[0]?.processKey ?? ''
      if (requested && trainStatus.value.some((row) => row.processKey === requested)) selectedProcess.value = requested
    }
    const running = experiments.value.find((item) => runningStatuses.has(item.status))
    if (running) {
      currentExperiment.value = running
      startPolling(running.id)
    } else if (!currentExperiment.value) {
      currentExperiment.value = experiments.value.find((item) =>
        !item.historical
        && item.processKey === selectedProcess.value
        && item.horizonSeconds === selectedHorizon.value,
      ) ?? null
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '模型管理数据加载失败'
  } finally { loading.value = false }
}

async function startComparison() {
  if (!canStart.value) return
  starting.value = true
  try {
    const response = await createExperiment(selectedProcess.value, selectedHorizon.value)
    currentExperiment.value = response.data
    ElMessage.success('七算法比较任务已启动，可以离开页面后再回来查看')
    startPolling(response.data.id)
  } catch (error) { ElMessage.error(error instanceof Error ? error.message : '实验启动失败') }
  finally { starting.value = false }
}

function startPolling(id: string) {
  if (pollTimer) window.clearInterval(pollTimer)
  const poll = async () => {
    try {
      const response = await getExperiment(id)
      currentExperiment.value = response.data
      const index = experiments.value.findIndex((item) => item.id === id)
      if (index >= 0) experiments.value[index] = response.data
      else experiments.value.unshift(response.data)
      if (!runningStatuses.has(response.data.status)) {
        if (pollTimer) window.clearInterval(pollTimer)
        pollTimer = undefined
        await refresh()
      }
    } catch { if (pollTimer) window.clearInterval(pollTimer); pollTimer = undefined }
  }
  void poll()
  pollTimer = window.setInterval(() => void poll(), 2000)
}

async function requestCancel() {
  if (!currentExperiment.value) return
  await cancelExperiment(currentExperiment.value.id)
  ElMessage.info('已请求取消，当前训练小步结束后停止')
}
async function requestPublish() {
  if (!currentExperiment.value) return
  publishing.value = true
  try {
    const response = await publishExperiment(currentExperiment.value.id)
    currentExperiment.value = response.data
    ElMessage.success('完整留一批次验证与发布任务已启动')
    startPolling(response.data.id)
  } catch (error) { ElMessage.error(error instanceof Error ? error.message : '发布验证启动失败') }
  finally { publishing.value = false }
}
function viewExperiment(row: ExperimentInfo) {
  currentExperiment.value = row
  if (row.processKey !== 'all') selectedProcess.value = row.processKey
  selectedHorizon.value = row.horizonSeconds
  activeTab.value = 'compare'
  if (runningStatuses.has(row.status)) startPolling(row.id)
}

async function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url; link.download = filename; link.click(); URL.revokeObjectURL(url)
}
async function downloadReport(row: ExperimentInfo, format: 'json' | 'csv') {
  await saveBlob(await downloadExperimentReport(row.id, format), `${row.id}.${format}`)
}
async function handleDownload(model: ModelInfo) {
  const key = `${model.processKey}-${model.horizonSeconds}-${model.version}`
  downloadingKey.value = key
  try { await saveBlob(await downloadModel(model), `${model.processKey}_${model.horizonSeconds}s_${model.version}.zip`) }
  catch (error) { ElMessage.error(error instanceof Error ? error.message : '模型下载失败') }
  finally { downloadingKey.value = '' }
}

function openPreview(model: ModelInfo) {
  previewModelRow.value = model
  previewBatch.value = trainStatus.value.find((row) => row.processKey === model.processKey)?.batchNos[0] ?? ''
  previewData.value = null; previewVisible.value = true
}
function hasArchiveBatch(processKey: string) {
  return (trainStatus.value.find((row) => row.processKey === processKey)?.batchNos.length ?? 0) > 0
}
function useModel(model: { processKey: string; horizonSeconds: number; version: string }) {
  void router.push({ path: '/realtime', query: {
    processKey: model.processKey, horizonSeconds: String(model.horizonSeconds), version: model.version,
  } })
}
async function runPreview() {
  if (!previewModelRow.value || !previewBatch.value) return
  previewLoading.value = true
  try {
    previewData.value = (await previewModel(previewModelRow.value, previewBatch.value)).data
    await nextTick()
    previewChart ??= initChart(previewChartRef.value!)
    previewChart.setOption({
      tooltip: { trigger: 'axis' }, legend: { data: ['实际值', '预测值'] },
      grid: { left: 55, right: 24, top: 42, bottom: 55 },
      xAxis: { type: 'category', data: previewData.value.points.map((point) => point.time.slice(11)) },
      yAxis: { type: 'value', scale: true, name: '含水率' },
      series: [
        { name: '实际值', type: 'line', showSymbol: false, data: previewData.value.points.map((p) => p.actualValue) },
        { name: '预测值', type: 'line', showSymbol: false, lineStyle: { type: 'dashed' }, data: previewData.value.points.map((p) => p.predictedValue) },
      ],
    })
  } catch (error) { ElMessage.error(error instanceof Error ? error.message : '预测试用失败') }
  finally { previewLoading.value = false }
}

function statusLabel(status: string) {
  return ({ QUEUED: '排队中', RUNNING: '比较中', COMPLETED: '比较完成', PUBLISHING: '验证发布中',
    PUBLISHED: '已发布', REJECTED: '发布未通过', FAILED: '失败', CANCELED: '已取消',
    INTERRUPTED: '已中断', HISTORICAL: '历史实验' } as Record<string, string>)[status] ?? status
}

onMounted(() => void refresh())
onBeforeUnmount(() => { if (pollTimer) window.clearInterval(pollTimer); previewChart?.dispose() })

useChartResize([previewChartRef], () => [previewChart])
</script>

<template>
  <div class="model-page">
    <section class="page-banner">
      <div><span class="banner-tag">MODEL WORKFLOW</span><h2>模型训练与发布</h2>
        <p>训练数据 → 七算法比较 → 完整验证 → 发布预测 → 模型下载。</p></div>
      <div class="banner-actions"><el-button @click="router.push('/imports')">导入训练数据</el-button>
        <el-button type="primary" :loading="loading" @click="refresh">刷新状态</el-button></div>
    </section>
    <el-alert v-if="errorMessage" type="error" show-icon :closable="false" :title="errorMessage" />
    <el-alert v-else-if="capabilities && !capabilities.torchAvailable" type="warning" show-icon :closable="false" :title="capabilities.message" />

    <el-tabs v-model="activeTab" type="border-card">
      <el-tab-pane label="训练与比较" name="compare">
        <div class="experiment-form">
          <el-select v-model="selectedProcess" placeholder="选择工序" style="width: 190px">
            <el-option v-for="row in trainStatus" :key="row.processKey" :label="`${row.processName}（${row.archivedBatches} 批次）`" :value="row.processKey" />
          </el-select>
          <el-radio-group v-model="selectedHorizon">
            <el-radio-button :value="60">提前 60 秒（未来 1 分钟）</el-radio-button>
            <el-radio-button :value="300">提前 300 秒（未来 5 分钟）</el-radio-button>
          </el-radio-group>
          <el-button type="primary" :disabled="!canStart" :loading="starting" @click="startComparison">开始七算法比较</el-button>
        </div>
        <p class="helper">快速比较使用最多 3 个留出批次、深度模型每折 6 轮；所有算法使用相同测试批次、时间点和预测目标。</p>

        <el-card v-if="currentExperiment" shadow="never" class="progress-card">
          <template #header><div class="card-head"><span>{{ currentExperiment.processName }} · 提前 {{ currentExperiment.horizonSeconds }} 秒</span><el-tag :type="statusTone(currentExperiment.status)">{{ statusLabel(currentExperiment.status) }}</el-tag></div></template>
          <el-progress :percentage="Math.round(currentExperiment.progressPct || 0)" />
          <div class="progress-detail"><span>阶段：{{ currentExperiment.stage }}</span>
            <span v-if="displayAlgorithm(currentExperiment)">算法：{{ algorithmName(displayAlgorithm(currentExperiment)) }}</span>
            <span>验证折：{{ currentExperiment.currentFold || 0 }}/{{ currentExperiment.totalFolds || 0 }}</span>
            <span v-if="currentExperiment.currentEpoch">训练轮次：{{ currentExperiment.currentEpoch }}/{{ currentExperiment.totalEpochs }}</span>
            <span>耗时：{{ currentExperiment.elapsedSeconds }} 秒</span></div>
          <el-alert v-if="currentExperiment.error" type="error" :closable="false" :title="currentExperiment.error.split('\n')[0]" />
          <el-alert v-if="currentExperiment.publication?.published" type="success" :closable="false" :title="publicationMessage(currentExperiment)" />
          <el-alert v-if="currentExperiment.publication && !currentExperiment.publication.published" type="warning" :closable="false" :title="currentExperiment.publication.reason || '发布验证未通过，继续保留当前模型'" />
          <div class="progress-actions">
            <el-button v-if="currentExperiment.publication?.published && currentExperiment.publication.version" type="primary"
              @click="useModel({ processKey: currentExperiment.processKey, horizonSeconds: currentExperiment.horizonSeconds, version: currentExperiment.publication.version })">使用此模型 · 实时回放</el-button>
            <el-button v-if="runningStatuses.has(currentExperiment.status)" type="danger" plain @click="requestCancel">取消任务</el-button>
            <el-button v-if="currentExperiment.status === 'COMPLETED' && !currentExperiment.historical" type="success" :loading="publishing" @click="requestPublish">验证并发布推荐模型</el-button></div>
        </el-card>

        <el-card v-if="rankingRows(currentExperiment).length" shadow="never">
          <template #header>快速比较排行榜（MAE/RMSE 越小越好）</template>
          <el-table :data="rankingRows(currentExperiment)" stripe>
            <el-table-column type="index" label="排名" width="70" />
            <el-table-column label="算法" width="150"><template #default="{ row }"><strong>{{ algorithmName(row.algorithm) }}</strong></template></el-table-column>
            <el-table-column prop="mae" label="MAE" width="110" />
            <el-table-column label="RMSE" width="110"><template #default="{ row }">{{ row.rmse || '--' }}</template></el-table-column>
            <el-table-column label="相对基线提升" width="140"><template #default="{ row }"><span :class="row.skillPct >= 0 ? 'positive' : 'negative'">{{ row.skillPct > 0 ? '+' : '' }}{{ row.skillPct }}%</span></template></el-table-column>
            <el-table-column prop="seconds" label="耗时（秒）" width="110" />
            <el-table-column label="结论" min-width="150"><template #default="{ row, $index }">{{ $index === 0 ? '推荐候选' : row.skillPct < 0 ? '弱于基线' : '通过基线' }}</template></el-table-column>
          </el-table>
          <el-collapse v-if="currentExperiment?.result?.foldRows?.length" class="fold-detail"><el-collapse-item title="查看各验证批次明细">
            <el-table :data="currentExperiment.result.foldRows" size="small" max-height="360"><el-table-column prop="heldOut" label="留出批次" min-width="190" />
              <el-table-column label="算法" width="120"><template #default="{ row }">{{ algorithmName(row.algorithm) }}</template></el-table-column>
              <el-table-column prop="samples" label="样本" width="80" /><el-table-column prop="mae" label="MAE" width="100" /><el-table-column prop="rmse" label="RMSE" width="100" /></el-table>
          </el-collapse-item></el-collapse>
        </el-card>
        <el-card v-if="fullRankingRows(currentExperiment).length" shadow="never">
          <template #header>完整验证排名（所有有效批次）</template>
          <p class="helper">这张表用于决定是否允许发布。快速比较第一名会先接受完整验证；完整验证第一名不一定与快速比较第一名相同。</p>
          <el-table :data="fullRankingRows(currentExperiment)" stripe>
            <el-table-column type="index" label="排名" width="70" />
            <el-table-column label="算法" width="150"><template #default="{ row }"><strong>{{ algorithmName(row.algorithm) }}</strong></template></el-table-column>
            <el-table-column prop="mae" label="MAE" width="110" />
            <el-table-column prop="rmse" label="RMSE" width="110" />
            <el-table-column label="相对基线提升" width="140"><template #default="{ row }"><span :class="row.skillPct >= 0 ? 'positive' : 'negative'">{{ row.skillPct > 0 ? '+' : '' }}{{ row.skillPct }}%</span></template></el-table-column>
            <el-table-column prop="seconds" label="耗时（秒）" width="110" />
            <el-table-column label="说明" min-width="150"><template #default="{ row, $index }">{{ row.algorithm === currentExperiment?.publication?.algorithm ? '已发布候选' : $index === 0 ? '完整验证第一' : '参照结果' }}</template></el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="实验记录" name="history">
        <el-table :data="experiments" stripe empty-text="暂无实验记录"><el-table-column prop="createdAt" label="创建时间" width="170" />
          <el-table-column prop="processName" label="工序" width="120" /><el-table-column label="时域" width="100"><template #default="{ row }">{{ row.horizonSeconds }} 秒</template></el-table-column>
          <el-table-column label="状态" width="130"><template #default="{ row }"><el-tag :type="statusTone(row.status)">{{ statusLabel(row.status) }}</el-tag></template></el-table-column>
          <el-table-column prop="stage" label="说明" min-width="220" /><el-table-column label="操作" width="250" fixed="right"><template #default="{ row }">
            <el-button link type="primary" @click="viewExperiment(row)">查看</el-button><el-button link @click="downloadReport(row, 'json')">JSON</el-button><el-button link @click="downloadReport(row, 'csv')">CSV</el-button>
          </template></el-table-column></el-table>
      </el-tab-pane>

      <el-tab-pane label="已发布模型" name="models">
        <el-table :data="models" stripe empty-text="暂无模型"><el-table-column prop="processName" label="工序" width="120" />
          <el-table-column label="时域" width="100"><template #default="{ row }">提前 {{ row.horizonSeconds }} 秒</template></el-table-column><el-table-column prop="version" label="版本" width="170" />
          <el-table-column label="算法" width="110"><template #default="{ row }">{{ algorithmName(row.algo) }}</template></el-table-column><el-table-column label="格式" width="90"><template #default="{ row }">{{ row.modelFormat === 'torch' ? 'PyTorch' : 'joblib' }}</template></el-table-column>
          <el-table-column label="状态" width="90"><template #default="{ row }"><el-tag :type="row.active ? 'success' : 'info'">{{ row.active ? '使用中' : '历史版' }}</el-tag></template></el-table-column><el-table-column label="训练批次" width="90"><template #default="{ row }">{{ row.trainBatches }}</template></el-table-column>
          <el-table-column label="技能分" width="100"><template #default="{ row }">{{ row.cvSkillPct == null ? '--' : `${row.cvSkillPct > 0 ? '+' : ''}${row.cvSkillPct}%` }}</template></el-table-column>
          <el-table-column label="操作" width="260" fixed="right"><template #default="{ row }"><el-button link type="primary" @click="useModel(row)">使用此模型</el-button><el-button link type="primary" :disabled="!hasArchiveBatch(row.processKey)" @click="openPreview(row)">预测试用</el-button><el-button link type="primary" :loading="downloadingKey === `${row.processKey}-${row.horizonSeconds}-${row.version}`" @click="handleDownload(row)">下载</el-button></template></el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="previewVisible" title="模型预测试用" width="80%" @closed="previewChart?.clear()">
      <el-alert type="info" :closable="false" title="使用训练归档批次进行功能试用，仅用于检查模型能否正常推理，不代表泛化效果。" />
      <el-alert v-if="!previewBatch" type="warning" :closable="false" title="当前工序没有归档批次，暂时不能预测试用。请先导入该工序的原始批次数据。" />
      <div class="preview-form"><el-select v-model="previewBatch" :disabled="!previewBatch" placeholder="选择归档批次" style="width: 260px">
        <el-option v-for="batch in trainStatus.find((row) => row.processKey === previewModelRow?.processKey)?.batchNos ?? []" :key="batch" :label="batch" :value="batch" />
      </el-select><el-button type="primary" :disabled="!previewBatch" :loading="previewLoading" @click="runPreview">运行试用</el-button></div>
      <div v-show="previewData" ref="previewChartRef" class="preview-chart" />
    </el-dialog>
  </div>
</template>

<style scoped>
.model-page { display: grid; gap: 20px; }
.page-banner { display: flex; justify-content: space-between; gap: 24px; align-items: flex-start; padding: 28px; border-radius: 12px; background: var(--panel-bg); border: 1px solid var(--line-color); box-shadow: var(--shadow-soft); }
.banner-tag { display: inline-block; padding: 6px 14px; border-radius: 999px; background: var(--primary-soft); color: var(--primary-color); font-size: 12px; letter-spacing: .08em; }
.page-banner h2 { margin: 16px 0 10px; font-size: 20px; color: var(--text-main); }
.page-banner p, .helper { color: var(--text-secondary); }
.banner-actions, .experiment-form, .progress-detail, .progress-actions, .preview-form { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
.experiment-form { padding: 8px 0 4px; }.helper { margin: 10px 0 18px; }.progress-card { margin-bottom: 18px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }.progress-detail { margin: 14px 0; font-size: 13px; color: var(--text-secondary); }.progress-actions { margin-top: 14px; }.fold-detail { margin-top: 14px; }
.positive { color: #4ade80; font-weight: 600; }.negative { color: #fb7185; font-weight: 600; }.preview-form { margin: 18px 0; }.preview-chart { height: 430px; width: 100%; }
@media (max-width: 900px) { .page-banner { flex-direction: column; } }
</style>
