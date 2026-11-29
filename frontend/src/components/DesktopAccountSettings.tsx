import { useState, type FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { DesktopAccount } from '../api/types';
import { useI18n } from '../i18n';
import { ErrorBanner } from './StateFeedback';
import { AdminConsoleIcon, LogOutIcon } from './Icons';

export const desktopAccountKey = ['desktop', 'account'] as const;
export const desktopModelKey = ['desktop', 'model'] as const;

export function useDesktopAccount() {
  return useQuery({
    queryKey: desktopAccountKey,
    queryFn: api.getDesktopAccount,
    refetchInterval: 20_000,
    refetchOnWindowFocus: 'always',
  });
}

export function DesktopHostedNotice() {
  const { t } = useI18n();
  const { data: account } = useDesktopAccount();
  const unavailable = Boolean(account?.username && account.mode === 'managed' && account.status !== 'available');
  const model = useQuery({
    queryKey: desktopModelKey,
    queryFn: api.getDesktopModel,
    enabled: unavailable,
  });
  if (!unavailable) return null;

  const reconnect = account?.status === 'session_expired';
  const reason = reconnect
    ? t('GoalCal 登录已过期。', 'Your GoalCal session expired.')
    : account?.status === 'quota_exhausted'
      ? t('服务器 AI 今日额度已用完。', 'Today’s hosted AI quota has been used.')
      : t('暂时无法使用服务器 AI。', 'Hosted AI is currently unavailable.');
  const next = model.isPending && !model.isError
    ? ''
    : model.data?.configured
      ? t('应用会尝试使用你保存的 API Key。', 'The app will try your saved API key.')
      : t('配置自己的 API Key 后可继续使用 AI。', 'Set up your own API key to continue using AI.');
  return (
    <div className="status-banner" role="status">
      <div className="status-banner-body">{reason} {next}</div>
      <Link className="btn small" to={reconnect ? '/settings' : '/settings?section=ai'}>
        {reconnect ? t('重新登录', 'Sign in again') : t('打开 AI 设置', 'Open AI settings')}
      </Link>
    </div>
  );
}

export function DesktopAccountSettings({ onComplete }: { onComplete?: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const query = useDesktopAccount();
  const account = query.data;
  const [showSignIn, setShowSignIn] = useState(false);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  async function run(action: () => Promise<DesktopAccount>) {
    setBusy(true);
    setError(null);
    await queryClient.cancelQueries({ queryKey: desktopAccountKey });
    try {
      const updated = await action();
      queryClient.setQueryData(desktopAccountKey, updated);
      setPassword('');
      setShowSignIn(false);
      if (updated.username) onComplete?.();
    } catch (failure) {
      setError(failure instanceof Error ? failure : new Error(t('操作失败。', 'Action failed.')));
    } finally {
      setBusy(false);
    }
  }

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(() => api.signInDesktop({ username: username.trim(), password }));
  }

  return (
    <section className="settings-section" aria-label={t('GoalCal 账号', 'GoalCal account')}>
      <div className="settings-section-title">{t('GoalCal 账号', 'GoalCal account')}</div>
      <ErrorBanner error={error ?? query.error} onRetry={query.isError ? () => void query.refetch() : undefined} />
      {account?.username && account.status !== 'session_expired' ? (
        <>
          <div className="card-flat settings-card">
            <div className="setting-row">
              <div className="setting-name">{t('已登录账号', 'Signed-in account')}</div>
              <strong className="setting-control desktop-account-name">{account.username}</strong>
            </div>
            <div className="setting-row">
              <div className="setting-name">{t('邮箱', 'Email')}</div>
              <div className="setting-control desktop-account-name">{account.email || t('未绑定', 'Not set')}</div>
            </div>
          </div>
          <div className="settings-account-actions">
            {account.can_manage ? (
              <a className="settings-action" href="https://goalcal.zhang.sarl/admin/">
                <AdminConsoleIcon />
                <span>{t('管理后台', 'Admin console')}</span>
              </a>
            ) : null}
            <button type="button" className="settings-action settings-logout-btn"
              disabled={busy} onClick={() => void run(api.signOutDesktop)}>
              <LogOutIcon />
              <span>{t('退出登录', 'Log out')}</span>
            </button>
          </div>
        </>
      ) : showSignIn ? (
        <form className="card-flat sync-card" onSubmit={signIn}>
          <div className="setting-row">
            <label className="setting-name" htmlFor="desktop-username">{t('用户名或邮箱', 'Username or email')}</label>
            <input id="desktop-username" className="input setting-control" value={username} autoComplete="username"
              onChange={(event) => setUsername(event.target.value)} maxLength={256} disabled={busy} required />
          </div>
          <div className="setting-row">
            <label className="setting-name" htmlFor="desktop-password">{t('密码', 'Password')}</label>
            <input id="desktop-password" className="input setting-control" type="password" value={password} autoComplete="current-password"
              onChange={(event) => setPassword(event.target.value)} maxLength={256} disabled={busy} required />
          </div>
          <div className="actions">
            <button type="submit" className="btn primary" disabled={busy}>{t('登录 GoalCal', 'Sign in to GoalCal')}</button>
            <a className="btn" href="https://goalcal.zhang.sarl/_goalcal/register">{t('创建账号', 'Create account')}</a>
          </div>
        </form>
      ) : (
        <div className="settings-account-actions">
          <button type="button" className="settings-action" disabled={query.isLoading} onClick={() => {
            setUsername(account?.username ?? '');
            setShowSignIn(true);
          }}>{account?.username ? t('重新登录', 'Sign in again') : t('登录 GoalCal', 'Sign in to GoalCal')}</button>
          {account?.username ? (
            <button type="button" className="settings-action settings-logout-btn" disabled={busy}
              onClick={() => void run(api.signOutDesktop)}>
              <LogOutIcon />
              <span>{t('退出登录', 'Log out')}</span>
            </button>
          ) : null}
        </div>
      )}
    </section>
  );
}
