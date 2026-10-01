/**
 * 文件名称：router
 * 文件说明：前端路由入口文件，负责组织数据看板、批次分析、质量分析、数据导入、
 * 数据治理、模型管理和工艺流程等业务页面。
 * 主要职责：
 * 1. 定义系统路由结构。
 * 2. 配置页面标题与描述元信息。
 * 3. 为布局导航提供统一的页面入口。
 * 开发者：czd
 */
import { createRouter, createWebHistory } from 'vue-router'
const BatchAnalysisView = () => import('@/views/batches/BatchAnalysisView.vue')
const DataGovernanceView = () => import('@/views/governance/DataGovernanceView.vue')
const ForecastAnalysisView = () => import('@/views/forecast/ForecastAnalysisView.vue')
const HomeView = () => import('@/views/home/HomeView.vue')
const ImportView = () => import('@/views/imports/ImportView.vue')
const InterstageControlView = () => import('@/views/interstage/InterstageControlView.vue')
import LayoutView from '@/views/layout/LayoutView.vue'
const ModelManagementView = () => import('@/views/models/ModelManagementView.vue')
const RealtimePredictionView = () => import('@/views/forecast/RealtimePredictionView.vue')
const ProcessManagementView = () => import('@/views/processes/ProcessManagementView.vue')
const QualityAnalysisView = () => import('@/views/quality/QualityAnalysisView.vue')

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      component: LayoutView,
      children: [
        {
          path: 'realtime', name: 'realtime', component: RealtimePredictionView,
          meta: { title: '实时预测', description: '使用真实历史批次回放，观察模型滚动预测与实际到达后的效果。' },
        },
        {
          path: '',
          name: 'home',
          component: HomeView,
          meta: {
            title: '数据看板',
            description: '查看正式库数据概览、批次趋势与多批次对比结果。',
          },
        },
        {
          path: 'batches',
          name: 'batches',
          component: BatchAnalysisView,
          meta: {
            title: '批次分析',
            description: '按工序、批次和变量查看正式库的单批次趋势分析与异常点明细。',
          },
        },
        {
          path: 'quality',
          name: 'quality',
          component: QualityAnalysisView,
          meta: {
            title: '质量分析',
            description: '从质量等级维度分析不同批次的均值、波动、缺失率与异常率表现。',
          },
        },
        {
          path: 'forecast',
          name: 'forecast',
          component: ForecastAnalysisView,
          meta: {
            title: '预测分析',
            description: '查看时序模型对出口含水率的提前预测结果，以预测偏差辅助过程异常预警。',
          },
        },
        {
          path: 'interstage-control',
          name: 'interstage-control',
          component: InterstageControlView,
          meta: {
            title: '工序间预测控制',
            description: '查看各工序衔接段的数据需求、预测目标与待确认的控制量。',
          },
        },
        {
          path: 'model-management',
          name: 'model-management',
          component: ModelManagementView,
          meta: {
            title: '模型管理',
            description: '查看模型版本、执行训练并下载模型文件。',
          },
        },
        {
          path: 'imports',
          name: 'imports',
          component: ImportView,
          meta: {
            title: '数据导入',
            description: '上传原始批次宽表 Excel，写入正式分析库并生成批次统计结果。',
          },
        },
        {
          path: 'data-governance',
          name: 'data-governance',
          component: DataGovernanceView,
          meta: {
            title: '数据治理',
            description: '基于正式库实时盘点数据资产、完整性得分与导入任务健康度。',
          },
        },
        {
          path: 'process-management',
          name: 'process-management',
          component: ProcessManagementView,
          meta: {
            title: '工艺流程',
            description: '查看当前纳入正式库分析范围的工序主数据、数据规模与采集覆盖情况。',
          },
        },
      ],
    },
  ],
})

export default router
