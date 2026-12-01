import { createRouter, createWebHistory } from 'vue-router'
import LayoutView from '@/views/layout/LayoutView.vue'
import OverviewView from '@/views/overview/OverviewView.vue'
import ProcessView from '@/views/process/ProcessView.vue'
import LinkageView from '@/views/linkage/LinkageView.vue'
import QualityView from '@/views/quality/QualityView.vue'
import GovernanceView from '@/views/governance/GovernanceView.vue'
import MasterView from '@/views/master/MasterView.vue'
import ForecastView from '@/views/forecast/ForecastView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      component: LayoutView,
      children: [
        { path: '', name: 'overview', component: OverviewView, meta: { title: '制丝总览看板', description: '全链路工序、批次规模、关键水分指标、季节分层与车间环境概览。' } },
        { path: 'process', name: 'process', component: ProcessView, meta: { title: '工序过程分析', description: '按工序、牌号、批次查看测点稳态统计、单批次时序趋势与多批次对比。' } },
        { path: 'linkage', name: 'linkage', component: LinkageView, meta: { title: '水分链路追溯', description: '同批次跨工序水分曲线串联，并与成品烟支水分对照（风选出口口径优先）。' } },
        { path: 'quality', name: 'quality', component: QualityView, meta: { title: '质量指标分析', description: '按牌号、季节、批次统计均值、波动、缺失率与达标率。' } },
        { path: 'governance', name: 'governance', component: GovernanceView, meta: { title: '数据治理台账', description: '测点清单、稳态与缺失占比、修正值台账、环境覆盖与脏批次号标记。' } },
        { path: 'master', name: 'master', component: MasterView, meta: { title: '基础数据字典', description: '工序、牌号、测点与水分仪修正值主数据查询。' } },
        { path: 'forecast', name: 'forecast', component: ForecastView, meta: { title: '水分预测模型', description: '本期预留入口，时序预测模型后续接入。' } },
      ],
    },
  ],
})

export default router
