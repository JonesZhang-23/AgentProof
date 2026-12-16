import { defineStore } from 'pinia';
import { computed, ref, watch } from 'vue';
import { ElMessage } from 'element-plus/es/components/message/index';

export type Row = Record<string, any>;
export const short = (v?: string) =>
  !v ? '—' : v.length > 20 ? v.slice(0, 9) + '…' + v.slice(-6) : v;
export const json = (v: any) => (typeof v === 'string' ? v : JSON.stringify(v, null, 2));
export const date = (s: string) =>
  s ? new Date(s).toLocaleString(undefined, { hour12: false }) : '—';
export const color = (v: string) =>
  ({
    failed: 'red',
    error: 'red',
    rejected: 'red',
    CRITICAL: 'red',
    HIGH: 'red',
    MEDIUM: 'yellow',
    pending: 'yellow',
    running: 'blue',
    queued: 'blue',
    success: 'green',
    completed: 'green',
    confirmed: 'green',
    approved: 'green',
    resolved: 'green',
    committed: 'green',
  })[v] || '';
export const useConsole = defineStore('console', () => {
  const language = ref(localStorage.language || 'zh');
  const dark = ref(localStorage.theme === 'dark');
  const t = (cn: string, en: string) => (language.value === 'en' ? en : cn);
  watch(
    [dark, language],
    () => {
      document.documentElement.classList.toggle('dark', dark.value);
      document.documentElement.lang = t('zh-CN', 'en');
      localStorage.theme = dark.value ? 'dark' : 'light';
      localStorage.language = language.value;
    },
    { immediate: true },
  );
  const auth = ref<Row>(JSON.parse(sessionStorage.getItem('auth') || '{}'));
  function save(data: Row) {
    auth.value = data;
    sessionStorage.setItem('auth', JSON.stringify(data));
  }
  const projects = ref<Row[]>([]),
    pid = ref(sessionStorage.pid || '');
  const project = computed(() => projects.value.find((p) => p.id === pid.value));
  const route = ref(location.hash.slice(1) || 'overview');
  window.addEventListener('hashchange', () => {
    route.value = location.hash.slice(1) || 'overview';
  });
  const page = computed(() => route.value.split('/')[0]!);
  const id = computed(() => route.value.split('/')[1] || '');
  function go(path: string) {
    location.hash = path;
  }
  function switchProject(value: string) {
    sessionStorage.pid = pid.value = value;
    go('overview');
  }
  function clear() {
    save({});
    projects.value = [];
    sessionStorage.removeItem('pid');
    pid.value = '';
    go('overview');
  }
  function error(e: unknown) {
    if (e instanceof Error && e.name !== 'AbortError')
      ElMessage.error({ message: e.message, duration: 5000, grouping: true });
  }
  async function run(fn: () => Promise<unknown>) {
    try {
      await fn();
    } catch (e) {
      error(e);
    }
  }
  let refresh: Promise<void> | undefined;
  async function http(
    path: string,
    method = 'GET',
    data?: unknown,
    signal?: AbortSignal,
    retry = true,
  ): Promise<Response> {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (auth.value.access_token) headers.Authorization = 'Bearer ' + auth.value.access_token;
    if (pid.value) headers['X-Project-ID'] = pid.value;
    const res = await fetch('/api' + path, { method, headers, body: JSON.stringify(data), signal });
    if (res.status === 401 && retry && auth.value.refresh_token && !path.startsWith('/auth/')) {
      const token = auth.value.refresh_token;
      refresh ??= request('/auth/refresh', 'POST', { refresh_token: token })
        .then((v) => {
          if (token === auth.value.refresh_token) save(v);
        })
        .catch((e) => {
          if (token === auth.value.refresh_token) clear();
          throw e;
        })
        .finally(() => {
          refresh = undefined;
        });
      await refresh;
      if (!signal?.aborted) return http(path, method, data, signal, false);
    }
    if (!res.ok) {
      const message = await res.json().catch(() => ({ detail: res.statusText }));
      throw Error(json(message.detail || message.message || message).slice(0, 360));
    }
    return res;
  }
  async function request(path: string, method = 'GET', data?: unknown, signal?: AbortSignal) {
    const res = await http(path, method, data, signal);
    return res.status === 204 ? null : res.json();
  }
  async function load() {
    const list: Row[] = await request('/projects');
    projects.value = list;
    if (!list.some((p) => p.id === pid.value))
      pid.value = list.find((p) => !p.archived)?.id || list[0]?.id || '';
  }
  async function download(path: string, name: string) {
    const blob = await (await http(path)).blob();
    const link = document.createElement('a');
    link.download = name;
    link.href = URL.createObjectURL(blob);
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
  }
  // 按 SSE 空行切分，避免网络分片截断 UTF-8 字符或事件
  async function stream(path: string, signal: AbortSignal, consume: (row: Row) => void) {
    const response = await http(path, 'GET', undefined, signal);
    const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
    let pending = '';
    while (!signal.aborted) {
      const { value, done } = await reader.read();
      if (done) break;
      const groups = (pending + value).split(/\r?\n\r?\n/);
      pending = groups.pop()!;
      for (const group of groups) {
        const data = group
          .split(/\r?\n/)
          .filter((s) => s.startsWith('data:'))
          .map((s) => s.slice(5).trim())
          .join('\n');
        if (data && data !== '[DONE]') consume(JSON.parse(data));
      }
    }
  }
  async function copy(text: string) {
    await navigator.clipboard.writeText(text);
    ElMessage.success(t('已复制', 'Copied'));
  }
  return {
    language,
    dark,
    t,
    auth,
    save,
    clear,
    projects,
    pid,
    project,
    page,
    id,
    go,
    switchProject,
    request,
    load,
    download,
    stream,
    run,
    error,
    copy,
  };
});
