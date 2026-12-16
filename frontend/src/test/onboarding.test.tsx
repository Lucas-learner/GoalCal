import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AppContent, createAppQueryClient } from '../App';
import { AppStateProvider } from '../state/AppStateContext';

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const ME_PENDING = {
  id: 1,
  name: 'New User',
  email: 'new@example.com',
  timezone: 'Asia/Shanghai',
  lang: 'zh',
  onboarding: '',
};

const EMPTY_TODAY = {
  date: '2026-11-30',
  timezone: 'Asia/Shanghai',
  next: null,
  habit_next: null,
  execution: null,
  events: [],
  recovery: [],
  habits: { items: [], weeks: [] },
};

interface MockOptions {
  onboarding?: string;
  goals?: unknown[];
  habits?: unknown[];
}

function mockFetch({ onboarding = '', goals = [], habits = [] }: MockOptions = {}) {
  const patchPayloads: string[] = [];
  const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
    const url = typeof input === 'string' ? input : input.toString();
    const method = init?.method ?? 'GET';
    if (url === '/api/v1/me' && method === 'GET') {
      return jsonResponse({ ...ME_PENDING, onboarding });
    }
    if (url === '/api/v1/me' && method === 'PATCH') {
      const body = String(init?.body ?? '');
      patchPayloads.push(body);
      const parsed = JSON.parse(body) as { onboarding?: string };
      return jsonResponse({ ...ME_PENDING, onboarding: parsed.onboarding ?? onboarding });
    }
    if (url.startsWith('/api/v1/goals')) {
      return jsonResponse({ goals });
    }
    if (url.startsWith('/api/v1/habits')) {
      return jsonResponse({ habits });
    }
    if (url === '/api/v1/today') {
      return jsonResponse(EMPTY_TODAY);
    }
    return jsonResponse({}, 404);
  });
  vi.stubGlobal('fetch', fetchMock);
  return { fetchMock, patchPayloads };
}

function renderApp(initialPath = '/') {
  const qc = createAppQueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <AppStateProvider>
        <MemoryRouter initialEntries={[initialPath]}>
          <AppContent />
        </MemoryRouter>
      </AppStateProvider>
    </QueryClientProvider>,
  );
}

describe('Onboarding tour', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('shows the welcome card for a pending user with no goals and starts the flow', async () => {
    mockFetch();
    renderApp();

    const heading = await screen.findByText('欢迎来到 GoalCal');
    expect(heading).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: '创建我的第一个目标' }));

    // Lands on the new-goal page; welcome card is replaced by the first coachmark.
    await screen.findByText('你想实现什么？');
    expect(screen.queryByText('欢迎来到 GoalCal')).not.toBeInTheDocument();
    const coachmark = await screen.findByText('第一步：描述你的目标', {}, { timeout: 2000 });
    expect(coachmark).toBeInTheDocument();
  });

  it('dismisses the tour via 先自己看看 and persists dismissed', async () => {
    const { patchPayloads } = mockFetch();
    renderApp();

    await screen.findByText('欢迎来到 GoalCal');
    await userEvent.click(screen.getByRole('button', { name: '先自己看看' }));

    expect(screen.queryByText('欢迎来到 GoalCal')).not.toBeInTheDocument();
    await waitFor(() => {
      expect(patchPayloads.some((body) => body.includes('"onboarding":"dismissed"'))).toBe(true);
    });
  });

  it('does not show the welcome card when the user already has goals', async () => {
    mockFetch({ goals: [{ id: 1, title: '已有目标' }] });
    renderApp();

    await screen.findAllByText('今天');
    await waitFor(() => new Promise((resolve) => setTimeout(resolve, 400)));
    expect(screen.queryByText('欢迎来到 GoalCal')).not.toBeInTheDocument();
  });

  it('does not show the welcome card when onboarding is already done', async () => {
    const { fetchMock } = mockFetch({ onboarding: 'done' });
    renderApp();

    await screen.findAllByText('今天');
    expect(screen.queryByText('欢迎来到 GoalCal')).not.toBeInTheDocument();
    // Goals/habits probes stay disabled once the tour is settled.
    await waitFor(() => new Promise((resolve) => setTimeout(resolve, 200)));
    const requested = fetchMock.mock.calls.map(([input]) => String(input));
    expect(requested.some((url) => url.startsWith('/api/v1/goals'))).toBe(false);
  });

  it('replays the interactive first-goal flow from Settings when the user has no goals', async () => {
    mockFetch({ onboarding: 'dismissed', goals: [] });
    renderApp('/settings');

    const replayBtn = await screen.findByRole('button', { name: '重新观看' });
    await userEvent.click(replayBtn);

    await screen.findByText('欢迎来到 GoalCal');
    await userEvent.click(screen.getByRole('button', { name: '创建我的第一个目标' }));

    await screen.findByText('你想实现什么？');
    expect(await screen.findByText('第一步：描述你的目标', {}, { timeout: 2000 })).toBeInTheDocument();
  });

  it('replays the 4-step walkthrough from Settings when the user already has goals', async () => {
    mockFetch({ onboarding: 'done', goals: [{ id: 1, title: '已有目标' }] });
    renderApp('/settings');

    const replayBtn = await screen.findByRole('button', { name: '重新观看' });
    await userEvent.click(replayBtn);

    expect(await screen.findByText('1/4 · 从「今天」开始')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '下一步' }));
    expect(await screen.findByText('2/4 · 目标拆解')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '上一步' }));
    expect(await screen.findByText('1/4 · 从「今天」开始')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '下一步' }));
    await userEvent.click(screen.getByRole('button', { name: '下一步' }));
    expect(await screen.findByText('3/4 · 弹性习惯')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '下一步' }));
    expect(await screen.findByText('4/4 · 日历排期与同步')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '完成' }));
    expect(screen.queryByText('4/4 · 日历排期与同步')).not.toBeInTheDocument();
  });
});
