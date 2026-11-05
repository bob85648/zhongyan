import type { InterstageLink } from './processTopology'

export interface InterstageDataOption {
  id: string
  label: string
}

export interface InterstageDataGroup {
  title: string
  purpose: string
  options: InterstageDataOption[]
}

export function dataGroupsForLink(link: InterstageLink): InterstageDataGroup[] {
  return [
    {
      title: '上游出口', purpose: '预测输入候选',
      options: [
        { id: 'upstream-temperature', label: '物料温度' },
        { id: 'upstream-moisture', label: '物料含水率' },
      ],
    },
    {
      title: '沿途环境', purpose: '预测输入候选',
      options: [
        { id: 'ambient-temperature', label: '近物料空气温度' },
        { id: 'ambient-humidity', label: '相对湿度' },
      ],
    },
    {
      title: '流转对齐', purpose: '用于对应同一批物料',
      options: [
        { id: 'batch-timestamp', label: '批次与时间戳' },
        { id: 'transfer-duration', label: '实际输送或停留时间' },
      ],
    },
    {
      title: '下游入口', purpose: '预测目标及实测校验',
      options: [
        { id: 'downstream-temperature', label: '物料温度' },
        { id: 'downstream-moisture', label: '物料含水率' },
      ],
    },
    {
      title: '本段补充', purpose: '按衔接方式选择',
      options: link.extraData.map((label, index) => ({ id: `extra-${index}`, label })),
    },
  ]
}
