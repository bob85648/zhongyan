import { onBeforeUnmount, onMounted, ref } from 'vue'
import * as echarts from 'echarts'

/** 轻量 ECharts 封装：容器回调 ref、setOption 与自适应缩放；支持条件渲染下懒初始化。 */
export function useChart() {
  const el = ref<HTMLDivElement | null>(null)
  let chart: echarts.ECharts | null = null

  const resize = () => chart?.resize()

  /** 模板回调 ref：`<div :ref="chart.setEl" />`。 */
  const setEl = (node: unknown) => {
    el.value = node as HTMLDivElement | null
  }

  function ensure() {
    if (!chart && el.value) {
      chart = echarts.init(el.value)
      window.addEventListener('resize', resize)
    }
  }

  const setOption = (option: echarts.EChartsOption) => {
    ensure()
    chart?.setOption(option, true)
  }

  onMounted(ensure)

  onBeforeUnmount(() => {
    window.removeEventListener('resize', resize)
    chart?.dispose()
    chart = null
  })

  return { el, setEl, setOption, resize, ensure }
}
