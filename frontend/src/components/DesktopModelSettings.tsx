import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { DesktopModelSettings as ModelSettings } from '../api/types';
import { useI18n } from '../i18n';
import { desktopAccountKey, desktopModelKey, useDesktopAccount } from './DesktopAccountSettings';
import { ErrorBanner, SkeletonCard } from './StateFeedback';

export function DesktopModelSettings({ onComplete }: { onComplete?: () => void }) {
  const { t } = useI18n();
  const query = useQuery({ queryKey: desktopModelKey, queryFn: api.getDesktopModel });

  return (
    <section className="settings-section" aria-label={t('AI 模型', 'AI model')}>
      {onComplete
        ? <h1>{t('设置你的 AI 服务', 'Set up your AI provider')}</h1>
        : <div className="settings-section-title">{t('AI 模型', 'AI model')}</div>}
      {onComplete ? null : <DesktopAISource configured={Boolean(query.data?.configured)} />}
      <p className="settings-section-copy">
        {t(
          '填写支持 Chat Completions 和 JSON 模式的 OpenAI 兼容服务。使用 AI 时，相关内容会发送到你配置的服务。未配置时仍可以用 GoalCal 管理计划。',
          'Use an OpenAI-compatible service that supports Chat Completions and JSON mode. AI requests send relevant content to your chosen service. Planning works without an API key.',
        )}
      </p>
      {query.isError ? <ErrorBanner error={query.error} onRetry={() => void query.refetch()} /> : null}
      {query.data ? <ModelForm config={query.data} onComplete={onComplete} /> : null}
      {query.isLoading ? <SkeletonCard /> : null}
    </section>
  );
}

function DesktopAISource({ configured }: { configured: boolean }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const accountQuery = useDesktopAccount();
  const account = accountQuery.data;
  const signedIn = Boolean(account?.username && account.status !== 'session_expired');
  const source = useMutation({
    mutationFn: api.setDesktopAIMode,
    onMutate: () => queryClient.cancelQueries({ queryKey: desktopAccountKey }),
    onSuccess: (updated) => queryClient.setQueryData(desktopAccountKey, updated),
  });

  return (
    <div className="card-flat settings-card sync-card desktop-ai-source" aria-label={t('AI 来源', 'AI source')}>
      <div className="setting-name">{t('AI 来源', 'AI source')}</div>
      <ErrorBanner error={source.error ?? accountQuery.error} />
      {accountQuery.isLoading ? <p className="settings-section-copy">{t('正在加载', 'Loading')}</p> : signedIn ? (
        <>
          <div className="actions">
            <button type="button" className={account?.mode === 'managed' ? 'btn primary' : 'btn'}
              aria-pressed={account?.mode === 'managed'}
              disabled={source.isPending} onClick={() => {
                if (account?.mode !== 'managed') source.mutate('managed');
              }}>
              {t('服务器 AI', 'Hosted AI')}
            </button>
            <button type="button" className={account?.mode === 'personal' ? 'btn primary' : 'btn'}
              aria-pressed={account?.mode === 'personal'}
              disabled={source.isPending || !configured} onClick={() => {
                if (account?.mode !== 'personal') source.mutate('personal');
              }}>
              {t('自己的 API Key', 'My API key')}
            </button>
          </div>
          <p className="settings-section-copy">
            {account?.mode === 'managed'
              ? t(
                'AI 请求会发往 GoalCal 服务器。服务器不可用时，会尝试使用已保存的个人 API Key。',
                'AI requests go to GoalCal’s server. If it is unavailable, the app tries your saved API key.',
              )
              : t('AI 请求会发往你配置的服务。', 'AI requests go to your chosen service.')}
          </p>
        </>
      ) : (
        <>
          <p className="settings-section-copy">
            {configured
              ? t('当前使用自己的 API Key。', 'Your personal API key is active.')
              : t('配置个人 API Key 后即可使用 AI。', 'Save a personal API key to use AI.')}
          </p>
          <Link className="btn small" to="/settings">{t('前往通用以登录并使用服务器 AI', 'Sign in under General to use hosted AI')}</Link>
        </>
      )}
    </div>
  );
}

function ModelForm({ config, onComplete }: { config: ModelSettings; onComplete?: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [baseUrl, setBaseUrl] = useState(config.base_url);
  const [model, setModel] = useState(config.model);
  const [key, setKey] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [status, setStatus] = useState('');
  const needsKey = !config.configured || baseUrl.trim().replace(/\/+$/, '') !== config.base_url;
  const dirty = Boolean(key) || baseUrl.trim() !== config.base_url || model.trim() !== config.model;

  async function run(action: 'save' | 'test' | 'remove' | 'skip') {
    setBusy(true);
    setError(null);
    setStatus('');
    try {
      if (action === 'skip') {
        await api.skipDesktopModelSetup();
        onComplete?.();
        return;
      }
      if (action === 'test') {
        await api.testDesktopModel();
        setStatus(t('连接成功。', 'Connection successful.'));
        return;
      }
      const save = onComplete ? api.setupDesktopModel : api.saveDesktopModel;
      const updated = action === 'save'
        ? await save({ base_url: baseUrl.trim(), model: model.trim(), api_key: key.trim() || undefined })
        : await api.removeDesktopModel();
      queryClient.setQueryData(desktopModelKey, updated);
      if (action === 'remove') {
        void queryClient.invalidateQueries({ queryKey: desktopAccountKey });
      }
      if (onComplete) {
        onComplete();
        return;
      }
      setBaseUrl(updated.base_url);
      setModel(updated.model);
      setKey('');
      setStatus(action === 'save' ? t('AI 配置已保存。', 'AI settings saved.') : t('AI 配置已移除。', 'AI settings removed.'));
    } catch (failure) {
      setError(failure instanceof Error ? failure : new Error(t('操作失败。', 'Action failed.')));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run('save');
  }

  return (
    <form className="card-flat settings-card sync-card" onSubmit={submit}>
      <ErrorBanner error={error} />
      <div className="setting-row">
        <label className="setting-name" htmlFor="desktop-api-url">{t('API 地址', 'API base URL')}</label>
        <input id="desktop-api-url" className="input setting-control" type="url" placeholder="https://api.openai.com/v1"
          value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} autoComplete="off" maxLength={2048} required disabled={busy} />
      </div>
      <div className="setting-row">
        <label className="setting-name" htmlFor="desktop-api-model">{t('模型名称', 'Model name')}</label>
        <input id="desktop-api-model" className="input setting-control" placeholder="gpt-4.1-mini"
          value={model} onChange={(event) => setModel(event.target.value)} autoComplete="off" maxLength={256} required disabled={busy} />
      </div>
      <div className="setting-row">
        <label className="setting-name" htmlFor="desktop-api-key">API Key</label>
        <input id="desktop-api-key" className="input setting-control" type="password"
          placeholder={needsKey ? undefined : t('已保存，留空以保留', 'Saved. Leave empty to keep it.')}
          value={key} onChange={(event) => setKey(event.target.value)} autoComplete="off" maxLength={4096} required={needsKey} disabled={busy} />
      </div>
      <div className="actions">
        <button className="btn primary" type="submit" disabled={busy || !dirty}>
          {onComplete ? t('测试并保存', 'Test and save') : t('保存', 'Save')}
        </button>
        {onComplete ? <button className="btn" type="button" disabled={busy}
          onClick={() => void run('skip')}>{t('先使用基础功能', 'Continue without AI')}</button>
          : <button className="btn" type="button" disabled={busy || dirty || !config.configured}
            onClick={() => void run('test')}>{t('测试连接', 'Test connection')}</button>}
        {!onComplete && config.configured ? <button className="btn" type="button" disabled={busy}
          onClick={() => void run('remove')}>{t('移除配置', 'Remove settings')}</button> : null}
      </div>
      {onComplete && busy ? <p role="status">{t('正在处理…', 'Working…')}</p> : null}
      {status ? <p role="status">{status}</p> : null}
    </form>
  );
}
