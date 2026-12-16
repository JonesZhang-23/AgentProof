<script setup lang="ts">
import { ref, computed } from 'vue';
import { ElDialog } from 'element-plus/es/components/dialog/index';
import { ElMessage } from 'element-plus/es/components/message/index';
import { ElMessageBox } from 'element-plus/es/components/message-box/index';
import { ElSwitch } from 'element-plus/es/components/switch/index';
import { Plus, Copy, Users, ArrowUpRight, KeyRound } from 'lucide-vue-next';
import { useConsole, type Row, date, short, json, color } from './api';
const props = defineProps<{ override?: string }>();
const s = useConsole(),
  { t } = s;
const page = props.override || s.page;
const projects = page === 'projects',
  keys = page === 'keys',
  policies = page === 'policies',
  settings = page === 'settings',
  approvals = page === 'approvals';
const rows = ref<Row[]>([]),
  modal = ref(false),
  form = ref<Row>({}),
  condition = ref(''),
  secret = ref(''),
  working = ref(false),
  filter = ref('');
const admin = s.project?.role === 'admin',
  manage = admin || s.project?.role === 'developer';
const logs = ref<Row[]>([]);
const resource = settings ? 'members' : page;
const visible = computed(() =>
  rows.value.filter((r) => !filter.value || r.status === filter.value),
);
async function load() {
  if (projects) rows.value = s.projects;
  else if (!keys || manage) rows.value = await s.request('/' + resource);
  if (settings && admin) logs.value = await s.request('/logs');
}
s.run(load);
const label = computed(() =>
  projects
    ? t('项目', 'project')
    : keys
      ? 'API Key'
      : policies
        ? t('策略', 'policy')
        : t('成员', 'member'),
);
function edit(row?: Row) {
  form.value = row
    ? structuredClone(JSON.parse(JSON.stringify(row)))
    : projects
      ? { name: '', description: '' }
      : keys
        ? { name: '', scopes: ['read', 'write'] }
        : policies
          ? { name: '', tool: '', action: 'require_approval', enabled: true }
          : settings
            ? { email: '', role: 'developer' }
            : {};
  condition.value = json(form.value.condition || {});
  modal.value = true;
}
async function apply(path: string, data: Row, method = 'POST') {
  if (working.value) return;
  working.value = true;
  try {
    const result = await s.request(path, method, data);
    if (keys && result?.key) secret.value = result.key;
    modal.value = false;
    ElMessage.success(t('已保存', 'Saved'));
    if (projects) {
      await s.load();
      if (method === 'POST') s.switchProject(result.id);
    }
    await load();
  } catch (e) {
    s.error(e);
  } finally {
    working.value = false;
  }
}
function save() {
  const f = form.value;
  if (approvals) return apply('/approvals/' + f.id, { approved: f.approved, reason: f.reason });
  if (policies) {
    try {
      f.condition = JSON.parse(condition.value);
      if (!f.condition || Array.isArray(f.condition) || typeof f.condition !== 'object')
        throw Error();
    } catch {
      return ElMessage.error(t('请填写 JSON 对象', 'Expected JSON object'));
    }
  }
  const data = projects
    ? { name: f.name, description: f.description }
    : policies
      ? { name: f.name, tool: f.tool, action: f.action, condition: f.condition, enabled: f.enabled }
      : f;
  return apply('/' + resource + (f.id ? '/' + f.id : ''), data, f.id ? 'PATCH' : 'POST');
}
async function confirm(row: Row, action: string) {
  const message = keys
    ? t('旧密钥将立即失效。', 'The current key will stop working.')
    : t('将更改项目归档状态。', 'Change project archive state.');
  try {
    await ElMessageBox.confirm(message, row.name, {
      confirmButtonText: t('继续', 'Continue'),
      cancelButtonText: t('取消', 'Cancel'),
      type: 'warning',
    });
  } catch {
    return;
  }
  if (keys) await apply('/keys/' + row.id + '/' + action, {});
  else await apply('/projects/' + row.id, { archived: !row.archived }, 'PATCH');
}
</script>
<template>
  <Teleport to="#actions">
    <button
      v-if="projects || (keys && manage) || ((policies || settings) && admin)"
      class="primary"
      @click="edit()"
    >
      <Plus />{{ t('新建', 'New ') }}{{ label }}
    </button>
    <select v-else-if="approvals || page === 'anomalies'" v-model="filter">
      <option value="">{{ t('全部状态', 'All statuses') }}</option>
      <option v-for="status in new Set(rows.map((r) => r.status))" :key="status">
        {{ status }}
      </option>
    </select>
  </Teleport>
  <article v-if="settings" class="card stack">
    <h3>{{ t('个人偏好', 'Preferences') }}</h3>
    <div class="spread">
      <span>{{ t('深色模式', 'Dark mode') }}</span><ElSwitch v-model="s.dark" />
    </div>
    <div class="spread">
      <span>{{ t('界面语言', 'Language') }}</span><select v-model="s.language">
        <option value="zh">中文</option>
        <option value="en">English</option>
      </select>
    </div>
    <div class="spread">
      <span>{{ t('当前项目 ID', 'Project ID') }}</span><button @click="s.run(() => s.copy(s.pid))">
        <Copy />{{ short(s.pid) }}
      </button>
    </div>
    <details v-if="admin">
      <summary>{{ t('操作日志', 'Operation logs') }} · {{ logs.length }}</summary>
      <div class="scroll">
        <table>
          <tbody>
            <tr v-for="log in logs" :key="log.id">
              <td>{{ date(log.created_at) }}</td>
              <td>{{ log.action }}</td>
              <td>{{ short(log.actor) }}</td>
              <td>{{ short(log.subject) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
    <h3><Users />{{ t('项目成员', 'Members') }}</h3>
  </article>
  <article v-if="keys" class="card stack">
    <h3><KeyRound />{{ t('接入 Python SDK', 'Connect the Python SDK') }}</h3>
    <pre>
from agentproof import AgentProof
import os
client = AgentProof(endpoint=os.environ["AGENTPROOF_ENDPOINT"],
                    api_key=os.environ["AGENTPROOF_API_KEY"])
client.configure()</pre>
  </article>
  <div v-if="!visible.length" class="card empty">
    {{
      keys && !manage
        ? t('当前角色无密钥管理权限', 'Key management unavailable for this role')
        : projects
          ? t('先创建一个项目来接收 Agent 事件。', 'Create a project to collect agent events.')
          : t('暂无记录', 'No records')
    }}
  </div>
  <div :class="projects ? 'project-grid' : 'stack'">
    <article v-for="r in visible" :key="r.id || r.email" class="card stack">
      <div class="spread">
        <h3>
          {{ r.name || r.tool_name || r.kind || r.email }}
          <span v-if="r.severity" :class="['badge', color(r.severity)]">{{ r.severity }}</span>
        </h3>
        <span v-if="r.status" :class="['badge', color(r.status)]">{{ r.status }}</span>
        <span v-else-if="keys" :class="['badge', r.revoked ? 'red' : 'green']">{{
          r.revoked ? t('已撤销', 'Revoked') : t('有效', 'Active')
        }}</span>
        <span v-else-if="r.role" class="badge">{{ r.role }}</span>
        <ElSwitch
          v-else-if="policies"
          :disabled="!admin"
          :model-value="r.enabled"
          @change="(v) => apply('/policies/' + r.id, { enabled: v }, 'PATCH')"
        />
      </div>
      <template v-if="projects">
        <p class="muted">{{ r.description || '—' }}</p>
        <div class="row">
          <button class="link" :disabled="r.archived" @click="s.switchProject(r.id)">
            {{ t('进入项目', 'Open') }}<ArrowUpRight />
          </button>
          <button v-if="projects ? r.role === 'admin' : admin" @click="edit(r)">
            {{ t('编辑', 'Edit') }}</button><button
            v-if="r.role === 'admin'"
            @click="confirm(r, 'archive')"
          >
            {{ r.archived ? t('取消归档', 'Restore') : t('归档', 'Archive') }}
          </button>
        </div>
      </template>
      <template v-else-if="keys">
        <div class="row">
          <code>{{ r.prefix }}••••</code
          ><span class="badge" v-for="a in r.scopes" :key="a">{{ a }}</span>
        </div>
        <div class="row" v-if="!r.revoked">
          <button @click="confirm(r, 'rotate')">{{ t('轮换', 'Rotate') }}</button><button
            class="red"
            @click="confirm(r, 'revoke')"
          >
            {{ t('撤销', 'Revoke') }}
          </button>
        </div>
      </template>
      <template v-else-if="policies"
        ><div class="row">
          <code>{{ r.tool }}</code> → <span class="badge blue">{{ r.action }}</span><button
            v-if="projects ? r.role === 'admin' : admin"
            @click="edit(r)"
          >
            {{ t('编辑', 'Edit') }}
          </button>
        </div>
        <pre>{{ json(r.condition) }}</pre>
      </template>
      <template v-else-if="approvals">
        <pre>{{ json(r.input) }}</pre>
        <p>{{ r.reason }}</p>
        <div class="row" v-if="r.status === 'pending' && admin">
          <button class="primary" @click="edit({ id: r.id, approved: true, reason: '' })">
            {{ t('通过', 'Approve') }}
          </button>
          <button @click="edit({ id: r.id, approved: false, reason: '' })">
            {{ t('拒绝', 'Reject') }}
          </button>
        </div>
      </template>
      <template v-else-if="!settings">
        <pre>{{ json(r.evidence) }}</pre>
        <p>{{ r.suggestion }}</p>
        <select
          :disabled="!manage"
          :value="r.status"
          @change="
            apply(
              '/anomalies/' + r.id,
              { status: ($event.target as HTMLSelectElement).value },
              'PATCH',
            )
          "
        >
          <option>open</option>
          <option>resolved</option>
          <option>ignored</option>
        </select>
      </template>
      <div class="row">
        <a v-if="r.trace_id" class="link" :href="'#trace/' + r.trace_id"
          >Trace {{ short(r.trace_id) }} ↗</a
        ><small v-if="r.created_at">{{ date(r.created_at) }}</small>
      </div>
    </article>
  </div>
  <ElDialog
    v-model="modal"
    :title="
      approvals ? (form.approved ? t('通过审批', 'Approve') : t('拒绝审批', 'Reject')) : label
    "
    width="min(92vw,490px)"
    destroy-on-close
  >
    <form v-if="modal" @submit.prevent="save">
      <label v-if="projects || keys || policies"
        >{{ t('名称', 'Name')
        }}<input required v-model.trim="form.name" maxlength="100" name="name"
      /></label>
      <label v-if="projects"
        >{{ t('项目描述', 'Description') }}<textarea v-model="form.description"></textarea>
      </label>
      <div class="row mb-5" v-if="keys">
        <label class="scope" v-for="a in ['read', 'write', 'audit', 'control']" :key="a"
          ><input type="checkbox" v-model="form.scopes" :value="a" />{{ a }}</label
        >
      </div>
      <template v-if="settings"
        ><label
          >{{ t('账户邮箱', 'Email')
          }}<input type="email" v-model.trim="form.email" required /></label
        ><label
          >{{ t('角色', 'Role')
          }}<select v-model="form.role">
            <option>admin</option>
            <option>auditor</option>
            <option>developer</option>
          </select></label
        ></template
      >
      <template v-if="policies"
        ><label
          >{{ t('工具名称', 'Tool name')
          }}<input v-model.trim="form.tool" required placeholder="refund_order"
        /></label>
        <label
          >{{ t('处理方式', 'Action')
          }}<select v-model="form.action">
            <option>require_approval</option>
            <option>deny</option>
            <option>allow</option>
          </select></label
        >
        <label
          >{{ t('匹配条件', 'Condition') }} · JSON<textarea v-model="condition" required></textarea>
        </label>
      </template>
      <label v-if="approvals"
        >{{ t('审批理由', 'Reason') }}<textarea v-model.trim="form.reason" required></textarea>
      </label>
      <button class="primary w-full" :disabled="working || (keys && !form.scopes?.length)">
        {{ t('确认保存', 'Save') }}
      </button>
    </form>
  </ElDialog>
  <ElDialog
    :model-value="!!secret"
    @close="secret = ''"
    :title="t('密钥仅展示一次', 'Key shown only once')"
    width="min(92vw,480px)"
    destroy-on-close
  >
    <pre>{{ secret }}</pre>
    <button class="primary mt-4" @click="s.run(() => s.copy(secret))">
      <Copy />{{ t('复制', 'Copy') }}
    </button>
  </ElDialog>
</template>
