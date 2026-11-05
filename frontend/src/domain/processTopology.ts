/** 制丝鱼骨图与工序间页面共用的暂定工艺顺序；实际物流待现场确认。 */
export interface ProcessFlowStage {
  code: string
  name: string
  equipment: string[]
  indicators: string[]
  /** 原始鱼骨图中的列、上下位置及条目阅读顺序；独立于实际物流顺序。 */
  diagram: { column: number; side: 'above' | 'below'; firstGroup: 'equipment' | 'indicator' }
}

export const processStages: ProcessFlowStage[] = [
  {
    code: '01',
    name: '备料',
    diagram: { column: 0, side: 'above', firstGroup: 'equipment' },
    equipment: ['BL405101 备料输送机'],
    indicators: [],
  },
  {
    code: '02',
    name: '分片',
    diagram: { column: 0, side: 'below', firstGroup: 'indicator' },
    equipment: ['QP405102 分片机'],
    indicators: ['切片厚度(mm)：1.60±0.15'],
  },
  {
    code: '03',
    name: '松散回潮',
    diagram: { column: 1, side: 'below', firstGroup: 'equipment' },
    equipment: ['HC405105 松散回潮机'],
    indicators: ['出口烟片含水率(%)：16.50±1.50', '出口烟片温度(℃)：68.00±5.00'],
  },
  {
    code: '04',
    name: '烟片除杂',
    diagram: { column: 1, side: 'above', firstGroup: 'equipment' },
    equipment: ['MS405106 除麻筛除块机', 'CZ405107 振筛'],
    indicators: ['烟片剔除率(%)：≥90.0', '烟片纯净率(%)：≥99.0'],
  },
  {
    code: '05',
    name: '烟片预混',
    diagram: { column: 2, side: 'below', firstGroup: 'equipment' },
    equipment: ['YH405108 预混柜'],
    indicators: [],
  },
  {
    code: '06',
    name: '烟片加料',
    diagram: { column: 2, side: 'above', firstGroup: 'equipment' },
    equipment: ['WJ405109 定量喂料机', 'SF405110 筛分机', 'JL405111 加料机'],
    indicators: [
      '加料后烟片重量偏差(%)：±1.0%',
      '出口烟片含水率(%)：19.00±1.00',
      '出口烟片温度(℃)：45.00±5.00',
      '加料精度(%)：≤1.00',
      '防腐剂精度(%)：≤2.00',
    ],
  },
  {
    code: '07',
    name: '配叶贮叶',
    diagram: { column: 3, side: 'below', firstGroup: 'equipment' },
    equipment: ['CY405112 贮叶柜'],
    indicators: [],
  },
  {
    code: '08',
    name: '切叶丝',
    diagram: { column: 3, side: 'above', firstGroup: 'equipment' },
    equipment: ['WJ405201 定量喂料机', 'SF405202 筛分机', 'QS405203 切丝机'],
    indicators: ['烟丝宽度(mm)：1.1±0.1'],
  },
  {
    code: '09',
    name: '叶丝增温增湿',
    diagram: { column: 4, side: 'below', firstGroup: 'indicator' },
    equipment: ['WJ405204 定量喂料机', 'HT405205 增温增湿机'],
    indicators: ['HT 入口烟丝含水率(%)：18.20±0.30', '出口烟丝温度(℃)：78.00±3.00'],
  },
  {
    code: '10',
    name: '叶丝干燥',
    diagram: { column: 4, side: 'above', firstGroup: 'equipment' },
    equipment: ['HS405206 烘丝机'],
    indicators: ['出口烟丝含水率(%)：13.00±0.50', '出口烟丝温度(℃)：63.00±5.00'],
  },
  {
    code: '11',
    name: '叶丝风选',
    diagram: { column: 5, side: 'below', firstGroup: 'indicator' },
    equipment: ['FX405207 一级风选机', 'FX405208 二级风选机'],
    indicators: ['梗中含丝率(%)：<15.0', '二次柔性风选剔梗量(kg/1000kg 叶丝)：≥12.0'],
  },
  {
    code: '12',
    name: '烟丝掺配',
    diagram: { column: 5, side: 'above', firstGroup: 'equipment' },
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
    diagram: { column: 6, side: 'below', firstGroup: 'indicator' },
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
    diagram: { column: 6, side: 'above', firstGroup: 'equipment' },
    equipment: ['CS405308 贮丝柜'],
    indicators: ['出柜烟丝含水率(%)：12.50±0.50'],
  },
]

export interface InterstageLink {
  id: string
  from: ProcessFlowStage
  to: ProcessFlowStage
  kind: string
  focus: string
  extraData: string[]
  candidateControls: string[]
}

const linkDetails: Record<string, Pick<InterstageLink, 'kind' | 'focus' | 'extraData' | 'candidateControls'>> = {
  '01-02': {
    kind: '备料输送', focus: '确认来料拆包后至分片入口的暴露和等待。',
    extraData: ['来料批次、初始温度与水分', '拆包时间、待料时间'],
    candidateControls: ['备料等待时长', '库区温湿度'],
  },
  '02-03': {
    kind: '输送', focus: '判断分片后至回潮入口的物料状态变化。',
    extraData: ['传送距离、带速与料层厚度', '停机积料时长'],
    candidateControls: ['输送节拍', '局部送排风'],
  },
  '03-04': {
    kind: '热物料输送', focus: '关注回潮后热烟片的降温与水分变化。',
    extraData: ['沿途风速与开放段位置', '热烟片暴露和等待时间'],
    candidateControls: ['输送时间', '局部送排风'],
  },
  '04-05': {
    kind: '进柜', focus: '区分除杂后输送变化与预混柜内变化。',
    extraData: ['进柜时刻、柜位与装料量', '柜区温湿度'],
    candidateControls: ['进柜节奏', '柜区温湿度'],
  },
  '05-06': {
    kind: '出柜', focus: '记录预混停留后进入加料机的物料状态。',
    extraData: ['预混柜进出时间与出料顺序', '加料入口流量'],
    candidateControls: ['出柜节奏', '柜区温湿度'],
  },
  '06-07': {
    kind: '进柜', focus: '分开加料造成的变化与入贮叶柜前的传送变化。',
    extraData: ['料液施加量与温度', '进柜时刻、装料量'],
    candidateControls: ['进柜节奏', '柜区温湿度'],
  },
  '07-08': {
    kind: '出柜', focus: '按同批物料的实际停留时间预测切丝入口状态。',
    extraData: ['贮叶柜停留时间与出料顺序', '切丝前等待时间'],
    candidateControls: ['贮柜停留时间', '出柜节奏'],
  },
  '08-09': {
    kind: '叶丝输送', focus: '观察切后叶丝至增温增湿入口的短时失水。',
    extraData: ['切丝宽度、碎丝比例与料层', 'HT 入口等待时间'],
    candidateControls: ['输送节拍', '局部送排风'],
  },
  '09-10': {
    kind: '热湿叶丝输送', focus: '预测热湿叶丝到达烘丝机时的温度和水分。',
    extraData: ['HT 蒸汽与加水量', 'HT 出口至烘丝入口的暴露时间'],
    candidateControls: ['输送时间', '上游 HT 工艺设定'],
  },
  '10-11': {
    kind: '风选', focus: '区分烘丝出口冷却与风选气流造成的变化。',
    extraData: ['风选风温、风量与风速', '烘丝出口至风选入口等待时间'],
    candidateControls: ['风选风量与风温', '输送节拍'],
  },
  '11-12': {
    kind: '多支路掺配', focus: '把主叶丝和膨丝、回丝、梗丝分别计量后再计算混合状态。',
    extraData: ['各支路温度、水分与质量流量', '各支路汇合时间与掺配比例'],
    candidateControls: ['掺配比例', '各支路进料节奏'],
  },
  '12-13': {
    kind: '加香前输送', focus: '分开掺配后的输送变化与加香料液造成的变化。',
    extraData: ['加香入口等待时间', '料液温度与施加量'],
    candidateControls: ['输送节拍', '加香工艺设定'],
  },
  '13-14': {
    kind: '贮丝', focus: '记录加香后进柜、停留和出柜时的水分变化。',
    extraData: ['贮丝柜进出时间、柜位与装料量', '柜内或柜周温湿度'],
    candidateControls: ['贮丝停留时间', '柜区温湿度'],
  },
}

export const interstageLinks: InterstageLink[] = processStages.slice(0, -1).map((from, index) => {
  const to = processStages[index + 1]
  const id = `${from.code}-${to.code}`
  const detail = linkDetails[id] ?? {
    kind: '输送',
    focus: '实际物流与测点位置待现场确认。',
    extraData: [],
    candidateControls: [],
  }
  return { id, from, to, ...detail }
})

