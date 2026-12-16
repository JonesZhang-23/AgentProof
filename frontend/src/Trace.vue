<script setup lang="ts">
import { computed, ref, onBeforeUnmount } from 'vue';
import { Play, Pause, Download, ShieldCheck, Bot, Blocks, ArrowLeft, Copy } from 'lucide-vue-next';
import { ElMessage } from 'element-plus/es/components/message/index';
import { useConsole, color, date, json, short, type Row } from './api';
const s = useConsole(),
  { t } = s,
  trace = ref<Row>({}),
  selected = ref(0),
  playing = ref(false),
  busy = ref(false);
const id = s.id,
  base = '/traces/' + id;
s.run(async () => {
  trace.value = await s.request(base);
  const target = location.hash.split('/')[2];
  if (target) {
    const index = events.value.findIndex((r) => r.event_id === target);
    if (index === -1)
      ElMessage.warning(t('当前任务中找不到该事件', 'Event missing from this trace'));
    else selected.value = index;
  }
});
const events = computed<Row[]>(() => trace.value.events || []);
const cursor = computed(() => events.value[selected.value]);
const timeline = computed(() => {
  const positions = new Map<string, Row>();
  for (const [idx, event] of events.value.entries()) {
    const stamp = Date.parse(event.timestamp);
    let span = positions.get(event.span_id);
    if (!span) {
      span = { ...event, idx, start: stamp, end: stamp, children: [] };
      positions.set(event.span_id, span);
    }
    span.start = Math.min(span.start, stamp);
    span.end = Math.max(span.end, stamp, span.start + Number(event.latency_ms || 0));
    span.status = event.status;
  }
  const spans = [...positions.values()];
  const start = Math.min(...spans.map((x) => x.start)),
    length = Math.max(1, Math.max(...spans.map((x) => x.end)) - start);
  const result: Row[] = [],
    visited = new Set<string>();
  for (const span of spans) positions.get(span.parent_span_id)?.children.push(span);
  // 父子树深度和绝对时间轴分别表达调用关系与并行区间
  function add(span: Row, depth: number) {
    if (visited.has(span.span_id)) return;
    visited.add(span.span_id);
    result.push({
      ...span,
      depth,
      left: ((span.start - start) / length) * 100,
      width: ((span.end - span.start) / length) * 100,
    });
    for (const child of span.children) add(child, depth + 1);
  }
  spans.filter((x) => !positions.has(x.parent_span_id)).forEach((x) => add(x, 0));
  spans.forEach((x) => add(x, 0));
  return result;
});
let timer: number;
function stop() {
  clearInterval(timer);
  playing.value = false;
}
function play() {
  if (playing.value) return stop();
  if (selected.value >= events.value.length - 1) selected.value = 0;
  playing.value = true;
  timer = window.setInterval(() => {
    if (selected.value >= events.value.length - 1) stop();
    else selected.value++;
  }, 850);
}
onBeforeUnmount(stop);
async function commit() {
  busy.value = true;
  await s.run(async () => {
    await s.request(base + '/commit', 'POST');
    ElMessage.success(t('已提交存证请求', 'Commit requested'));
    s.go('blockchain');
  });
  busy.value = false;
}
</script>
<template>
  <Teleport to="#actions">
    <a class="btn" href="#traces"><ArrowLeft />{{ t('返回', 'Back') }}</a>
    <button @click="s.run(() => s.download(base + '/export', id + '.json'))">
      <Download />{{ t('导出', 'Export') }}
    </button>
    <button
      :disabled="busy || s.project?.role === 'auditor' || trace.status === 'running'"
      @click="commit"
    >
      <Blocks />{{ t('存证', 'Commit') }}
    </button>
    <a class="btn" :href="'#verification/' + id"><ShieldCheck />{{ t('验证', 'Verify') }}</a>
    <a class="btn primary" :href="'#audit/' + id"><Bot />{{ t('审计', 'Audit') }}</a>
  </Teleport>
  <article class="card stack">
    <div class="spread">
      <h3>
        {{ trace.name }}<span :class="['badge', color(trace.status)]">{{ trace.status }}</span>
      </h3>
      <button class="link" @click="s.run(() => s.copy(id))"><Copy />{{ short(id) }}</button>
    </div>
    <div class="row muted">
      {{ date(trace.created_at) }} · {{ trace.latency_ms }} ms · {{ trace.tokens }} Tokens · $
      {{ trace.cost }}
    </div>
  </article>
  <div class="two detail">
    <div class="stack">
      <article class="card stack">
        <h3>{{ t('调用时间线', 'Span timeline') }}</h3>
        <div class="scroll">
          <div class="min-w-[450px]">
            <button
              class="spanrow"
              v-for="x in timeline"
              :key="x.span_id"
              @click="
                selected = x.idx;
                stop();
              "
              :class="{ chosen: cursor?.span_id === x.span_id }"
            >
              <span
                class="truncate text-left"
                :style="{ paddingLeft: Math.min(9, x.depth) * 12 + 'px' }"
                >{{ x.depth ? '└ ' : '' }}{{ x.tool_name || x.event_type }}</span
              >
              <div class="track">
                <div
                  :class="color(x.status)"
                  :style="{ left: x.left + '%', width: x.width + '%' }"
                ></div>
              </div>
              <small>{{ x.end - x.start }} ms</small>
            </button>
          </div>
        </div>
      </article>
      <article class="card stack">
        <div class="spread">
          <h3>{{ t('事件回放', 'Event replay') }}</h3>
          <button :disabled="!events.length" @click="play">
            <Pause v-if="playing" /><Play v-else />{{ selected + 1 }} / {{ events.length }}
          </button>
        </div>
        <input
          type="range"
          min="0"
          :max="Math.max(0, events.length - 1)"
          v-model.number="selected"
          @input="stop()"
        />
        <div class="overflow-auto max-h-96">
          <button
            v-for="(e, i) in events"
            :key="e.event_id"
            :class="['event', { chosen: selected === i }]"
            @click="
              selected = i;
              stop();
            "
          >
            <small>#{{ e.sequence }}</small
            ><span :class="color(e.status)">{{ e.event_type }}</span
            ><small class="ml-auto truncate">{{ e.tool_name }}</small>
          </button>
        </div>
      </article>
    </div>
    <article class="card stack" v-if="cursor">
      <h3>
        {{ cursor.event_type }}
        <span :class="['badge', color(cursor.status)]">{{ cursor.status }}</span>
      </h3>
      <small>{{ date(cursor.timestamp) }}</small><code>{{ cursor.event_id }}</code>
      <template v-for="key in ['input', 'output', 'metadata', 'token_usage']" :key="key"
        ><b>{{ key }}</b>
        <pre>{{ json(cursor[key]) || '—' }}</pre>
      </template>
      <details>
        <summary>{{ t('完整事件', 'Raw event') }}</summary>
        <pre>{{ json(cursor) }}</pre>
      </details>
    </article>
  </div>
</template>
