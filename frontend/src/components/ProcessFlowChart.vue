<script setup lang="ts">
/**
 * 文件名称：ProcessFlowChart
 * 文件说明：制丝工艺流程鱼骨图组件，负责以标准鱼骨图（因果图）形态呈现制丝工艺全流程，
 * 由主骨、交替分布于主骨上下的分支骨以及挂载在分支骨上的核心设备、质量指标条目构成，
 * 帮助业务人员在查看工序主数据前建立完整的工艺流程与质量控制点认知。
 * 主要职责：
 * 1. 按工艺顺序计算各工序分支骨的几何位置，交替分布于主骨上下两侧。
 * 2. 将每个工序的核心设备与质量指标以横向条目线挂载到对应分支骨上。
 * 3. 以 SVG 矢量方式绘制，保证任意缩放下线条与文字清晰，并支持横向滚动查看完整流程。
 * 开发者：czd
 */
import { computed } from 'vue'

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

/**
 * 鱼骨图几何参数。分支骨在主骨上下交替分布，同侧相邻分支间距为 2 倍 SLOT，
 * 该间距大于最长条目文字宽度，可保证同侧条目文字不会相互重叠。
 */
const SLOT = 170
const ROW_H = 18
const ROW_START = 32
const SLOPE = 0.5
const NAME_GAP = 32
const AX0 = 268
const HEAD_W = 132
const ITEM_FS = 11

/**
 * 估算文本渲染宽度，用于确定条目横线长度与名称衬底宽度。
 * 中日韩字符与全角标点按整字宽计算，其余字符按 0.55 字宽计算。
 */
function measure(text: string, fontSize = ITEM_FS): number {
  let width = 0
  for (const char of text) {
    width += /[⺀-鿿＀-￯]/.test(char) ? fontSize : fontSize * 0.55
  }
  return width
}

interface FishboneRow {
  text: string
  kind: 'equipment' | 'indicator'
  textX: number
  y: number
  lineX1: number
  lineX2: number
}

interface FishboneLabel {
  text: string
  kind: 'equipment' | 'indicator'
  x: number
  y: number
  width: number
}

interface FishboneBranch {
  code: string
  name: string
  x1: number
  y1: number
  x2: number
  y2: number
  nameX: number
  nameY: number
  nameW: number
  rows: FishboneRow[]
  labels: FishboneLabel[]
}

const layout = computed(() => {
  const branches: FishboneBranch[] = []
  let maxSpan = 0

  stages.forEach((stage) => {
    const itemCount = stage.equipment.length + stage.indicators.length
    const span = ROW_START + Math.max(itemCount - 1, 0) * ROW_H + NAME_GAP
    maxSpan = Math.max(maxSpan, span)
  })

  const halfHeight = maxSpan + 34
  const ySpine = halfHeight
  const height = halfHeight * 2

  stages.forEach((stage, index) => {
    const side = index % 2 === 0 ? -1 : 1
    const ax = AX0 + index * SLOT
    const items = [
      ...stage.equipment.map((text) => ({ text, kind: 'equipment' as const })),
      ...stage.indicators.map((text) => ({ text, kind: 'indicator' as const })),
    ]

    // 上侧分支自外向内排列，下侧分支自内向外排列，保证条目始终按数组顺序自上而下阅读。
    const distanceOf = (displayIndex: number) =>
      ROW_START + (side === -1 ? items.length - 1 - displayIndex : displayIndex) * ROW_H

    const rows: FishboneRow[] = items.map((item, displayIndex) => {
      const v = distanceOf(displayIndex)
      const attachX = ax + v * SLOPE
      const textWidth = measure(item.text)
      return {
        text: item.text,
        kind: item.kind,
        textX: attachX - 8,
        y: ySpine + side * v,
        lineX1: attachX - textWidth - 16,
        lineX2: attachX - 2,
      }
    })

    const labels: FishboneLabel[] = []
    const groups: Array<{ kind: 'equipment' | 'indicator'; from: number; count: number }> = [
      { kind: 'equipment', from: 0, count: stage.equipment.length },
      { kind: 'indicator', from: stage.equipment.length, count: stage.indicators.length },
    ]

    groups.forEach((group) => {
      if (!group.count) {
        return
      }
      const middleDisplayIndex = group.from + (group.count - 1) / 2
      const v = ROW_START + (side === -1 ? items.length - 1 - middleDisplayIndex : middleDisplayIndex) * ROW_H
      const text = group.kind === 'equipment' ? '核心设备' : '质量指标'
      labels.push({
        text,
        kind: group.kind,
        x: ax + v * SLOPE + 8,
        y: ySpine + side * v,
        width: measure(text, 10.5) + 12,
      })
    })

    const vTip = ROW_START + Math.max(items.length - 1, 0) * ROW_H + NAME_GAP
    const tipX = ax + vTip * SLOPE
    const tipY = ySpine + side * vTip

    branches.push({
      code: stage.code,
      name: stage.name,
      x1: ax,
      y1: ySpine,
      x2: tipX,
      y2: tipY,
      nameX: tipX,
      nameY: tipY + (side === -1 ? -12 : 20),
      nameW: measure(stage.name, 13.5) + 18,
      rows,
      labels,
    })
  })

  const lastBranch = branches[branches.length - 1]
  const headX = Math.max(lastBranch.x2, lastBranch.x1) + 66
  const width = headX + HEAD_W + 28

  return { width, height, ySpine, headX, branches }
})
</script>

<template>
  <div class="fishbone">
    <p class="fishbone-hint">
      按制丝工艺顺序展示 {{ stages.length }} 个工序节点及其核心设备与质量指标，可横向滚动查看完整流程。
    </p>

    <div class="fishbone-scroller">
      <svg
        :width="layout.width"
        :height="layout.height"
        :viewBox="`0 0 ${layout.width} ${layout.height}`"
        class="fishbone-svg"
        role="img"
        aria-label="制丝工艺流程鱼骨图"
      >
        <defs>
          <linearGradient id="fishboneHead" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#78b0ee" />
            <stop offset="100%" stop-color="#4a90e2" />
          </linearGradient>
        </defs>

        <!-- 主骨 -->
        <line
          :x1="20"
          :y1="layout.ySpine"
          :x2="layout.headX"
          :y2="layout.ySpine"
          class="spine"
        />
        <path
          :d="`M${layout.headX - 13} ${layout.ySpine - 7} L${layout.headX} ${layout.ySpine} L${layout.headX - 13} ${layout.ySpine + 7} Z`"
          class="spine-arrow"
        />

        <!-- 鱼头：工艺流程结果 -->
        <rect
          :x="layout.headX + 6"
          :y="layout.ySpine - 26"
          :width="HEAD_W"
          :height="52"
          rx="12"
          class="head-box"
        />
        <text
          :x="layout.headX + 6 + HEAD_W / 2"
          :y="layout.ySpine + 6"
          class="head-text"
          text-anchor="middle"
        >
          制丝工艺流程
        </text>

        <!-- 分支骨 -->
        <g v-for="branch in layout.branches" :key="branch.code">
          <line :x1="branch.x1" :y1="branch.y1" :x2="branch.x2" :y2="branch.y2" class="bone" />

          <g v-for="row in branch.rows" :key="row.text">
            <line
              :x1="row.lineX1"
              :y1="row.y"
              :x2="row.lineX2"
              :y2="row.y"
              class="row-line"
              :class="row.kind === 'indicator' ? 'row-line-indicator' : 'row-line-equipment'"
            />
            <text
              :x="row.textX"
              :y="row.y - 4"
              text-anchor="end"
              class="row-text"
              :class="row.kind === 'indicator' ? 'row-text-indicator' : 'row-text-equipment'"
            >
              {{ row.text }}
            </text>
          </g>

          <g v-for="label in branch.labels" :key="`${branch.code}-${label.text}`">
            <rect
              :x="label.x"
              :y="label.y - 9"
              :width="label.width"
              :height="17"
              rx="8"
              class="label-box"
              :class="label.kind === 'indicator' ? 'label-box-indicator' : 'label-box-equipment'"
            />
            <text
              :x="label.x + label.width / 2"
              :y="label.y + 3.5"
              text-anchor="middle"
              class="label-text"
              :class="label.kind === 'indicator' ? 'label-text-indicator' : 'label-text-equipment'"
            >
              {{ label.text }}
            </text>
          </g>

          <rect
            :x="branch.nameX - branch.nameW / 2"
            :y="branch.nameY - 14"
            :width="branch.nameW"
            :height="21"
            rx="7"
            class="name-box"
          />
          <text :x="branch.nameX" :y="branch.nameY" text-anchor="middle" class="name-text">
            {{ branch.name }}
          </text>
        </g>
      </svg>
    </div>
  </div>
</template>

<style scoped>
.fishbone {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.fishbone-hint {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
}

.fishbone-scroller {
  overflow-x: auto;
  padding-bottom: 8px;
}

.fishbone-svg {
  display: block;
}

.spine {
  stroke: #4a6f99;
  stroke-width: 2.2;
}

.spine-arrow {
  fill: #4a6f99;
}

.head-box {
  fill: url(#fishboneHead);
  stroke: #4a90e2;
}

.head-text {
  fill: #ffffff;
  font-size: 16px;
  font-weight: 700;
}

.bone {
  stroke: #7ba0c6;
  stroke-width: 1.5;
}

.row-line {
  stroke-width: 1;
}

.row-line-equipment {
  stroke: #b6cde5;
}

.row-line-indicator {
  stroke: #b2d9c6;
}

.row-text {
  font-size: 11px;
}

.row-text-equipment {
  fill: #4c6b8e;
}

.row-text-indicator {
  fill: #2f5f4a;
}

.label-box {
  stroke-width: 1;
}

.label-box-equipment {
  fill: #eaf3ff;
  stroke: #bcd8f6;
}

.label-box-indicator {
  fill: #e6f6ef;
  stroke: #b7e0cd;
}

.label-text {
  font-size: 10.5px;
  font-weight: 600;
}

.label-text-equipment {
  fill: #3f7fc4;
}

.label-text-indicator {
  fill: #2f7a5b;
}

.name-box {
  fill: #ffffff;
  stroke: #cddff0;
  stroke-width: 1;
}

.name-text {
  font-size: 13.5px;
  font-weight: 700;
  fill: #1f365c;
}
</style>
