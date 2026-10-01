import * as echarts from '@/charts/runtime'
import { onBeforeUnmount, watch, type Ref } from 'vue'

const axis = {
  axisLine: { lineStyle: { color: '#35455f' } }, axisTick: { lineStyle: { color: '#35455f' } },
  axisLabel: { color: '#9aaac0' }, nameTextStyle: { color: '#9aaac0' },
  splitLine: { lineStyle: { color: '#29364b' } },
}
echarts.registerTheme('industrial', {
  color: ['#38bdf8', '#a78bfa', '#4ade80', '#fbbf24', '#fb7185'], backgroundColor: 'transparent',
  textStyle: { color: '#bdcadd', fontFamily: 'Microsoft YaHei, sans-serif' },
  legend: { textStyle: { color: '#bdcadd' }, inactiveColor: '#596a83' },
  tooltip: { backgroundColor: '#1c293e', borderColor: '#35455f', textStyle: { color: '#e5edf7' } },
  categoryAxis: axis, valueAxis: axis, timeAxis: axis,
  dataZoom: { backgroundColor: '#111b2d', fillerColor: 'rgba(56,189,248,.12)', borderColor: '#35455f', textStyle: { color: '#9aaac0' }, dataBackground: { lineStyle: { color: '#596a83' }, areaStyle: { color: '#29364b' } }, selectedDataBackground: { lineStyle: { color: '#38bdf8' }, areaStyle: { color: '#123047' } } },
})
export function initChart(element: HTMLElement) { return echarts.init(element, 'industrial') }

/** Observe actual containers, including dialogs and sidebar transitions. */
export function useChartResize(elements: Ref<HTMLElement | undefined>[], charts: () => (echarts.ECharts | null | undefined)[]) {
  let frame = 0
  const observer = new ResizeObserver(() => {
    cancelAnimationFrame(frame)
    frame = requestAnimationFrame(() => charts().forEach(chart => {
      if (chart && !chart.isDisposed() && chart.getDom().clientWidth && chart.getDom().clientHeight) chart.resize()
    }))
  })
  const stop = watch(() => elements.map(element => element.value), values => {
    observer.disconnect()
    values.forEach(element => { if (element) observer.observe(element) })
  }, { flush: 'post', immediate: true })
  onBeforeUnmount(() => { stop(); observer.disconnect(); cancelAnimationFrame(frame) })
}
