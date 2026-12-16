import { seed } from './seed';
import { test, expect, type Page } from '@playwright/test';
import { randomBytes, randomUUID } from 'node:crypto';
import { mkdir } from 'node:fs/promises';
const shots = '../docs/screenshots';
async function capture(page: Page, name: string) {
  if (!process.env.SCREENSHOTS) return;
  await mkdir(shots, { recursive: true });
  await page.mouse.move(0, 0);
  await expect(page.locator('.el-message').first()).not.toBeVisible();
  await page.screenshot({
    animations: 'disabled',
    path: shots + '/' + name + '.png',
    fullPage: true,
  });
}
test('authentication page, locale and mobile layout', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: '登录控制台' })).toBeVisible();
  await capture(page, 'login');
  await page.locator('[aria-label=Language]').click();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByText('Create account').click();
  await expect(page.getByRole('heading', { name: 'Create account' })).toBeVisible();
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(390);
});
test('register, create and edit project, change theme, issue and revoke key, sign in', async ({
  page,
}) => {
  const email = 'web-' + randomBytes(5).toString('hex') + '@example.org';
  const password = 'Ap7!' + randomBytes(8).toString('hex');
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto('/');
  await page.getByText('立即注册').click();
  await expect(page.locator('[name=registration_code]')).toHaveCount(0);
  await page.locator('[name=email]').fill('wrong-email');
  await page.locator('form .primary').click();
  await expect(page.getByRole('alert')).toContainText('请输入有效邮箱');
  await page.locator('[name=email]').fill(email);
  await page.locator('[name=password]').fill('abcdefgh');
  await page.locator('form .primary').click();
  await expect(page.getByRole('alert')).toContainText('至少包含两类');
  async function auth() {
    await page.locator('[name=email]').fill(email);
    await page.locator('[name=password]').fill(password);
    await page.locator('form .primary').click();
  }
  await auth();
  await page.getByText('新建项目').click();
  await page.locator('input[name=name]').fill('Observability');
  await page.getByText('确认保存').click();
  await expect(page.locator('h1')).toHaveText('概览');
  await page.getByTitle('切换主题').click();
  await expect(page.locator('html')).toHaveClass(/dark/);
  await page.getByTitle('切换主题').click();
  await page.locator('nav a[href="#projects"]').click();
  await page.getByText('编辑', { exact: true }).click();
  await page.locator('input[name=name]').fill('Agent Sandbox');
  await page.getByText('确认保存').click();
  await expect(page.locator('h3')).toContainText('Agent Sandbox');
  await page.locator('nav a[href="#keys"]').click();
  await page.getByText('新建API Key').click();
  await page.locator('input[name=name]').fill('Browser Test');
  await page.getByText('确认保存').click();
  await expect(page.getByText('密钥仅展示一次')).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByText('撤销', { exact: true }).click();
  await page.getByText('继续', { exact: true }).click();
  await expect(page.getByText('已撤销')).toBeVisible();
  await page.getByTitle('退出').click();
  await auth();
  await expect(page.locator('h1')).toHaveText('概览');
  expect(errors).toEqual([]);
});
test('inspect seeded project across console', async ({ page }) => {
  const { DEMO_EMAIL, DEMO_PASSWORD } = process.env.SEED_E2E
    ? await seed(page.request)
    : process.env;
  test.skip(!DEMO_EMAIL || !DEMO_PASSWORD, 'Requires seeded local project');
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto('/');
  await page.locator('[name=email]').fill(DEMO_EMAIL!);
  await page.locator('[name=password]').fill(DEMO_PASSWORD!);
  await page.locator('form .primary').click();
  await expect(page.locator('tbody tr').first()).toBeVisible();
  await expect(page.locator('canvas').first()).toBeVisible();
  await page.waitForTimeout(1200);
  await capture(page, 'overview');
  await page.locator('tbody tr').first().click();
  await expect(page.locator('.event').first()).toBeVisible();
  await page.locator('.event').nth(2).click();
  await capture(page, 'trace');
  for (const route of [
    'traces',
    'live',
    'analytics',
    'audit',
    'approvals',
    'policies',
    'anomalies',
    'reports',
    'blockchain',
    'merkle',
    'verification',
    'keys',
    'settings',
  ]) {
    await page.locator('nav a[href="#' + route + '"]').click();
    await expect(page.locator('nav .active')).toHaveAttribute('href', '#' + route);
    if (process.env.CHAIN_E2E && route === 'merkle') {
      const nodes = page.locator('.tree [role=button]');
      await expect(nodes.first()).toBeVisible();
      await nodes.nth(1).click();
      await capture(page, route);
    }
    if (process.env.CHAIN_E2E && route === 'verification') {
      await page.getByText('开始校验').click();
      await expect(page.locator('.content details')).toBeVisible();
      await capture(page, route);
    }
  }
  expect(errors).toEqual([]);
});

test('approve bound action, resume once and inspect audit evidence', async ({ page }) => {
  test.skip(!process.env.AUDIT_E2E, 'Requires local audit agent and MCP');
  const email = 'review-' + randomBytes(5).toString('hex') + '@example.org';
  const password = 'Ap7!' + randomBytes(8).toString('hex');
  const headers: Record<string, string> = {};
  const post = async (path: string, data: unknown) => {
    const res = await page.request.post('/api/' + path, { headers, data });
    expect(res.status(), path).toBe(200);
    return res.json();
  };
  headers.Authorization =
    'Bearer ' + (await post('auth/register', { email, password })).access_token;
  headers['X-Project-ID'] = (await post('projects', { name: 'Refund Sandbox' })).id;
  await page.goto('/');
  await page.locator('[name=email]').fill(email);
  await page.locator('[name=password]').fill(password);
  await page.locator('form .primary').click();
  await page.locator('nav a[href="#policies"]').click();
  await page.getByText('新建策略').click();
  await page.locator('input[name=name]').fill('退款人工确认');
  await page.getByPlaceholder('refund_order').fill('refund_order');
  await page.locator('textarea').fill('{"amount_gt":100}');
  await page.getByText('确认保存').click();
  await expect(page.locator('.card h3')).toContainText('退款人工确认');
  const trace_id = randomUUID(),
    span_id = randomUUID();
  const event = {
    trace_id,
    span_id,
    event_id: randomUUID(),
    sequence: 1,
    event_type: 'task_started',
    timestamp: new Date().toISOString(),
    status: 'running',
    tool_name: '订单 10086 退款审批',
  };
  await post('events', { events: [event] });
  const action = { trace_id, tool_name: 'refund_order', input: { amount: 500, order_id: '10086' } };
  const request = await post('control', action);
  expect(request.decision).toBe('pending');
  await page.locator('nav a[href="#approvals"]').click();
  await page.getByRole('button', { name: '通过', exact: true }).click();
  await page.locator('textarea').fill('模拟订单已核对');
  await page.getByText('确认保存').click();
  await expect(page.locator('article').getByText('approved', { exact: true })).toBeVisible();
  const resume = { ...action, approval_id: request.approval_id };
  expect((await post('control', resume)).decision).toBe('allow');
  expect((await post('control', resume)).decision).toBe('deny');
  await post('events', {
    events: [
      {
        ...event,
        event_id: randomUUID(),
        sequence: 2,
        event_type: 'task_completed',
        status: 'success',
        timestamp: new Date().toISOString(),
      },
    ],
  });
  if (process.env.CHAIN_E2E) await post('traces/' + trace_id + '/commit', {});
  await page.locator('nav a[href="#live"]').click();
  await expect(page.locator('summary').first()).toBeVisible();
  await page.locator('details').first().locator('summary').click();
  await page.locator('details a').first().click();
  await page.locator('#actions a.primary').click();
  await page.locator('textarea').fill('核验订单退款的审批记录和执行完整性');
  await page.getByRole('button', { name: '发送' }).click();
  await expect(page.getByText('引用证据')).toBeVisible({ timeout: 65000 });
  await expect(page.locator('summary').filter({ hasText: 'get_approval_history' })).toBeVisible();
  await capture(page, 'audit');
  await page.locator('.citation').filter({ hasText: 'get_approval_history' }).click();
  await expect(page.locator('details[open] pre')).toContainText('consumed');
  await page.locator('nav a[href="#reports"]').click();
  for (const f of ['PDF', 'JSON', 'MD']) {
    const finished = page.waitForEvent('download');
    await page.getByRole('button', { name: f, exact: true }).first().click();
    const file = await finished;
    expect(file.suggestedFilename()).toMatch(new RegExp('[.]' + f.toLowerCase() + '$'));
    expect(await file.failure()).toBeNull();
  }
});
