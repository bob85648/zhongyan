<script setup lang="ts">
import { statusTone } from '@/domain/statusTone'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import * as echarts from '@/charts/runtime'
import { initChart, useChartResize } from '@/charts/theme'
import { getModels, type ModelInfo } from '@/api/forecast'
import { getReplaySources, getReplays, inspectReplay, createReplay, getReplay, controlReplay, replayReport,
  uploadEvaluation, type ReplaySource, type ReplayRequest, type ReplayInspection, type ReplaySession,
  type ReplayEvent, type Prediction } from '@/api/replay'

const route = useRoute(), router = useRouter()
const models = ref<ModelInfo[]>([]), sources = ref<ReplaySource[]>([]), history = ref<ReplaySession[]>([])
const modelKey = ref(''), sourceId = ref(''), speed = ref(10)
const inspection = ref<ReplayInspection | null>(null), session = ref<ReplaySession | null>(null)
const events = ref<ReplayEvent[]>([]), busy = ref(false), uploading = ref(false), error = ref('')
const chartEl = ref<HTMLDivElement>()
let chart: echarts.ECharts | undefined, timer: number | undefined, cursor = 0, generation = 0, disposed = false
const activeStates = new Set(['QUEUED', 'RUNNING', 'PAUSED'])
const keyOf = (m: ModelInfo) => `${m.processKey}:${m.horizonSeconds}:${m.version}`
const model = computed(() => models.value.find(m => keyOf(m) === modelKey.value))
const availableSources = computed(() => sources.value.filter(s => s.processKey === model.value?.processKey))
const activeTask = computed(() => history.value.find(s => activeStates.has(s.status)))
const isActive = computed(() => session.value && activeStates.has(session.value.status))
const labels: Record<string, string> = { QUEUED: '准备中', RUNNING: '回放中', PAUSED: '已暂停', COMPLETED: '已完成', STOPPED: '已结束', FAILED: '失败', INTERRUPTED: '已中断' }
const metric = (v: number | null | undefined) => v == null ? '—' : v.toFixed(3)
const predictions = computed(() => {
  const result = new Map<number, Prediction>()
  for (const e of events.value) {
    if (e.prediction) result.set(e.seq, { ...e.prediction })
    for (const match of e.settled) { const p = result.get(match.predictionSeq); if (p) p.actualValue = match.actualValue }
  }
  return [...result.values()]
})
const alerts = computed(() => predictions.value.filter(p => p.alert).slice(-100).reverse())

function payload(): ReplayRequest {
  if (!model.value || !sourceId.value) throw new Error('请选择模型和回放批次')
  return { sourceId: sourceId.value, processKey: model.value.processKey, horizonSeconds: model.value.horizonSeconds,
    modelVersion: model.value.version, speed: speed.value }
}
function message(e: unknown) { return e instanceof Error ? e.message : '操作失败，请重试' }
watch([modelKey, sourceId, speed], () => { inspection.value = null })
watch(modelKey, () => {
  if (!availableSources.value.some(s => s.id === sourceId.value)) sourceId.value = availableSources.value[0]?.id ?? ''
})

async function inspectInput() {
  busy.value = true; error.value = ''
  try { inspection.value = (await inspectReplay(payload())).data }
  catch (e) { error.value = message(e) }
  finally { busy.value = false }
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement, file = input.files?.[0]
  if (!file) return
  uploading.value = true; error.value = ''
  try {
    const response = await uploadEvaluation(file)
    sources.value = (await getReplaySources()).data
    const source = response.data[0]
    if (source) {
      if (model.value?.processKey !== source.processKey) {
        const match = models.value.find(m => m.processKey === source.processKey && m.horizonSeconds === 60 && m.active)
          ?? models.value.find(m => m.processKey === source.processKey)
        modelKey.value = match ? keyOf(match) : ''
        await nextTick()
      }
      sourceId.value = source.id
    }
    ElMessage.success('验证文件已保存；请选择批次并检查数据，不会自动加入训练')
  } catch (e) { error.value = message(e) }
  finally { uploading.value = false; input.value = '' }
}
async function start() {
  busy.value = true; error.value = ''
  try {
    const result = await createReplay(payload())
    history.value = (await getReplays()).data
    await selectSession(result.data.id)
  } catch (e) { error.value = message(e) }
  finally { busy.value = false }
}
function draw() {
  if (!chartEl.value) return
  chart ??= initChart(chartEl.value)
  const timeline = [...new Set([...events.value.map(e => e.time), ...predictions.value.map(p => p.forecastTime)])].sort()
  const actual = new Map(events.value.map(e => [e.time, e.actualValue]))
  const predicted = new Map(predictions.value.map(p => [p.forecastTime, p.predictedValue]))
  chart.setOption({
    tooltip: { trigger: 'axis' }, legend: { data: ['已到达实际值', '未来预测值'] },
    grid: { left: 62, right: 24, top: 48, bottom: 76 },
    xAxis: { type: 'category', data: timeline, axisLabel: { formatter: (v: string) => v.slice(11) } },
    yAxis: { type: 'value', scale: true, name: '含水率（%）' },
    dataZoom: [{ type: 'inside' }, { type: 'slider', bottom: 12 }],
    series: [
      { name: '已到达实际值', type: 'line', showSymbol: false, connectNulls: false, data: timeline.map(t => actual.get(t) ?? null), itemStyle: { color: '#38bdf8' } },
      { name: '未来预测值', type: 'line', showSymbol: false, connectNulls: false, data: timeline.map(t => predicted.get(t) ?? null), lineStyle: { type: 'dashed' }, itemStyle: { color: '#a78bfa' } },
    ],
  })
}
async function selectSession(id: string) {
  chart?.dispose(); chart = undefined
  generation++; cursor = 0; events.value = []; session.value = null
  if (timer) window.clearTimeout(timer)
  await router.replace({ query: { ...route.query, replayId: id } })
  await poll(id, generation)
  const selectedSession = session.value as ReplaySession | null
  if (selectedSession?.id === id) {
    const selected = models.value.find(m => m.processKey === selectedSession.processKey
      && m.horizonSeconds === selectedSession.horizonSeconds && m.version === selectedSession.modelVersion)
    if (selected) modelKey.value = keyOf(selected)
    await nextTick()
    sourceId.value = selectedSession.source.id
    speed.value = selectedSession.speed
  }
}
async function poll(id: string, token: number) {
  if (disposed || token !== generation) return
  try {
    const next = (await getReplay(id, cursor)).data
    if (disposed || token !== generation) return
    session.value = next; cursor = next.cursor
    events.value.push(...next.events)
    const idx = history.value.findIndex(s => s.id === id)
    if (idx >= 0) history.value[idx] = next
    await nextTick()
    if (disposed || token !== generation) return
    draw(); error.value = ''
    if (activeStates.has(next.status) || cursor < next.position) timer = window.setTimeout(() => void poll(id, token), cursor < next.position ? 50 : 1000)
  } catch (e) {
    if (disposed || token !== generation) return
    error.value = `结果刷新失败，将自动重试：${message(e)}`
    timer = window.setTimeout(() => void poll(id, token), 3000)
  }
}
async function action(name: 'pause' | 'resume' | 'stop') {
  if (!session.value) return
  busy.value = true
  try {
    const result = (await controlReplay(session.value.id, name)).data
    session.value = { ...result, events: session.value.events }
    history.value = (await getReplays()).data
    ElMessage.success(name === 'stop' ? '回放已结束，结果已保留' : name === 'pause' ? '已请求暂停' : '已请求继续')
  } catch (e) { error.value = message(e) }
  finally { busy.value = false }
}
async function download(id: string) {
  try {
    const blob = await replayReport(id), url = URL.createObjectURL(blob), a = document.createElement('a')
    a.href = url; a.download = `${id}.csv`; a.click(); URL.revokeObjectURL(url)
  } catch (e) { error.value = message(e) }
}
async function refreshHistory() {
  try { history.value = (await getReplays()).data }
  catch (e) { error.value = message(e) }
}
function resize() { chart?.resize() }
onMounted(async () => {
  try {
    const [m, s, h] = await Promise.all([getModels(), getReplaySources(), getReplays()])
    if (disposed) return
    models.value = m.data; sources.value = s.data; history.value = h.data
    const requested = models.value.find(x => x.processKey === route.query.processKey && String(x.horizonSeconds) === route.query.horizonSeconds && x.version === route.query.version)
    const selected = requested ?? models.value.find(x => x.processKey === 'drying' && x.horizonSeconds === 60 && x.active) ?? models.value[0]
    modelKey.value = selected ? keyOf(selected) : ''
    await nextTick()
    sourceId.value = availableSources.value[0]?.id ?? ''
    // Opening this page should immediately show something useful. Prefer an
    // explicitly linked run, then a live run, then the latest completed result.
    const latestResult = history.value.find(item => item.status === 'COMPLETED') ?? history.value[0]
    const id = typeof route.query.replayId === 'string'
      ? route.query.replayId
      : !requested
        ? activeTask.value?.id ?? latestResult?.id
        : undefined
    if (id) await selectSession(id)
  } catch (e) { error.value = message(e) }
  window.addEventListener('resize', resize)
})
onBeforeUnmount(() => { disposed = true; generation++; if (timer) window.clearTimeout(timer); chart?.dispose(); window.removeEventListener('resize', resize) })

useChartResize([chartEl], () => [chart])
</script>

<template>
  <div class="realtime-page">
    <section class="replay-banner">
      <div><el-tag type="warning" effect="dark">历史回放 · 真实批次数据</el-tag><h2>让模型跟着生产时间预测</h2>
        <p>选择模型 → 准备批次 → 滚动预测 → 实际值到达后评估。回放结果独立保存。</p></div>
      <el-button @click="router.push('/model-management')">返回模型训练</el-button>
    </section>
    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />
    <el-card shadow="never">
      <template #header><strong>1. 选择模型与回放数据</strong></template>
      <el-form label-position="top" class="replay-form" :disabled="busy || uploading">
        <el-form-item label="固定模型版本 / 预测时域">
          <el-select v-model="modelKey" placeholder="选择已发布模型" filterable>
            <el-option v-for="m in models" :key="keyOf(m)" :value="keyOf(m)" :label="`${m.processName} · ${m.algo.toUpperCase()} · ${m.horizonSeconds}秒 · ${m.version}${m.active ? '（使用中）' : '（历史版）'}`" />
          </el-select>
        </el-form-item>
        <el-form-item label="同工序回放批次">
          <el-select v-model="sourceId" placeholder="选择归档批次或上传验证文件" filterable>
            <el-option v-for="s in availableSources" :key="s.id" :value="s.id" :label="`${s.batchNo} · ${s.kind === 'archive' ? '已有归档' : '验证文件'}`" />
          </el-select>
        </el-form-item>
        <el-form-item label="回放速度"><el-radio-group v-model="speed"><el-radio-button :value="1">1×</el-radio-button><el-radio-button :value="10">10×</el-radio-button><el-radio-button :value="60">60×</el-radio-button></el-radio-group></el-form-item>
      </el-form>
      <div class="actions">
        <label class="upload-button">{{ uploading ? '上传中…' : '上传新的验证 Excel' }}<input type="file" accept=".xlsx,.xls" :disabled="uploading || busy" @change="upload" /></label>
        <el-button :disabled="!sourceId || !model || uploading" :loading="busy" @click="inspectInput">检查数据</el-button>
        <el-button type="primary" :disabled="!inspection || inspection.longestWindow < inspection.requiredSamples || !!activeTask || uploading" :loading="busy" @click="start">开始回放预测</el-button>
        <el-button v-if="activeTask && activeTask.id !== session?.id" link type="primary" @click="selectSession(activeTask.id)">查看正在运行的回放</el-button>
      </div>
      <p class="helper">验证上传不会加入训练池。每次回放固定所选版本，发布新模型不会改变进行中的回放。</p>
      <el-descriptions v-if="inspection" :column="3" border class="inspection">
        <el-descriptions-item label="批次">{{ inspection.batchNo }}</el-descriptions-item>
        <el-descriptions-item label="有效 / 总采样">{{ inspection.validSamples }} / {{ inspection.totalSamples }}</el-descriptions-item>
        <el-descriptions-item label="连续有效窗口">最长 {{ inspection.longestWindow }} 点 / 要求 {{ inspection.requiredSamples }} 点</el-descriptions-item>
        <el-descriptions-item label="时间范围" :span="2">{{ inspection.startTime }} — {{ inspection.endTime }}</el-descriptions-item>
        <el-descriptions-item label="评估性质">{{ inspection.exposureLabel }}</el-descriptions-item>
      </el-descriptions>
    </el-card>

    <el-card v-if="session" shadow="never">
      <template #header><div class="section-head"><strong>2. {{ session.processName }} · {{ session.batchNo }}</strong><el-tag :type="statusTone(session.status)">{{ labels[session.status] ?? session.status }}</el-tag></div></template>
      <div class="session-meta"><span>{{ session.algo.toUpperCase() }} · {{ session.modelVersion }} · 提前 {{ session.horizonSeconds }} 秒</span><span>{{ session.speed }}× 回放</span><span>{{ session.exposureLabel }}</span></div>
      <el-progress :percentage="session.progressPct" />
      <div class="section-head"><p>{{ session.currentTime ?? '等待首个采样点' }} · {{ session.status === 'PAUSED' ? '已暂停' : session.stage }}</p>
        <div class="actions"><el-button v-if="isActive && session.command !== 'PAUSE'" :disabled="busy" @click="action('pause')">暂停</el-button>
          <el-button v-if="isActive && session.command === 'PAUSE'" :disabled="busy" @click="action('resume')">继续</el-button>
          <el-button v-if="isActive" type="danger" plain :disabled="busy" @click="action('stop')">结束回放</el-button>
          <el-button @click="download(session.id)">下载结果 CSV</el-button></div>
      </div>
      <el-alert v-if="session.error" type="error" :title="session.error" :closable="false" />
      <div class="metrics">
        <div><span>已评估预测点</span><strong>{{ session.metrics.evaluated }}</strong></div>
        <div><span>MAE</span><strong>{{ metric(session.metrics.mae) }}</strong></div>
        <div><span>RMSE</span><strong>{{ metric(session.metrics.rmse) }}</strong></div>
        <div><span>相对基线改善</span><strong>{{ metric(session.metrics.skillPct) }}{{ session.metrics.skillPct == null ? '' : '%' }}</strong></div>
        <div><span>预警预测点</span><strong>{{ session.metrics.alerts }}</strong></div>
      </div>
      <div ref="chartEl" class="replay-chart"></div>
      <p class="helper">横轴为生产时间。虚线画在预测目标时刻；只有实际值到达后才计入误差。未兑现 {{ session.metrics.pending }} 点，缺失或不可配对 {{ session.metrics.unavailable }} 点。预警表示预测偏离当前窗口基准，不能代替实际质量判定。</p>
      <el-collapse><el-collapse-item title="查看最近预警（最多 100 条）">
        <el-table :data="alerts" size="small" max-height="280" empty-text="暂无预警">
          <el-table-column prop="currentTime" label="预测发起时间" /><el-table-column prop="forecastTime" label="预测目标时间" />
          <el-table-column prop="predictedValue" label="预测值" /><el-table-column prop="actualValue" label="到达后的实际值" />
          <el-table-column prop="baseline" label="窗口基准" /><el-table-column prop="alertBand" label="容差 ±" />
        </el-table>
      </el-collapse-item></el-collapse>
    </el-card>
    <el-empty v-else description="暂无已打开的回放结果">
      <el-button v-if="history.length" type="primary" @click="selectSession((history.find(item => item.status === 'COMPLETED') ?? history[0]).id)">打开最近结果</el-button>
      <span v-else>请先检查批次数据，再开始第一次回放</span>
    </el-empty>

    <el-card shadow="never"><template #header><div class="section-head"><strong>3. 回放记录与效果追溯</strong><el-button link type="primary" @click="refreshHistory">刷新记录</el-button></div></template>
      <el-table :data="history" stripe empty-text="尚无回放记录">
        <el-table-column prop="createdAt" label="创建时间" min-width="170" />
        <el-table-column prop="processName" label="工序" width="115" />
        <el-table-column prop="batchNo" label="批次" min-width="180" />
        <el-table-column prop="modelVersion" label="模型版本" min-width="150" />
        <el-table-column label="时域" width="85"><template #default="{ row }">{{ row.horizonSeconds }} 秒</template></el-table-column>
        <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="statusTone(row.status)">{{ labels[row.status] }}</el-tag></template></el-table-column>
        <el-table-column label="MAE" width="100"><template #default="{ row }">{{ metric(row.metrics.mae) }}</template></el-table-column>
        <el-table-column label="操作" width="155"><template #default="{ row }"><el-button link type="primary" @click="selectSession(row.id)">查看</el-button><el-button link @click="download(row.id)">CSV</el-button></template></el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
.realtime-page { display: grid; gap: 20px; }
.replay-banner { display: flex; justify-content: space-between; align-items: flex-start; gap: 20px; padding: 28px; background: var(--panel-bg); border: 1px solid var(--line-color); border-radius: 20px; }
.replay-banner h2 { font-size: 20px; margin: 8px 0; color: var(--text-main); }
.replay-banner p,.helper { color: var(--text-secondary); line-height: 1.7; }
.replay-form { display: grid; grid-template-columns: 1.5fr 1fr auto; gap: 18px; }
.replay-form :deep(.el-select) { width: 100%; }
.actions,.session-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
.upload-button { display: inline-flex; align-items: center; border: 1px solid #7dd3fc; border-radius: 5px; padding: 7px 14px; color: #9aaac0; cursor: pointer; font-size: 14px; }
.upload-button input { display: none; }
.inspection { margin-top: 18px; }.section-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.session-meta { color: var(--text-secondary); margin-bottom: 20px; font-size: 13px; }
.metrics { display: grid; grid-template-columns: repeat(5,1fr); gap: 14px; margin: 18px 0; }
.metrics > div { border-radius: 12px; background: var(--panel-soft); padding: 16px; }.metrics span { color: #9aaac0; font-size: 13px; }.metrics strong { display: block; font-size: 25px; margin-top: 8px; color: var(--text-main); }
.replay-chart { height: 410px; width: 100%; }
@media(max-width:1100px) { .replay-form { grid-template-columns: 1fr; }.metrics { grid-template-columns: repeat(2,1fr); }.replay-banner { flex-direction: column; } }
</style>
