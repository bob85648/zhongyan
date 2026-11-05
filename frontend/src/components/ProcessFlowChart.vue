<script setup lang="ts">
/**
 * 文件名称：ProcessFlowChart
 * 文件说明：制丝工艺流程鱼骨图组件，负责以标准鱼骨图（因果图）形态呈现制丝工艺全流程，
 * 由主骨、交替分布于主骨上下的分支骨以及挂载在分支骨上的核心设备、质量指标条目构成，
 * 帮助业务人员在查看工序主数据前建立完整的工艺流程与质量控制点认知。
 * 主要职责：
 * 1. 按原始工艺总图的分组与上下位置计算分支骨，不用数组奇偶推断位置。
 * 2. 将每个工序的核心设备与质量指标以横向条目线挂载到对应分支骨上。
 * 3. 以 SVG 矢量方式绘制，保证任意缩放下线条与文字清晰，并支持横向滚动查看完整流程。
 * 开发者：czd
 */
import { computed } from 'vue'

import { processStages as stages } from '@/domain/processTopology'

/**
 * 鱼骨图几何参数。原图的上下工序共用一列，分支向左展开。
 * 列间距留足条目文字空间，保证同侧相邻分支不会相互重叠。
 */
const SLOT = 340
const ROW_H = 18
const ROW_START = 32
const SLOPE = 0.5
const NAME_GAP = 32
const AX0 = 340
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

  stages.forEach((stage) => {
    const side = stage.diagram.side === 'above' ? -1 : 1
    const ax = AX0 + stage.diagram.column * SLOT
    const equipmentItems = stage.equipment.map((text) => ({ text, kind: 'equipment' as const }))
    const indicatorItems = stage.indicators.map((text) => ({ text, kind: 'indicator' as const }))
    const indicatorFirst = stage.diagram.firstGroup === 'indicator'
    const items = indicatorFirst
      ? [...indicatorItems, ...equipmentItems]
      : [...equipmentItems, ...indicatorItems]

    // 上侧分支自外向内排列，下侧分支自内向外排列，保证条目始终按数组顺序自上而下阅读。
    const distanceOf = (displayIndex: number) =>
      ROW_START + (side === -1 ? items.length - 1 - displayIndex : displayIndex) * ROW_H

    const rows: FishboneRow[] = items.map((item, displayIndex) => {
      const v = distanceOf(displayIndex)
      const attachX = ax - v * SLOPE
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
      { kind: 'equipment', from: indicatorFirst ? stage.indicators.length : 0, count: stage.equipment.length },
      { kind: 'indicator', from: indicatorFirst ? 0 : stage.equipment.length, count: stage.indicators.length },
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
        x: ax - v * SLOPE + 8,
        y: ySpine + side * v,
        width: measure(text, 10.5) + 12,
      })
    })

    const vTip = ROW_START + Math.max(items.length - 1, 0) * ROW_H + NAME_GAP
    const tipX = ax - vTip * SLOPE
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
      依据原始工艺总图展示 {{ stages.length }} 个工序节点及其核心设备与质量指标，可横向滚动查看完整流程。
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
            <stop offset="0%" stop-color="#7dd3fc" />
            <stop offset="100%" stop-color="#38bdf8" />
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
  stroke: #9aaac0;
  stroke-width: 2.2;
}

.spine-arrow {
  fill: #9aaac0;
}

.head-box {
  fill: url(#fishboneHead);
  stroke: #38bdf8;
}

.head-text {
  fill: #162033;
  font-size: 16px;
  font-weight: 700;
}

.bone {
  stroke: #7dd3fc;
  stroke-width: 1.5;
}

.row-line {
  stroke-width: 1;
}

.row-line-equipment {
  stroke: #7dd3fc;
}

.row-line-indicator {
  stroke: #163a2e;
}

.row-text {
  font-size: 11px;
}

.row-text-equipment {
  fill: #9aaac0;
}

.row-text-indicator {
  fill: #4ade80;
}

.label-box {
  stroke-width: 1;
}

.label-box-equipment {
  fill: #162033;
  stroke: #29364b;
}

.label-box-indicator {
  fill: #162033;
  stroke: #163a2e;
}

.label-text {
  font-size: 10.5px;
  font-weight: 600;
}

.label-text-equipment {
  fill: #9aaac0;
}

.label-text-indicator {
  fill: #4ade80;
}

.name-box {
  fill: #162033;
  stroke: #29364b;
  stroke-width: 1;
}

.name-text {
  font-size: 13.5px;
  font-weight: 700;
  fill: var(--text-main);
}
</style>
