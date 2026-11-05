<script setup lang="ts">
import { statusTone } from '@/domain/statusTone'
/**
 * 文件说明：ImportView
 * 文件业务说明：导入任务页面，负责选择工序、上传历史 Excel 文件并展示导入任务结果，
 *          用于打通多工序历史数据导入与正式分析入库的业务闭环。
 * 业务职责：
 * 1. 加载可选工序与导入任务列表。
 * 2. 支持选择工序并上传真实 Excel 文件。
 * 3. 展示导入结果、任务状态和结果说明。
 * 开发者：czd
 */
import { ElMessage } from 'element-plus'
import { computed, onMounted, ref } from 'vue'
import { getProcesses, type ProcessOption } from '@/api/demo'
import { getImportTasks, uploadImport, type ImportTask } from '@/api/imports'

const processes = ref<ProcessOption[]>([])
const tasks = ref<ImportTask[]>([])
const selectedFile = ref<File | null>(null)
const uploading = ref(false)
const uploadResult = ref('')

const canSubmit = computed(() => Boolean(selectedFile.value) && !uploading.value)

async function loadInitialData() {
  try {
    const [processResponse, taskResponse] = await Promise.all([
      getProcesses(),
      getImportTasks(),
    ])
    processes.value = processResponse.data ?? []
    tasks.value = taskResponse.data ?? []
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '导入页面数据加载失败，请检查后端服务')
  }
}

function onFileChange(event: Event) {
  const target = event.target as HTMLInputElement
  selectedFile.value = target.files?.[0] ?? null
}

async function submitUpload() {
  if (!selectedFile.value) {
    ElMessage.warning('请先选择 Excel 文件')
    return
  }

  try {
    uploading.value = true
    const response = await uploadImport(selectedFile.value)
    const result = response.data
    const head = `【${result.processName}】批次 ${result.generatedBatchCode || '--'}`
    // 后端全部数据点失败时任务状态为"失败"但接口正常返回，必须按状态区分提示
    if (result.status === '失败') {
      uploadResult.value = `${head} 导入失败：${result.message}`
      ElMessage.error(result.message || '导入失败，没有任何数据点入库')
    } else if (result.status === '部分成功') {
      uploadResult.value = `${head} 部分导入：${result.message}；${result.mlMessage ?? ''}`
      ElMessage.warning(result.message)
    } else {
      uploadResult.value = `${head} 分析库入库完成；${result.mlMessage ?? ''}`
      ElMessage.success(`${head} 已同时进入分析库与训练数据区`)
    }
    selectedFile.value = null
    await loadInitialData()
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '导入失败，请检查文件内容或后端日志')
  } finally {
    uploading.value = false
  }
}

onMounted(() => {
  void loadInitialData()
})
</script>

<template>
  <div class="import-grid">
    <section class="upload-grid">
      <el-card shadow="hover">
        <template #header>历史文件导入</template>
        <div class="upload-form">
          <el-alert
            type="info"
            :closable="false"
            show-icon
            title="工序自动识别：系统按文件表头的目标测点判断所属工序，无需手动选择"
          />
          <label class="file-picker">
            <span>{{ selectedFile?.name ?? '请选择 xlsx / xls 原始批次宽表文件' }}</span>
            <input type="file" accept=".xlsx,.xls" @change="onFileChange" />
          </label>
          <el-button type="primary" :loading="uploading" :disabled="!canSubmit" @click="submitUpload">
            上传（分析库 + 训练数据区一次到账）
          </el-button>
        </div>
      </el-card>

      <el-card shadow="hover">
        <template #header>当前说明</template>
        <ul class="tip-list">
          <li>
            当前已配置{{ processes.length ? processes.map((p) => p.processName).join('、') : '——' }}
            {{ processes.length ? `等 ${processes.length} 个工序` : '' }}，按文件表头自动识别归属。
          </li>
          <li>一次上传同时完成：正式分析库入库 + 批次统计 + 模型训练数据区归档 + 清洗预测。</li>
          <li>导入后可在分析概览/批次分析/质量分析查看统计，在预测分析页查看预测与预警。</li>
          <li v-if="uploadResult">{{ uploadResult }}</li>
        </ul>
      </el-card>
    </section>

    <el-card shadow="hover">
      <template #header>导入任务列表</template>
      <el-table :data="tasks" stripe>
        <el-table-column prop="id" label="任务ID" width="90" />
        <el-table-column prop="processName" label="工序" min-width="140" />
        <el-table-column prop="fileName" label="文件名" min-width="200" />
        <el-table-column prop="generatedBatchCode" label="生成批次" min-width="180" />
        <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="statusTone(row.status)">{{ row.status }}</el-tag></template></el-table-column>
        <el-table-column prop="successRows" label="成功行数" width="110" />
        <el-table-column prop="failedRows" label="失败行数" width="110" />
        <el-table-column prop="createdAt" label="创建时间" min-width="170" />
        <el-table-column prop="message" label="说明" min-width="260" />
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
.import-grid {
  display: grid;
  gap: 20px;
}

.upload-grid {
  display: grid;
  grid-template-columns: minmax(0,1.2fr) minmax(0,1fr);
  gap: 20px;
}

.upload-form {
  display: grid;
  gap: 16px;
}

.file-picker {
  display: block;
  padding: 16px;
  border: 1px dashed #7dd3fc;
  border-radius: 14px;
  background: #162033;
  color: var(--text-main);
  cursor: pointer;
}

.file-picker input {
  display: none;
}

.tip-list {
  margin: 0;
  padding-left: 18px;
  line-height: 1.9;
  color: var(--text-secondary);
}

@media (max-width: 1100px) {
  .upload-grid {
    grid-template-columns: 1fr;
  }
}
</style>
