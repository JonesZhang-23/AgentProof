<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import {
  LayoutDashboard,
  FolderKanban,
  Workflow,
  Radio,
  Bot,
  Blocks,
  Network,
  ShieldCheck,
  ClipboardCheck,
  SlidersHorizontal,
  TriangleAlert,
  ChartNoAxesCombined,
  FileText,
  KeyRound,
  Settings,
  Languages,
  Moon,
  Sun,
  LogOut,
  Menu,
  RefreshCw,
  ChevronRight,
} from 'lucide-vue-next';
import { useConsole } from './api';
import logo from '../mark.svg';
import Auth from './Auth.vue';
import Activity from './Activity.vue';
import Trace from './Trace.vue';
import Integrity from './Integrity.vue';
import Audit from './Audit.vue';
import Manage from './Manage.vue';
const s = useConsole(),
  { t } = s;
const groups = computed(
  () =>
    [
      {
        label: t('工作空间', 'Workspace'),
        items: [
          ['overview', t('概览', 'Overview'), LayoutDashboard],
          ['projects', t('项目管理', 'Projects'), FolderKanban],
          ['traces', t('执行追踪', 'Traces'), Workflow],
          ['live', t('实时监控', 'Live monitor'), Radio],
          ['analytics', t('用量分析', 'Analytics'), ChartNoAxesCombined],
        ],
      },
      {
        label: t('审计与治理', 'Audit & governance'),
        items: [
          ['audit', t('智能审计', 'Audit agent'), Bot],
          ['approvals', t('审批中心', 'Approvals'), ClipboardCheck],
          ['policies', t('策略管理', 'Policies'), SlidersHorizontal],
          ['anomalies', t('异常告警', 'Anomalies'), TriangleAlert],
          ['reports', t('审计报告', 'Reports'), FileText],
        ],
      },
      {
        label: t('可信存证', 'Integrity'),
        items: [
          ['blockchain', t('链上存证', 'Blockchain'), Blocks],
          ['merkle', 'Merkle Explorer', Network],
          ['verification', t('完整性校验', 'Verification'), ShieldCheck],
        ],
      },
      {
        label: t('开发者', 'Developer'),
        items: [
          ['keys', 'API Keys', KeyRound],
          ['settings', t('系统设置', 'Settings'), Settings],
        ],
      },
    ] as const,
);
const menu = ref(false),
  revision = ref(0),
  loading = ref(true);
const current = computed(() =>
  !s.pid || s.project?.archived ? 'projects' : s.page === 'trace' ? 'traces' : s.page,
);
const title = computed(() =>
  s.page === 'trace' && s.pid
    ? t('执行详情', 'Trace detail')
    : groups.value.flatMap((g) => [...g.items]).find((i) => i[0] === current.value)?.[1],
);
async function reload() {
  loading.value = true;
  await s.run(s.load);
  revision.value++;
  loading.value = false;
}
watch(
  () => s.auth.user?.id,
  (v) => {
    if (v) reload();
  },
  { immediate: true },
);
watch(
  () => s.page,
  () => {
    menu.value = false;
    window.scrollTo(0, 0);
  },
);
async function logout() {
  await s.run(() => s.request('/auth/logout', 'POST', { refresh_token: s.auth.refresh_token }));
  s.clear();
}
</script>
<template>
  <Auth v-if="!s.auth.access_token" />
  <template v-else>
    <div v-if="menu" class="shade" @click="menu = false"></div>
    <aside :class="{ open: menu }">
      <a href="#overview" class="brand"><img :src="logo" alt="" />AgentProof</a>
      <nav>
        <section v-for="group in groups" :key="group.label">
          <div class="section-title">{{ group.label }}</div>
          <a
            v-for="[id, label, icon] in group.items"
            :key="id"
            :href="'#' + id"
            :class="{ active: current === id }"
            @click="menu = false"
            ><component :is="icon" />{{ label }}</a
          >
        </section>
      </nav>
      <footer>
        <span class="avatar">{{ s.auth.user?.email[0].toUpperCase() }}</span>
        <div class="truncate flex-1">
          <b>{{ s.auth.user?.email }}</b><br /><small>{{ s.project?.role }}</small>
        </div>
        <button class="plain icon" :title="t('退出', 'Sign out')" @click="logout">
          <LogOut />
        </button>
      </footer>
    </aside>
    <main class="shell">
      <header>
        <button class="plain icon mobile" aria-label="menu" @click="menu = true"><Menu /></button>
        <FolderKanban class="muted desktop" />
        <select
          :value="s.pid"
          class="picker"
          aria-label="Project"
          @change="s.switchProject(($event.target as HTMLSelectElement).value)"
        >
          <option v-if="!s.pid" value="">{{ t('新项目', 'New project') }}</option>
          <option v-for="p in s.projects" :key="p.id" :value="p.id" :disabled="p.archived">
            {{ p.name }}{{ p.archived ? ' (archived)' : '' }}
          </option>
        </select>
        <ChevronRight class="desktop muted" /><span class="desktop muted">{{ title }}</span>
        <div class="flex-1"></div>
        <button class="plain icon" :title="t('刷新', 'Refresh')" @click="reload">
          <RefreshCw :class="{ 'animate-spin': loading }" />
        </button>
        <button class="plain icon" title="English / 中文" @click="s.language = t('en', 'zh')">
          <Languages />
        </button>
        <button class="plain icon" :title="t('切换主题', 'Theme')" @click="s.dark = !s.dark">
          <Sun v-if="s.dark" /><Moon v-else />
        </button>
      </header>
      <div class="content">
        <div class="heading">
          <h1>{{ title }}</h1>
          <div id="actions"></div>
        </div>
        <div v-if="loading" class="empty">Loading…</div>
        <div v-else :key="s.pid + s.page + s.id + revision" class="stack">
          <Manage v-if="!s.pid || s.project?.archived" override="projects" />
          <Activity v-else-if="['traces', 'overview', 'analytics', 'live'].includes(s.page)" />
          <Trace v-else-if="s.page === 'trace'" />
          <Integrity v-else-if="['blockchain', 'merkle', 'verification'].includes(s.page)" />
          <Audit v-else-if="['audit', 'reports'].includes(s.page)" />
          <Manage v-else />
        </div>
      </div>
    </main>
  </template>
</template>
