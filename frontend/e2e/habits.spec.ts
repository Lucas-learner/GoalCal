import { test, expect } from '@playwright/test';
import { DateTime } from 'luxon';

test('habits have a mobile entry and keep Today, Calendar and history in sync', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 760 });
  await page.goto('/_goalcal/login?next=/app/');
  await page.getByRole('textbox', { name: '用户名或邮箱', exact: true }).fill('preview');
  await page.getByRole('textbox', { name: '密码', exact: true }).fill('GoalCal-preview-2026!');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  const nav = page.getByRole('navigation', { name: '移动导航' });
  await expect(nav.getByRole('link')).toHaveText(['今天', '目标', '习惯', '日历', '设置']);
  await nav.getByRole('link', { name: '习惯', exact: true }).click();
  await expect(page.getByRole('heading', { name: '习惯', exact: true })).toBeVisible();
  await expect(nav.getByRole('link', { name: '习惯' })).toHaveAttribute('aria-current', 'page');
  expect(await nav.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);

  const title = `每日阅读 ${Date.now()}`;
  const empty = page.locator('.empty-state');
  await expect(empty.getByText('从一个想坚持的习惯开始')).toBeVisible();
  await empty.getByRole('link', { name: '+ 新习惯', exact: true }).click();
  await expect(page.getByRole('heading', { name: '你想坚持什么？', exact: true })).toBeVisible();
  const form = page.locator('form.goal-form');
  await form.getByLabel('名称', { exact: true }).fill(title);
  await form.getByRole('button', { name: '预览安排' }).click();
  await expect(form.getByText('安排预览', { exact: true })).toBeVisible();
  await form.getByRole('button', { name: '保存习惯' }).click();
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: '本周节奏' })).toBeVisible();
  await expect(page.locator('.habit-week-days [aria-current="date"]')).toContainText('待完成');
  await expect(page.locator('.habit-next')).toHaveCount(0);
  await expect(page.locator('.habit-section-heading').getByRole('button', { name: '安排时间', exact: true })).toBeVisible();
  await expect(page.getByText('习惯记录与补记')).toHaveCount(0);
  await expect(page.getByRole('link', { name: '← 返回习惯列表', exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  await page.getByRole('button', { name: '修改规则', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await form.getByLabel('预计时长（分钟）', { exact: true }).fill('35');
  await form.getByRole('button', { name: '保存修改' }).click();
  await expect(form).toHaveCount(0);

  await nav.getByRole('link', { name: '今天', exact: true }).click();
  const focusCard = page.locator('.focus-card');
  await expect(focusCard).toContainText('尚未安排时间');
  await expect(focusCard.getByRole('button', { name: '开始', exact: true })).toBeVisible();
  await expect(focusCard.getByRole('button', { name: '找时间', exact: true })).toBeVisible();
  await expect(page.locator('.habit-timeline-item').filter({ hasText: title }).getByRole('button', { name: `完成 ${title}`, exact: true })).toHaveCount(0);
  await focusCard.getByRole('button', { name: '完成', exact: true }).click();
  await expect(page.locator('.habit-timeline-item').filter({ hasText: title })).toContainText('已完成');
  const undo = page.getByRole('button', { name: '撤销', exact: true });
  await expect(undo).toBeVisible();
  await undo.click();
  await expect(focusCard.getByRole('button', { name: '完成', exact: true })).toBeVisible();

  await nav.getByRole('link', { name: '日历', exact: true }).click();
  await page.getByRole('button', { name: /尚未安排/ }).click();
  const backlogItem = page.locator('.backlog-item').filter({ hasText: title });
  await expect(backlogItem).toHaveCount(1);
  await backlogItem.getByRole('button', { name: '找时间 →' }).click();
  const details = page.getByRole('dialog');
  await expect(details).toHaveAccessibleName(title);
  await expect(details.getByRole('button', { name: '推荐空档', exact: true })).toBeVisible();
  await details.getByRole('button', { name: '返回', exact: true }).click();
  await details.getByRole('button', { name: '完成', exact: true }).click();
  await expect(page.getByText('习惯记录', { exact: true })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
});

test('the habit assistant opens a prefilled draft for a weekly routine', async ({ page }) => {
  await page.goto('/_goalcal/login?next=/app/');
  await page.getByRole('textbox', { name: '用户名或邮箱', exact: true }).fill('preview');
  await page.getByRole('textbox', { name: '密码', exact: true }).fill('GoalCal-preview-2026!');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await page.goto('/app/habits');
  await page.getByRole('button', { name: '问 GoalCal', exact: true }).click();
  await page.getByRole('textbox', { name: '向 GoalCal 助手发送消息' }).fill('我想每周跑三次步');
  await page.getByRole('button', { name: '发送消息' }).click();
  await expect(page.getByText('新习惯草稿')).toBeVisible();
  await expect(page.getByText('新目标草稿')).toHaveCount(0);
  await page.getByRole('button', { name: '编辑草稿' }).click();
  await expect(page).toHaveURL(/\/habits\/new$/);
  const form = page.locator('form.goal-form');
  await expect(form.getByLabel('名称', { exact: true })).toHaveValue('跑步');
  await expect(form.getByLabel('每周次数', { exact: true })).toHaveValue('3');
  await form.getByRole('button', { name: '预览安排' }).click();
  await expect(form.getByText('每周 3 次 · 每次 30 分钟')).toBeVisible();
  await form.getByRole('button', { name: '返回修改' }).click();
  await expect(form.getByLabel('每周次数', { exact: true })).toHaveValue('3');
  await form.getByRole('button', { name: '预览安排' }).click();
  await form.getByRole('button', { name: '保存习惯' }).click();
  await expect(page.getByRole('heading', { name: '跑步', exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/app\/habits\/\d+$/);
  const detailUrl = page.url();
  await expect(page.getByText('已完成 0 / 3 次', { exact: true })).toBeVisible();
  await expect(page.locator('.habit-week-days .habit-day')).toHaveCount(7);
  const weekHeader = page.locator('.habit-section-heading');
  await expect(weekHeader.getByRole('button')).toHaveText(['安排时间', '完成今天']);
  await weekHeader.getByRole('button', { name: '安排时间', exact: true }).click();
  await expect(page.getByRole('dialog', { name: '跑步' }).getByRole('button', { name: '推荐空档' })).toBeVisible();

  await page.goto('/app/today');
  const timeline = page.getByRole('region', { name: '今日时间线' });
  const row = timeline.locator('.habit-timeline-item .event-row').filter({ hasText: '跑步' });
  await expect(timeline.getByText('待安排', { exact: true })).toBeVisible();
  await expect(row).toContainText('本周 0/3 次');
  await expect(row).toContainText('30 分钟');
  await row.click();
  const session = page.getByRole('dialog', { name: '跑步' });
  await expect(session.getByRole('button', { name: '完成', exact: true })).toBeVisible();
  await session.getByRole('button', { name: '安排时间', exact: true }).click();
  await session.getByRole('button', { name: '自定义时间 →' }).click();
  await session.getByRole('button', { name: '保存安排' }).click();
  await expect(session).toHaveCount(0);
  await row.click();
  await session.getByRole('button', { name: '完成', exact: true }).click();
  await expect(row).toContainText('已完成');

  await page.goto(detailUrl);
  await expect(page.getByText('已完成 1 / 3 次', { exact: true })).toBeVisible();
  await expect(page.locator('.habit-week-days [aria-current="date"]')).toContainText('已完成');
});

test('Calendar creates a timed habit and edits only the selected session', async ({ page }) => {
  await page.goto('/_goalcal/login?next=/app/');
  await page.getByRole('textbox', { name: '用户名或邮箱', exact: true }).fill('preview');
  await page.getByRole('textbox', { name: '密码', exact: true }).fill('GoalCal-preview-2026!');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await page.goto('/app/calendar');
  const today = await page.request.get('/api/v1/today');
  expect(today.ok()).toBe(true);
  const { date } = await today.json();
  const tomorrow = new Date(`${date}T12:00:00Z`);
  tomorrow.setUTCDate(tomorrow.getUTCDate() + 1);
  const scheduledDate = tomorrow.toISOString().slice(0, 10);
  await page.getByRole('button', { name: '+ 新日程', exact: true }).click();
  let dialog = page.getByRole('dialog');
  await dialog.getByLabel('开始', { exact: true }).fill(`${scheduledDate}T18:00`);
  await dialog.getByLabel('结束', { exact: true }).fill(`${scheduledDate}T18:30`);
  await dialog.getByRole('button', { name: '新习惯', exact: true }).click();
  dialog = page.getByRole('dialog');
  const title = `晚间阅读 ${Date.now()}`;
  await dialog.getByLabel('名称', { exact: true }).fill(title);
  await expect(dialog.getByLabel('开始日期')).toHaveValue(scheduledDate);
  await expect(dialog.getByLabel('默认时间（可选）')).toHaveValue('18:00');
  await dialog.getByRole('button', { name: '预览安排' }).click();
  await dialog.getByRole('button', { name: '保存习惯' }).click();
  await expect(dialog).toHaveCount(0);
  await page.getByRole('button', { name: '日', exact: true }).click();
  await page.getByLabel('跳转日期').fill(scheduledDate);
  const block = page.locator('.gc-ev-habit').filter({ hasText: title });
  await expect(block).toContainText('18:00');
  await block.click();
  await dialog.getByRole('button', { name: '调整时间', exact: true }).click();
  await dialog.getByRole('button', { name: '自定义时间 →', exact: true }).click();
  await dialog.getByLabel('开始时间（可选）').fill('19:00');
  await dialog.getByRole('button', { name: '保存安排' }).click();
  await expect(block).toContainText('19:00');
  await page.getByRole('button', { name: '下一天', exact: true }).click();
  await expect(block).toContainText('18:00');
});

test('Calendar schedules a weekly habit by dragging the unscheduled card', async ({ page }) => {
  await page.goto('/_goalcal/login?next=/app/habits/new');
  await page.getByRole('textbox', { name: '用户名或邮箱', exact: true }).fill('preview');
  await page.getByRole('textbox', { name: '密码', exact: true }).fill('GoalCal-preview-2026!');
  await page.getByRole('button', { name: '登录', exact: true }).click();

  const today = await page.request.get('/api/v1/today');
  expect(today.ok()).toBe(true);
  const { date } = await today.json();
  const week = DateTime.fromISO(date, { zone: 'Asia/Shanghai' }).startOf('week').plus({ weeks: 1 });
  const tuesday = week.plus({ days: 1 }).toISODate()!;
  const title = `每周游泳 ${Date.now()}`;

  const form = page.locator('form.goal-form');
  await form.getByLabel('名称', { exact: true }).fill(title);
  await form.getByRole('button', { name: '每周几次', exact: true }).click();
  await form.getByText('时间与关联目标', { exact: true }).click();
  await form.getByLabel('开始日期').fill(week.toISODate()!);
  await form.getByRole('button', { name: '预览安排' }).click();
  await form.getByRole('button', { name: '保存习惯' }).click();
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();

  await page.goto(`/app/calendar?date=${tuesday}`);
  const card = page.locator('aside.backlog .backlog-item').filter({ hasText: title });
  await expect(card).toContainText('0/3 次');
  await card.getByRole('button', { name: '找时间 →' }).click();
  await expect(page.getByRole('dialog', { name: title })).toBeVisible();
  await page.keyboard.press('Escape');

  const timeSlot = page.locator('.fc-timegrid-slot-lane[data-time="10:00:00"]');
  await timeSlot.scrollIntoViewIfNeeded();
  const column = page.locator(`.fc-timegrid-col[data-date="${tuesday}"]`);
  const [source, day, slot] = await Promise.all([
    card.getByText(title, { exact: true }).boundingBox(),
    column.boundingBox(),
    timeSlot.boundingBox(),
  ]);
  if (!source || !day || !slot) throw new Error('The habit card and Tuesday time slot must be visible');

  await page.mouse.move(source.x + source.width / 2, source.y + source.height / 2);
  await page.mouse.down();
  await page.mouse.move(day.x + day.width / 2, slot.y + slot.height / 2, { steps: 12 });
  await page.mouse.up();

  await expect(column.locator('.gc-ev-habit').filter({ hasText: title })).toContainText('10:00');
  await expect(card).toBeVisible();
});
