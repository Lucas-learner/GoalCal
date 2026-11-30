import { test, expect } from '@playwright/test';

test('first-run tour: welcome → goal → schedule → calendar → today wrap-up', async ({ page }) => {
  const suffix = Date.now().toString();
  const email = `tour-${suffix}@example.test`;

  await page.goto('/_goalcal/register');
  await page.getByRole('textbox', { name: '用户名', exact: true }).fill(`tour_${suffix}`);
  await page.getByRole('textbox', { name: '邮箱', exact: true }).fill(email);
  await page.getByRole('textbox', { name: '密码（至少 6 位）', exact: true }).fill('Tour-2026-safe!');
  await page.getByRole('button', { name: '注册', exact: true }).click();
  await page.getByRole('textbox', { name: '用户名或邮箱', exact: true }).fill(email);
  await page.getByRole('textbox', { name: '密码', exact: true }).fill('Tour-2026-safe!');
  await page.getByRole('button', { name: '登录', exact: true }).click();

  // 幕 1：欢迎卡
  const welcome = page.getByRole('dialog', { name: '欢迎来到 GoalCal' });
  await expect(welcome).toBeVisible();
  await welcome.getByRole('button', { name: '创建我的第一个目标', exact: true }).click();

  // 幕 2：创建目标（无 LLM 时走模板草稿）
  await expect(page).toHaveURL(/\/app\/goals\/new/);
  await expect(page.getByText('第一步：描述你的目标')).toBeVisible();
  await page.locator('#new-goal-title-input').fill('两周内完成人生第一个 5 公里跑');
  await page.getByRole('button', { name: '生成草稿', exact: true }).click();

  const draftSave = page.getByRole('button', { name: '保存并安排第一步', exact: true });
  const calibrationGenerate = page.getByRole('button', { name: '生成草稿', exact: true });
  await expect(draftSave.or(calibrationGenerate).first()).toBeVisible({ timeout: 30000 });
  if (await calibrationGenerate.isVisible().catch(() => false)) {
    await calibrationGenerate.click();
  }
  await expect(draftSave).toBeVisible({ timeout: 30000 });
  await draftSave.click();

  // 排期：挑一个空档
  const proposalDialog = page.getByRole('dialog', { name: '选择时间' });
  await expect(proposalDialog).toBeVisible({ timeout: 30000 });
  await expect(page.getByText('挑一个空档')).toBeVisible();
  await proposalDialog.locator('.slot-btn').first().click();
  await expect(proposalDialog).toBeHidden();

  // 幕 3：日历
  await expect(page.getByText('第一步已经排进日历')).toBeVisible();
  await page.locator('.sidebar [data-tour="nav-calendar"]').click();
  await expect(page).toHaveURL(/\/app\/calendar/);
  const calendarTip = page.getByText('日历是你的时间全貌');
  await expect(calendarTip).toBeVisible();
  await page.getByRole('button', { name: '知道了', exact: true }).click();

  // 幕 4：回到今天，收尾卡
  await expect(page.getByText('最后：回到「今天」')).toBeVisible();
  await page.locator('.sidebar [data-tour="nav-today"]').click();
  const wrapUp = page.getByRole('dialog', { name: '准备就绪' });
  await expect(wrapUp).toBeVisible();
  await wrapUp.getByRole('button', { name: '完成', exact: true }).click();

  // 完成后状态持久化：刷新不再出现欢迎卡
  await page.reload();
  await expect(page.getByRole('dialog', { name: '欢迎来到 GoalCal' })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: '今天', exact: true })).toBeVisible();
});
