<script setup lang="ts">
import { computed, ref } from 'vue';
import { ShieldCheck, ShieldAlert, Copy, Download } from 'lucide-vue-next';
import { useConsole, type Row, json, color, short, date } from './api';
const s = useConsole(),
  { t } = s,
  batches = ref<Row[]>([]),
  traces = ref<Row[]>([]);
const batchId = ref(''),
  trace = ref(s.page === 'verification' ? s.id : ''),
  result = ref<Row>(),
  busy = ref(false);
const level = ref(0),
  index = ref(0);
const batch = computed(() => batches.value.find((b) => b.id === batchId.value));
const levels = computed<string[][]>(() => batch.value?.levels || batch.value?.bundle?.levels || []);
const node = computed(() => levels.value[level.value]?.[index.value]);
const width = computed(() => Math.max(480, 112 * (levels.value[0]?.length || 1)));
const x = (l: number, i: number) => (width.value / levels.value[l]!.length) * (i + 0.5);
const y = (l: number) => (levels.value.length - l - 1) * 78 + 29;
const pathIndex = (l: number) => Math.floor(index.value / 2 ** (l - level.value));
const active = (l: number, i: number) => l >= level.value && i === pathIndex(l);
const sibling = (l: number, i: number) => l >= level.value && i === (pathIndex(l) ^ 1);
const proof = computed(
  () => batch.value?.proofs?.[index.value] || batch.value?.bundle?.proofs?.[index.value],
);
s.run(async () => {
  batches.value = (await s.request('/batches')).map((b: Row) => ({ ...b, ...(b.bundle || {}) }));
  batchId.value = s.page === 'merkle' && s.id ? s.id : batches.value[0]?.id;
  if (s.page === 'verification') {
    traces.value = await s.request('/traces?limit=500');
    trace.value ||= batches.value[0]?.trace_id || traces.value[0]?.id;
  }
});
const stored = computed(() => batches.value.find((b) => b.trace_id === trace.value));
const problems = computed<Row[]>(() => result.value?.issues || []);
const labels = computed<Record<string, string>>(() => ({
  uncommitted: t('任务还没有存证', 'No commitment yet'),
  modified: t('事件内容已改变', 'Event modified'),
  missing: t('缺少已存证事件', 'Event missing'),
  order: t('事件顺序异常', 'Out of order'),
  invalid_proof: t('证明路径无效', 'Invalid proof'),
  count_mismatch: t('事件数量不符', 'Invalid event count'),
  root_mismatch: t('链上与本地根哈希不匹配', 'Root mismatch'),
  tree_mismatch: t('Merkle 树已改变', 'Merkle tree changed'),
  commitment_mismatch: t('存证字段不匹配', 'Commitment mismatch'),
  transaction_mismatch: t('交易哈希异常', 'Transaction mismatch'),
  manifest_mismatch: t('批次清单不一致', 'Manifest mismatch'),
  index_mismatch: t('事件索引不一致', 'Index mismatch'),
}));
async function verify() {
  busy.value = true;
  result.value = undefined;
  await s.run(async () => {
    result.value = await s.request('/traces/' + trace.value + '/verify', 'POST');
  });
  busy.value = false;
}
</script>
<template>
  <template v-if="s.page === 'verification'">
    <article class="card stack">
      <h3>{{ t('从执行记录重新计算摘要', 'Recompute the execution digest') }}</h3>
      <div class="row">
        <select
          class="flex-1"
          :disabled="busy"
          v-model="trace"
          @change="result = undefined"
          aria-label="Trace"
        >
          <option v-if="trace && !traces.find((r) => r.id === trace)" :value="trace">
            {{ trace }}
          </option>
          <option v-for="r in traces" :key="r.id" :value="r.id">
            {{ r.name }} · {{ short(r.id) }}
          </option>
        </select>
        <button class="primary" :disabled="busy || !trace" @click="verify">
          <ShieldCheck />{{ t('开始校验', 'Verify') }}
        </button>
        <button
          :disabled="!trace"
          @click="s.run(() => s.download('/traces/' + trace + '/export', trace + '.json'))"
        >
          <Download />{{ t('导出证明', 'Export proof') }}
        </button>
      </div>
    </article>
    <article v-if="result" class="card stack">
      <h3 :class="result.valid ? 'green' : 'red'">
        <ShieldCheck v-if="result.valid" /><ShieldAlert v-else />{{
          result.valid
            ? t('完整性验证通过', 'Integrity verified')
            : t('完整性验证未通过', 'Integrity check failed')
        }}
      </h3>
      <div class="project-grid">
        <div>
          <small>{{ t('链上存证根', 'On-chain root') }}</small>
          <pre>{{ result.root || '—' }}</pre>
        </div>
        <div>
          <small>{{ t('链下重新计算根', 'Recomputed root') }}</small>
          <pre :class="result.computed_root && result.computed_root !== result.root ? 'red' : ''">{{
            result.computed_root || '—'
          }}</pre>
        </div>
      </div>
      <div class="row" v-if="stored">
        <a class="link" :href="'#merkle/' + stored.id">Merkle Explorer ↗</a>
        <small
          >{{ t('批次', 'Batch') }} #{{ stored.batch }} · {{ stored.event_count }}
          {{ t('条事件', 'events') }} · Tx {{ short(stored.tx_hash) }}</small
        >
      </div>
      <div class="spread" v-for="(issue, i) in problems" :key="i">
        <span class="badge red">{{ labels[issue.type] || issue.type }}</span>
        <a v-if="issue.event_id" class="link" :href="'#trace/' + trace + '/' + issue.event_id"
          >{{ short(issue.event_id) }} ↗</a
        >
        <code v-else>{{ issue.field || issue.type }}</code>
      </div>
      <details>
        <summary>{{ t('验证记录', 'Verification details') }}</summary>
        <pre>{{ json(result) }}</pre>
      </details>
      <div class="row">
        <a class="link" :href="'#trace/' + trace">{{ t('查看原始事件', 'View events') }} ↗</a
        ><a class="link" :href="'#audit/' + trace">{{ t('调查任务', 'Investigate') }} ↗</a>
      </div>
    </article>
  </template>
  <template v-else-if="!batches.length"
    ><div class="card empty">
      {{ t('暂无存证，请从执行详情提交。', 'No commitments. Commit a trace first.') }}
      <a href="#traces" class="link">Traces ↗</a>
    </div></template
  >
  <template v-else-if="s.page === 'merkle'">
    <div class="row">
      <select v-model="batchId" @change="index = level = 0" aria-label="Batch">
        <option v-for="b in batches" :key="b.id" :value="b.id">
          #{{ b.batch }} · {{ short(b.root) }}
        </option>
      </select>
      <span class="badge blue">{{ t('验证路径', 'Proof path') }}</span><span class="badge yellow">{{
        t('兄弟节点', 'Sibling')
      }}</span>
    </div>
    <article class="card scroll" v-if="levels.length">
      <svg :width="width" :height="levels.length * 78" class="tree">
        <g v-for="(nodes, l) in levels" :key="l">
          <template v-if="l + 1 < levels.length">
            <path
              v-for="(_, i) in nodes"
              :key="i"
              :class="{ selected: active(l, i) }"
              :d="
                'M' +
                x(l, i) +
                ' ' +
                y(l) +
                ' V' +
                (y(l) - 39) +
                ' H' +
                x(l + 1, Math.floor(i / 2)) +
                ' V' +
                y(l + 1)
              "
            />
          </template>
        </g>
        <g v-for="(nodes, l) in levels" :key="'n' + l">
          <g
            v-for="(hash, i) in nodes"
            :key="i"
            :transform="'translate(' + x(l, i) + ',' + y(l) + ')'"
            :class="{ selected: active(l, i), sibling: sibling(l, i) }"
            role="button"
            tabindex="0"
            @click="
              index = i;
              level = l;
            "
            @keydown.enter="
              index = i;
              level = l;
            "
          >
            <title>{{ hash }}</title>
            <rect x="-47" y="-20" width="94" height="40" rx="8" />
            <text y="-4">
              {{ l === levels.length - 1 ? 'ROOT' : l ? 'L' + l + ' · ' + i : '#' + (i + 1) }}
            </text>
            <text y="11">{{ hash.slice(0, 10) }}</text>
          </g>
        </g>
      </svg>
    </article>
    <article class="card stack" v-if="node">
      <div class="spread">
        <h3>L{{ level }} · {{ index }} / Keccak-256</h3>
        <button @click="s.run(() => s.copy(node!))"><Copy />Hash</button>
      </div>
      <pre>{{ node }}</pre>
      <template v-if="!level && proof"
        ><small>Event {{ proof.event_id }}</small>
        <pre>{{ json(proof.siblings) }}</pre>
      </template>
    </article>
    <article class="card empty" v-else>
      {{ t('该批次暂无树节点', 'Batch tree unavailable') }}
    </article>
  </template>
  <template v-else>
    <article v-for="b in batches" :key="b.id" class="card stack">
      <div class="spread">
        <h3>
          {{ t('批次', 'Batch') }} #{{ b.batch }}
          <span :class="['badge', color(b.status)]">{{ b.status }}</span>
        </h3>
        <small>{{ date(b.created_at) }}</small>
      </div>
      <div class="row muted">
        {{ b.event_count || b.count }} {{ t('事件', 'events') }} · Chain {{ b.chain_id || '—' }} ·
        Block {{ b.block || '—' }} · Gas {{ b.gas_used || '—' }}
      </div>
      <pre>Root  {{ b.root }}&#10;Tx    {{ b.tx_hash }}&#10;Addr  {{ b.contract }}</pre>
      <div class="row">
        <a :href="'#merkle/' + b.id" class="link">Merkle Explorer ↗</a
        ><a class="link" :href="'#verification/' + b.trace_id">{{ t('验证', 'Verify') }} ↗</a>
      </div>
    </article>
  </template>
</template>
