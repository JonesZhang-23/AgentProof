<script setup lang="ts">
import { ref, onBeforeUnmount, computed } from 'vue';
import { Send, Bot, Braces, Plus, Download, Square, ChevronRight } from 'lucide-vue-next';
import { useConsole, json, date, type Row, short } from './api';
const s = useConsole(),
  { t } = s,
  history = ref<Row[]>([]),
  turns = ref<Row[]>([]),
  question = ref(''),
  busy = ref(false),
  session = ref('');
let controller: AbortController;
const reports = s.page === 'reports';
const conversations = computed(() =>
  history.value.filter(
    (h, i, all) => all.findIndex((other) => other.session_id === h.session_id) === i,
  ),
);
const toolLabels = computed<Record<string, string>>(() => ({
  get_tool_calls: t('调用明细', 'Tool calls'),
  get_approval_history: t('审批记录', 'Approvals'),
  detect_anomalies: t('异常检测', 'Anomalies'),
  get_token_usage: t('模型用量', 'Token usage'),
  verify_trace: t('存证核验', 'Verification'),
  get_cost_summary: t('成本统计', 'Costs'),
  get_failed_tasks: t('失败任务', 'Failures'),
  list_traces: t('查询任务', 'Trace search'),
}));
function locate(turn: number, idx: number) {
  const target = document.getElementById('step-' + turn + '-' + idx) as HTMLDetailsElement | null;
  if (target) {
    target.open = true;
    target.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
}
function status(result: any) {
  if (result?.error) return t('工具失败', 'Error');
  if (Array.isArray(result)) return result.length + t(' 条记录', ' records');
  if (typeof result?.valid === 'boolean')
    return result.valid ? t('验证通过', 'Verified') : t('未通过', 'Not verified');
  return t('已返回', 'Received');
}
s.run(async () => {
  history.value = await s.request('/reports');
});
async function send() {
  if (busy.value || !question.value.trim()) return;
  controller = new AbortController();
  const params = new URLSearchParams({ question: question.value });
  if (session.value) params.set('session_id', session.value);
  if (s.id) params.set('trace_id', s.id);
  turns.value.push({ question: question.value, steps: [] });
  const turn = turns.value.at(-1)!;
  question.value = '';
  busy.value = true;
  try {
    await s.stream('/audit/stream?' + params, controller.signal, (event) => {
      if (event.error) throw Error(json(event.error));
      if (event.session_id) {
        session.value = event.session_id;
      } else if (event.report) {
        turn.report = event.report;
        session.value = event.report.session_id;
        history.value.unshift(event.report);
      } else turn.steps.push(event);
    });
    if (!turn.report)
      turn.error = t('连接已关闭，没有收到报告。', 'Stream ended without a report.');
  } catch (e) {
    turn.error = controller.signal.aborted ? t('已停止查看', 'Stopped') : (e as Error).message;
  } finally {
    busy.value = false;
  }
}
onBeforeUnmount(() => controller?.abort());
function resume(r: Row) {
  session.value = r.session_id;
  turns.value = history.value
    .filter((h) => h.session_id === session.value)
    .reverse()
    .map((report) => ({
      question: report.question || report.details?.question || date(report.created_at),
      steps: report.steps || [],
      report,
    }));
}
function exportFile(r: Row, format: string) {
  s.run(() =>
    s.download('/reports/' + r.id + '/export?format=' + format, 'audit-' + r.id + '.' + format),
  );
}
</script>
<template>
  <template v-if="reports">
    <div v-if="!history.length" class="card empty">
      <a class="link" href="#audit">{{ t('开始第一次审计', 'Start your first audit') }} ↗</a>
    </div>
    <article v-for="r in history" :key="r.id" class="card stack">
      <div class="spread">
        <h3>{{ r.question || r.details?.question || short(r.id) }}</h3>
        <small>{{ date(r.created_at) }}</small>
      </div>
      <p class="whitespace-pre-wrap">{{ json(r.summary) }}</p>
      <details>
        <summary>{{ t('审计证据', 'Evidence') }}</summary>
        <pre>{{ json(r.steps) }}</pre>
      </details>
      <div class="row">
        <button v-for="f in ['pdf', 'json', 'md']" :key="f" @click="exportFile(r, f)">
          <Download />{{ f.toUpperCase() }}
        </button>
      </div>
    </article>
  </template>
  <template v-else>
    <Teleport to="#actions"
      ><button
        :disabled="busy"
        @click="
          turns = [];
          session = '';
          question = '';
        "
      >
        <Plus />{{ t('新会话', 'New session') }}
      </button></Teleport
    >
    <div class="audit-layout">
      <div class="stack">
        <article v-if="!turns.length" class="card stack">
          <span class="square blue"><Bot /></span>
          <h2>{{ t('需要调查什么？', 'What should we investigate?') }}</h2>
          <p class="muted">
            {{
              s.id
                ? 'Trace · ' + s.id
                : t('审计范围限定为当前项目。', 'Scoped to the current project.')
            }}
          </p>
          <button
            v-for="q in [
              t('检查最近失败的任务并定位异常调用', 'Find anomalies in recent failed tasks'),
              t('验证执行日志是否被修改', 'Verify execution log integrity'),
              t('分析 Token 消耗与成本', 'Analyze token usage and costs'),
            ]"
            :key="q"
            class="spread"
            @click="question = q"
          >
            {{ q }}<ChevronRight />
          </button>
        </article>
        <template v-for="(turn, i) in turns" :key="i">
          <div class="bubble">{{ turn.question }}</div>
          <article class="card stack">
            <div class="spread">
              <h3>
                <Bot /> Audit Agent
                <span v-if="busy && i === turns.length - 1" class="signal animate-pulse"></span>
                <span v-if="turn.report?.details?.mode" class="badge blue">{{
                  turn.report.details.mode
                }}</span>
              </h3>
              <a
                v-if="turn.report?.details?.trace_id"
                class="link"
                :href="'#trace/' + turn.report.details.trace_id"
                >Trace {{ short(turn.report.details.trace_id) }} ↗</a
              >
            </div>
            <div class="steps">
              <details v-for="(step, j) in turn.steps" :key="j" :id="'step-' + i + '-' + j">
                <summary>
                  <Braces class="inline blue" /> <b>{{ toolLabels[step.tool] || step.stage }}</b>
                  <code>{{ step.tool }}</code>
                  <small
                    :class="[
                      'float-right',
                      step.result?.error || step.result?.valid === false ? 'red' : 'green',
                    ]"
                    >{{ status(step.result) }}</small
                  >
                </summary>
                <pre>{{ json(step.result ?? step) }}</pre>
              </details>
            </div>
            <p v-if="turn.error" class="red">{{ turn.error }}</p>
            <template v-if="turn.report">
              <p class="whitespace-pre-wrap">{{ json(turn.report.summary) }}</p>
              <b>{{ t('引用证据', 'Evidence') }}</b>
              <div class="row">
                <button
                  class="citation"
                  v-for="(e, k) in turn.report.evidence"
                  :key="k"
                  @click="locate(i, Number(k))"
                >
                  {{ json(e) }}
                </button>
              </div>
              <div class="row">
                <button
                  v-for="f in ['pdf', 'json', 'md']"
                  :key="f"
                  @click="exportFile(turn.report, f)"
                >
                  <Download />{{ f.toUpperCase() }}
                </button>
              </div>
            </template>
          </article>
        </template>
        <form class="card compose" @submit.prevent="send">
          <textarea
            v-model="question"
            required
            :placeholder="
              t('输入审计问题，按 Ctrl + Enter 发送', 'Ask a question — Ctrl + Enter to send')
            "
            @keydown.ctrl.enter.prevent="send"
          ></textarea>
          <div class="spread">
            <small>{{ session ? short(session) : s.project?.name }}</small>
            <button v-if="busy" type="button" @click="controller.abort()">
              <Square />{{ t('停止查看', 'Stop') }}
            </button>
            <button v-else class="primary" :disabled="!question.trim()">
              <Send />{{ t('发送', 'Send') }}
            </button>
          </div>
        </form>
      </div>
      <article class="card stack">
        <h3>{{ t('历史审计', 'History') }}</h3>
        <button
          v-for="h in conversations"
          :key="h.id"
          :class="['history', { chosen: h.session_id === session }]"
          :disabled="busy"
          @click="resume(h)"
        >
          <div class="truncate">{{ h.question || h.details?.question || short(h.id) }}</div>
          <small>{{ date(h.created_at) }}</small>
        </button>
        <small v-if="!history.length">{{ t('暂无记录', 'No reports yet') }}</small>
      </article>
    </div>
  </template>
</template>

