import { randomBytes, randomUUID } from 'node:crypto';
import type { APIRequestContext } from '@playwright/test';
export async function seed(api: APIRequestContext) {
  const email = 'audit-' + randomBytes(5).toString('hex') + '@example.org',
    password = 'Ap7!' + randomBytes(8).toString('hex');
  const headers: Record<string, string> = {};
  async function post(path: string, data: unknown) {
    const response = await api.post('/api/' + path, { headers, data });
    if (!response.ok()) throw Error(path + ' ' + response.status());
    return response.json();
  }
  headers.Authorization =
    'Bearer ' + (await post('auth/register', { email, password })).access_token;
  headers['X-Project-ID'] = (await post('projects', { name: 'AegisOps · Demo' })).id;
  const names = [
    'Redis 内存诊断',
    '订单状态查询',
    '知识库检索',
    '服务健康检查',
    '异常调用调查',
    'Token 预算分析',
    '日志摘要',
  ];
  for (let i = 6; i >= 0; i--) {
    const trace_id = randomUUID(),
      span_id = randomUUID(),
      tool = randomUUID(),
      model = randomUUID();
    const failed = i === 2 || i === 5;
    const start = Date.now() - 5000 - i * 8000;
    const events = [
      'task_started',
      'tool_started',
      'tool_completed',
      'llm_started',
      'llm_completed',
      failed ? 'task_failed' : 'task_completed',
    ].map((event_type, n) => {
      const root = n === 0 || n === 5,
        fetch = n === 1 || n === 2;
      return {
        trace_id,
        span_id: root ? span_id : fetch ? tool : model,
        parent_span_id: root ? null : span_id,
        event_id: randomUUID(),
        sequence: n + 1,
        event_type,
        timestamp: new Date(
          start + [0, 45, 315, 342, 1050 + i * 120, 1150 + i * 120][n]!,
        ).toISOString(),
        input: n === 1 ? { source: 'demo' } : {},
        output: n === 2 ? { matches: 3 } : {},
        metadata: { agent: 'AegisOps Demo' },
        status: event_type.endsWith('started')
          ? 'running'
          : n === 5 && failed
            ? 'failed'
            : 'success',
        tool_name: root ? names[i] : fetch ? 'lookup_metrics' : 'summarize',
        latency_ms: n === 5 ? 1150 + i * 120 : 0,
        token_usage: n === 4 ? { total_tokens: 873 + i * 50, cost: 0.004 } : {},
      };
    });
    await post('events', { events });
    if (!i && process.env.CHAIN_E2E) await post('traces/' + trace_id + '/commit', {});
  }
  return { DEMO_EMAIL: email, DEMO_PASSWORD: password };
}
