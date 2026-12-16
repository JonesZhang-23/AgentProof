<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue';
import { use, init, type ECharts } from 'echarts/core';
import { LineChart, PieChart } from 'echarts/charts';
import { TooltipComponent, GridComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
use([LineChart, PieChart, TooltipComponent, GridComponent, CanvasRenderer]);
const props = defineProps<{ option: Record<string, unknown> }>();
const host = ref<HTMLDivElement>();
let chart: ECharts | undefined;
const observer = new ResizeObserver(() => chart?.resize());
onMounted(() => {
  chart = init(host.value!);
  observer.observe(host.value!);
  chart.setOption(props.option);
});
watch(
  () => props.option,
  (option) => chart?.setOption(option, true),
);
onBeforeUnmount(() => {
  observer.disconnect();
  chart?.dispose();
});
</script>
<template><div ref="host" class="chart"></div></template>
