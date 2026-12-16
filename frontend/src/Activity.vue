<script setup lang="ts">
import { computed, ref, onBeforeUnmount, watch, defineAsyncComponent } from 'vue';
import {
  Activity,
  CircleCheck,
  Timer,
  Coins,
  ArrowRight,
  Search,
  Download,
  Pause,
  Play,
} from 'lucide-vue-next';
import { useConsole, short, date, color, json, type Row } from './api';
const Chart = defineAsyncComponent(() => import('./Chart.vue'));
const s = useConsole(),
  { t } = s;
const rows = ref<Row[]>([]),
  search = ref(''),
  tool = ref(''),
  status = ref(''),
  page = ref(0),
  period = ref(7),
  from = ref(''),
  to = ref('');
const list = computed(() => s.page === 'traces'),
  analytics = s.page === 'analytics',
  live = s.page === 'live';
const query = computed(() => {
  const q = new URLSearchParams({
    limit: list.value ? '51' : '500',
    offset: String(50 * page.value),
  });
  if (list.value) {
    if (status.value) q.set('status', status.value);
    if (tool.value) q.set('tool', tool.value);
    if (from.value) q.set('start', new Date(from.value).toISOString());
    if (to.value) q.set('end', new Date(to.value).toISOString());
  } else q.set('start', new Date(Date.now() - period.value * 86400000).toISOString());
  return q;
});
let controller: AbortController;
const paused = ref(false),
  state = ref('');
async function connect() {
  controller = new AbortController();
  const signal = controller.signal;
  while (!signal.aborted) {
    state.value = 'SSE';
    try {
      await s.stream('/stream', signal, (event) => {
        if (event.trace_id && !rows.value.some((r) => r.event_id === event.event_id)) {
          rows.value.unshift(event);
          rows.value.length = Math.min(300, rows.value.length);
        }
      });
    } catch (e) {
      if (signal.aborted) return;
      s.error(e);
    }
    if (!signal.aborted) {
      state.value = 'Retrying…';
      await new Promise((r) => setTimeout(r, 3000));
    }
  }
}
watch(
  paused,
  () => {
    if (paused.value) {
      controller.abort();
      state.value = 'Paused';
    } else connect();
  },
  { immediate: live },
);
onBeforeUnmount(() => controller?.abort());
watch(
  query,
  async (q, _, cleanup) => {
    if (live) return;
    const ac = new AbortController();
    cleanup(() => ac.abort());
    await s.run(async () => {
      rows.value = await s.request('/traces?' + q, 'GET', undefined, ac.signal);
    });
  },
  { immediate: true },
);
const visible = computed(() =>
  rows.value
    .slice(0, list.value ? 50 : 6)
    .filter((r) => (r.name + r.id).toLowerCase().includes(search.value.toLowerCase())),
);
const sum = (items: Row[], key: string) => items.reduce((v, r) => v + Number(r[key] || 0), 0);
const metrics = computed(() => {
  const n = rows.value.length,
    success = rows.value.filter((r) => r.status === 'completed').length;
  return [
    { icon: Activity, label: t('执行次数', 'Traces'), value: n, color: 'blue' },
    {
      icon: CircleCheck,
      label: t('成功率', 'Success rate'),
      value: n ? ((success * 100) / n).toFixed(1) + '%' : '—',
      color: 'green',
    },
    {
      icon: Timer,
      label: t('平均耗时', 'Avg. latency'),
      value: n ? Math.round(sum(rows.value, 'latency_ms') / n) + ' ms' : '—',
      color: 'yellow',
    },
    {
      icon: Coins,
      label: analytics ? t('总成本', 'Total cost') : 'Tokens',
      value: analytics
        ? '$' + sum(rows.value, 'cost').toFixed(5)
        : sum(rows.value, 'tokens').toLocaleString(),
      color: 'purple',
    },
  ];
});
const buckets = computed(() => {
  const count = period.value === 1 ? 24 : period.value,
    step = (period.value * 86400000) / count,
    now = Date.now();
  return Array.from({ length: count }, (_, i) => {
    const end = now - step * (count - i - 1),
      d = new Date(end);
    return {
      label: count === 24 ? d.getHours() + ':00' : d.getMonth() + 1 + '/' + d.getDate(),
      rows: rows.value.filter(
        (r) => Date.parse(r.created_at) <= end && Date.parse(r.created_at) > end - step,
      ),
    };
  });
});
const trend = computed(() => ({
  grid: { top: 24, right: 15, bottom: 28, left: 42 },
  tooltip: { trigger: 'axis', renderMode: 'richText' },
  xAxis: {
    type: 'category',
    boundaryGap: false,
    axisLabel: { color: '#8792a5' },
    axisTick: { show: false },
    axisLine: { show: false },
    data: buckets.value.map((b) => b.label),
  },
  yAxis: {
    type: 'value',
    minInterval: 1,
    axisLabel: { color: '#8792a5' },
    splitLine: { lineStyle: { color: s.dark ? '#344054' : '#e8ecf2', type: 'dashed' } },
  },
  series: (analytics ? ['tokens'] : ['completed', 'failed']).map((name, i) => ({
    name,
    type: 'line',
    smooth: 0.3,
    symbolSize: 6,
    itemStyle: { color: i ? '#f2796f' : '#3864f6' },
    areaStyle: { opacity: 0.08 },
    data: buckets.value.map((b) =>
      analytics ? sum(b.rows, name) : b.rows.filter((r) => r.status === name).length,
    ),
  })),
}));
const distribution = computed(() =>
  ['completed', 'running', 'failed'].map((name, i) => ({
    name,
    value: rows.value.filter((r) => r.status === name).length,
    itemStyle: { color: ['#3465fb', '#64c7cb', '#fa8c73'][i] },
  })),
);
</script>
<template>
  <Teleport to="#actions">
    <button v-if="live" @click="paused = !paused">
      <Play v-if="paused" /><Pause v-else />{{ state }}
    </button>
    <select v-else-if="!list" v-model.number="period">
      <option v-for="n in [1, 7, 30]" :key="n" :value="n">
        {{ t('最近 ' + n + ' 天', 'Last ' + n + ' days') }}
      </option>
    </select>
  </Teleport>
  <template v-if="live">
    <section class="card">
      <h3><span class="signal"></span>{{ t('实时事件', 'Live events') }} · {{ rows.length }}</h3>
      <div v-if="!rows.length" class="empty">{{ t('等待新事件上报', 'Waiting for events') }}</div>
      <details v-for="r in rows" :key="r.event_id">
        <summary>
          {{ date(r.timestamp) }} · {{ r.event_type }} · {{ r.tool_name }} · {{ short(r.trace_id) }}
        </summary>
        <a class="link" :href="'#trace/' + r.trace_id">Trace ↗</a>
        <pre>{{ json(r) }}</pre>
      </details>
    </section>
  </template>
  <template v-else>
    <template v-if="!list">
      <div class="metrics">
        <article v-for="m in metrics" :key="m.label" class="card">
          <div class="flex items-center justify-between">
            <span class="muted">{{ m.label }}</span><span :class="['square', m.color]"
              ><component :is="m.icon"
            /></span>
          </div>
          <strong>{{ m.value }}</strong>
        </article>
      </div>
      <div class="two">
        <article class="card">
          <div class="spread">
            <h3>
              {{ analytics ? t('Token 用量', 'Token usage') : t('执行趋势', 'Execution trend') }}
            </h3>
            <div class="flex gap-4" v-if="!analytics">
              <small><i style="background: #3864f6"></i>{{ t('完成', 'Completed') }}</small
              ><small><i style="background: #f2796f"></i>{{ t('失败', 'Failed') }}</small>
            </div>
          </div>
          <Chart :option="trend" />
        </article>
        <article class="card">
          <h3>{{ t('状态分布', 'By status') }}</h3>
          <div class="donut">
            <Chart
              :option="{
                series: [
                  {
                    type: 'pie',
                    radius: ['68%', '90%'],
                    label: { show: false },
                    data: distribution,
                    stillShowZeroSum: false,
                  },
                ],
              }"
            />
            <div class="center-count">{{ rows.length }}<small>Traces</small></div>
            <div class="flex-1">
              <div v-for="d in distribution" class="spread py-2" :key="d.name">
                <small><i :style="{ background: d.itemStyle.color }"></i>{{ d.name }}</small
                ><b>{{ d.value }}</b>
              </div>
            </div>
          </div>
        </article>
      </div>
      <small v-if="rows.length === 500">{{
        t('仅统计最近 500 条记录', 'Based on latest 500 traces')
      }}</small>
    </template>
    <div v-else class="row">
      <div class="search">
        <Search /><input v-model="search" :placeholder="t('本页名称或 ID', 'Name or ID on page')" />
      </div>
      <select v-model="status" @change="page = 0">
        <option value="">{{ t('所有状态', 'All statuses') }}</option>
        <option v-for="k in ['running', 'completed', 'failed']" :key="k">{{ k }}</option>
      </select>
      <input v-model.lazy="tool" @change="page = 0" :placeholder="t('工具名称', 'Tool name')" />
      <input v-model="from" @change="page = 0" aria-label="Start" type="datetime-local" /> —
      <input v-model="to" @change="page = 0" aria-label="End" type="datetime-local" />
    </div>
    <section class="card flush">
      <div class="spread p-5">
        <h3>{{ list ? t('任务列表', 'Traces') : t('最近执行', 'Recent traces') }}</h3>
        <a href="#traces" class="link" v-if="!list"
          >{{ t('查看全部', 'View all') }}<ArrowRight
        /></a>
      </div>
      <div class="scroll">
        <table>
          <thead>
            <tr>
              <th>{{ t('任务名称', 'Trace') }}</th>
              <th>{{ t('状态', 'Status') }}</th>
              <th>{{ t('事件', 'Events') }}</th>
              <th>{{ t('耗时', 'Latency') }}</th>
              <th>Tokens</th>
              <th>{{ t('成本', 'Cost') }}</th>
              <th>{{ t('开始时间', 'Started') }}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in visible" :key="r.id" @click="s.go('trace/' + r.id)" class="click">
              <td>
                <a :href="'#trace/' + r.id" class="font-semibold">{{
                  r.name || short(r.id)
                }}</a><small class="block font-mono">{{ short(r.id) }}</small>
              </td>
              <td>
                <span :class="['badge', color(r.status)]">{{ r.status }}</span>
              </td>
              <td>{{ r.event_count }}</td>
              <td>{{ r.latency_ms }} ms</td>
              <td>{{ r.tokens }}</td>
              <td>{{ r.cost }}</td>
              <td>{{ date(r.created_at) }}</td>
              <td>
                <button
                  class="icon plain"
                  title="Export"
                  @click.stop="
                    s.run(() => s.download('/traces/' + r.id + '/export', r.id + '.json'))
                  "
                >
                  <Download />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="empty" v-if="!visible.length">
        {{ t('暂无匹配记录', 'No matching traces') }} ·
        <a class="link" href="#keys">{{ t('接入 SDK', 'Connect SDK') }}</a>
      </div>
      <div class="row p-4" v-if="list">
        <button :disabled="!page" @click="page--">←</button>{{ page + 1
        }}<button :disabled="rows.length < 51" @click="page++">→</button>
      </div>
    </section>
  </template>
</template>
