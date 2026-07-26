<script setup lang="ts">
/**
 * 文件名称：ProcessFlowChart
 * 文件说明：制丝工艺流程总览组件，负责将制丝工艺鱼骨图信息转化为网页端可读的横向流程卡片，
 * 按工艺顺序依次展示各工序节点的核心设备与质量指标，帮助业务人员在查看工序主数据前建立整体工艺认知。
 * 主要职责：
 * 1. 以横向流程卡片链的形式呈现制丝工艺全流程节点顺序。
 * 2. 每个节点展示该工序的核心设备清单与质量指标清单。
 * 3. 在小屏场景下支持横向滚动，保证工艺信息不因布局压缩而丢失。
 * 开发者：czd
 */
interface ProcessFlowStage {
  code: string
  name: string
  equipment: string[]
  indicators: string[]
}

const stages: ProcessFlowStage[] = [
  {
    code: '01',
    name: '备料',
    equipment: ['BL405101 备料输送机'],
    indicators: [],
  },
  {
    code: '02',
    name: '分片',
    equipment: ['QP405102 分片机'],
    indicators: ['切片厚度(mm)：1.60±0.15'],
  },
  {
    code: '03',
    name: '松散回潮',
    equipment: ['HC405105 松散回潮机'],
    indicators: ['出口烟片含水率(%)：16.50±1.50', '出口烟片温度(℃)：68.00±5.00'],
  },
  {
    code: '04',
    name: '烟片除杂',
    equipment: ['MS405106 除麻筛除块机', 'CZ405107 振筛'],
    indicators: ['烟片剔除率(%)：≥90.0', '烟片纯净率(%)：≥99.0'],
  },
  {
    code: '05',
    name: '烟片预混',
    equipment: ['YH405108 预混柜'],
    indicators: [],
  },
  {
    code: '06',
    name: '烟片加料',
    equipment: ['WJ405109 定量喂料机', 'SF405110 筛分机', 'JL405111 加料机'],
    indicators: [
      '加料后烟片重量偏差(%)：±1.0',
      '出口烟片含水率(%)：19.00±1.00',
      '出口烟片温度(℃)：45.00±5.00',
      '加料精度(%)：≤1.00',
      '防腐剂精度(%)：≤2.00',
    ],
  },
  {
    code: '07',
    name: '配叶贮叶',
    equipment: ['CY405112 贮叶柜'],
    indicators: [],
  },
  {
    code: '08',
    name: '切叶丝',
    equipment: ['WJ405201 定量喂料机', 'SF405202 筛分机', 'QS405203 切丝机'],
    indicators: ['烟丝宽度(mm)：1.1±0.1'],
  },
  {
    code: '09',
    name: '叶丝增温增湿',
    equipment: ['WJ405204 定量喂料机', 'HT405205 增温增湿机'],
    indicators: ['HT 入口烟丝含水率(%)：18.20±0.30', '出口烟丝温度(℃)：78.00±3.00'],
  },
  {
    code: '10',
    name: '叶丝干燥',
    equipment: ['HS405206 烘丝机'],
    indicators: ['出口烟丝含水率(%)：13.00±0.50', '出口烟丝温度(℃)：63.00±5.00'],
  },
  {
    code: '11',
    name: '叶丝风选',
    equipment: ['FX405207 一级风选机', 'FX405208 二级风选机'],
    indicators: ['梗中含丝率(%)：<15.0', '二次柔性风选剔除梗(kg/1000kg 叶丝)：≥12.0'],
  },
  {
    code: '12',
    name: '烟丝掺配',
    equipment: ['WJ405301 膨丝掺配喂料机', 'WJ405302 回丝掺配喂料机', 'WJ405303 梗丝掺配喂料机'],
    indicators: [
      '梗丝含水率(%)：12.50±0.50',
      '膨胀烟丝含水率(%)：11.80~13.40',
      '回丝含水率(%)：12.50±1.00',
    ],
  },
  {
    code: '13',
    name: '烟丝加香',
    equipment: ['WJ405305 定量喂料机', 'JX405307 加香机', 'SF405306 筛分机'],
    indicators: [
      '整丝率(%)：≥80.0',
      '碎丝率(%)：≤3.00',
      '填充值(cm³/g)：≥3.8',
      '加香后含水率(%)：12.60±0.50',
      '加香精度(%)：≤0.50',
    ],
  },
  {
    code: '14',
    name: '配丝贮丝',
    equipment: ['CS405308 贮丝柜'],
    indicators: ['出柜烟丝含水率(%)：12.50±0.50'],
  },
]
</script>

<template>
  <div class="process-flow">
    <p class="flow-hint">按制丝工艺顺序展示 {{ stages.length }} 个工序节点，可横向滚动查看完整流程。</p>

    <div class="flow-scroller">
      <div class="flow-track">
        <template v-for="(stage, index) in stages" :key="stage.code">
          <div class="flow-node">
            <div class="node-head">
              <span class="node-badge">{{ stage.code }}</span>
              <span class="node-name">{{ stage.name }}</span>
            </div>

            <div class="node-section">
              <span class="section-label">核心设备</span>
              <ul class="section-list">
                <li v-for="item in stage.equipment" :key="item">{{ item }}</li>
              </ul>
            </div>

            <div v-if="stage.indicators.length" class="node-section">
              <span class="section-label indicator-label">质量指标</span>
              <ul class="section-list indicator-list">
                <li v-for="item in stage.indicators" :key="item">{{ item }}</li>
              </ul>
            </div>
          </div>

          <div v-if="index < stages.length - 1" class="flow-arrow" aria-hidden="true">
            <svg width="26" height="12" viewBox="0 0 26 12">
              <path d="M0 6 H20 M15 1 L21 6 L15 11" fill="none" stroke="#8fb4dc" stroke-width="1.8" />
            </svg>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.process-flow {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.flow-hint {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
}

.flow-scroller {
  overflow-x: auto;
  padding-bottom: 8px;
}

.flow-track {
  display: flex;
  align-items: stretch;
  gap: 2px;
  min-width: max-content;
}

.flow-node {
  width: 212px;
  flex: 0 0 auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border-radius: 16px;
  background: var(--panel-soft);
  border: 1px solid var(--line-color);
}

.node-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.node-badge {
  width: 28px;
  height: 28px;
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: linear-gradient(180deg, #78b0ee 0%, #4a90e2 100%);
  color: #ffffff;
  font-size: 12px;
  font-weight: 700;
}

.node-name {
  font-size: 16px;
  font-weight: 700;
  color: var(--text-main);
  line-height: 1.3;
}

.node-section {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.section-label {
  display: inline-block;
  width: fit-content;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11px;
  color: var(--primary-color);
  background: var(--primary-soft);
}

.indicator-label {
  color: #2f7a5b;
  background: #e6f6ef;
}

.section-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.section-list li {
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--text-secondary);
}

.indicator-list li {
  color: #3d5c82;
}

.flow-arrow {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  padding: 0 3px;
}

@media (max-width: 900px) {
  .flow-node {
    width: 186px;
  }
}
</style>
