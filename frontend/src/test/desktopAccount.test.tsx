import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../api/client';
import { DesktopHostedNotice } from '../components/DesktopAccountSettings';
import { I18nProvider } from '../i18n';
import { SettingsPage } from '../pages/SettingsPage';
import { AppStateProvider } from '../state/AppStateContext';

function renderNotice() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <I18nProvider>
          <DesktopHostedNotice />
        </I18nProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Desktop hosted AI outage', () => {
  it('offers the personal API settings when hosted AI is unavailable', async () => {
    vi.spyOn(api, 'getDesktopAccount').mockResolvedValue({ username: 'alice', mode: 'managed', status: 'offline' });
    vi.spyOn(api, 'getDesktopModel').mockResolvedValue({ configured: false, base_url: '', model: '' });
    renderNotice();

    expect(await screen.findByText(/配置自己的 API Key 后可继续使用 AI/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '打开 AI 设置' })).toHaveAttribute('href', '/settings?section=ai');
  });

  it('reports fallback to an existing key when an account reaches its quota', async () => {
    vi.spyOn(api, 'getDesktopAccount').mockResolvedValue({ username: 'alice', mode: 'managed', status: 'quota_exhausted' });
    vi.spyOn(api, 'getDesktopModel').mockResolvedValue({ configured: true, base_url: 'https://example.test', model: 'local' });
    renderNotice();

    expect(await screen.findByText(/应用会尝试使用你保存的 API Key/)).toHaveTextContent('服务器 AI 今日额度已用完');
  });
});

describe('Desktop settings sections', () => {
  it('keeps sign-in in General and opens it from the separate AI section', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'getDesktopAccount').mockResolvedValue({ username: '', mode: 'personal', status: 'signed_out' });
    vi.spyOn(api, 'getDesktopModel').mockResolvedValue({ configured: false, base_url: '', model: '' });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/settings?section=ai']}>
          <I18nProvider>
            <AppStateProvider>
              <SettingsPage user={{ id: 1, name: 'local', timezone: 'UTC', desktop: true }} />
            </AppStateProvider>
          </I18nProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByLabelText('API Key')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '登录 GoalCal' })).toBeNull();
    await user.click(await screen.findByRole('link', { name: '前往通用以登录并使用服务器 AI' }));
    await user.click(await screen.findByRole('button', { name: '登录 GoalCal' }));
    expect(screen.getByLabelText('邮箱')).toBeInTheDocument();
    expect(screen.getByLabelText('6 位验证码')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '发送验证码' })).toBeInTheDocument();
    expect(screen.queryByLabelText('API Key')).toBeNull();

    const sendSpy = vi.spyOn(api, 'sendDesktopCode').mockResolvedValue({
      ok: true,
      email: 'alice@example.test',
      expires_in: 600,
      cooldown: 60,
    });
    const signInSpy = vi.spyOn(api, 'signInDesktop').mockResolvedValue({
      username: 'alice',
      email: 'alice@example.test',
      mode: 'managed',
      status: 'available',
    });

    await user.type(screen.getByLabelText('邮箱'), 'alice@example.test');
    await user.click(screen.getByRole('button', { name: '发送验证码' }));
    expect(sendSpy).toHaveBeenCalledWith({ email: 'alice@example.test' });
    expect(await screen.findByText(/验证码已发送至邮箱/)).toBeInTheDocument();

    await user.type(screen.getByLabelText('6 位验证码'), '123456');
    await user.click(screen.getByRole('button', { name: '登录 GoalCal' }));
    expect(signInSpy).toHaveBeenCalledWith(expect.objectContaining({
      email: 'alice@example.test',
      code: '123456',
    }));
    expect(await screen.findByText('alice@example.test')).toBeInTheDocument();
  });

  it('displays the signed-in account email in General settings', async () => {
    vi.spyOn(api, 'getDesktopAccount').mockResolvedValue({
      username: 'alice',
      email: 'alice@example.test',
      mode: 'managed',
      status: 'available',
    });
    vi.spyOn(api, 'getDesktopModel').mockResolvedValue({ configured: false, base_url: '', model: '' });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/settings']}>
          <I18nProvider>
            <AppStateProvider>
              <SettingsPage user={{ id: 1, name: 'local', timezone: 'UTC', desktop: true }} />
            </AppStateProvider>
          </I18nProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByText('alice')).toBeInTheDocument();
    expect(screen.getByText('alice@example.test')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'GitHub ↗' })).toHaveAttribute('href', 'https://github.com/Lucas-learner/GoalCal');
    expect(screen.getByRole('link', { name: '检查更新 ↗' })).toHaveAttribute('href', 'https://github.com/Lucas-learner/GoalCal/releases');
  });
});
