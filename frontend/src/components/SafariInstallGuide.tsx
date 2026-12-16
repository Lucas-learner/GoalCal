import { useCallback, useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useI18n } from '../i18n';
import { useOnboarding } from '../onboarding/OnboardingContext';

const DISMISSED_KEY = 'goalcal.safari_install.dismissed';
const OPEN_EVENT = 'goalcal:open-safari-install';

export type SafariInstallEnv = 'ios-safari' | 'mac-safari' | 'other';

export function isStandaloneWebApp(): boolean {
  if (typeof window === 'undefined') return false;
  const mediaStandalone =
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(display-mode: standalone)').matches;
  const navStandalone = (navigator as Navigator & { standalone?: boolean }).standalone === true;
  return mediaStandalone || navStandalone;
}

export function detectSafariInstallEnv(): SafariInstallEnv {
  if (typeof navigator === 'undefined') return 'other';
  const ua = navigator.userAgent || '';
  const isSafari =
    /Safari/i.test(ua) &&
    !/Chrome|Chromium|CriOS|Edg|EdgiOS|FxiOS|Firefox|OPR|OPT|DuckDuckGo|MicroMessenger/i.test(ua);
  if (!isSafari) return 'other';
  const isIOS =
    /iPhone|iPad|iPod/i.test(ua) ||
    (navigator.platform === 'MacIntel' && (navigator.maxTouchPoints ?? 0) > 1);
  if (isIOS) return 'ios-safari';
  if (/Macintosh|Mac OS X/i.test(ua)) return 'mac-safari';
  return 'other';
}

export function openSafariInstallGuide(): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(OPEN_EVENT));
  }
}

function readDismissed(): boolean {
  try {
    return typeof localStorage !== 'undefined' && localStorage.getItem(DISMISSED_KEY) === '1';
  } catch {
    return false;
  }
}

function writeDismissed(): void {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(DISMISSED_KEY, '1');
    }
  } catch {
    // Ignore storage failures.
  }
}

function ShareGlyph() {
  return (
    <svg
      className="safari-install-share-icon"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M8 2.25v7.5" />
      <path d="M5.25 5 8 2.25 10.75 5" />
      <path d="M3.25 7.75v4.5a1.5 1.5 0 0 0 1.5 1.5h6.5a1.5 1.5 0 0 0 1.5-1.5v-4.5" />
    </svg>
  );
}

export function SafariInstallGuide({ desktop }: { desktop?: boolean }) {
  const { lang, t } = useI18n();
  const location = useLocation();
  const navigate = useNavigate();
  const onboarding = useOnboarding();

  const [env] = useState<SafariInstallEnv>(() => detectSafariInstallEnv());
  const [standalone] = useState<boolean>(() => isStandaloneWebApp());
  const [dismissed, setDismissed] = useState<boolean>(() => readDismissed());
  const [manualOpen, setManualOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (params.get('install') === 'safari') {
      setManualOpen(true);
      params.delete('install');
      const nextSearch = params.toString();
      navigate(
        { pathname: location.pathname, search: nextSearch ? `?${nextSearch}` : '' },
        { replace: true },
      );
    }
  }, [location.pathname, location.search, navigate]);

  useEffect(() => {
    const handleOpen = () => {
      setCopied(false);
      setManualOpen(true);
    };
    window.addEventListener(OPEN_EVENT, handleOpen);
    return () => window.removeEventListener(OPEN_EVENT, handleOpen);
  }, []);

  const handleClose = useCallback(() => {
    setManualOpen(false);
    setDismissed(true);
    writeDismissed();
  }, []);

  const handleCopyUrl = useCallback(async () => {
    const appUrl = `${window.location.origin}/app/`;
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(appUrl);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 2000);
      }
    } catch {
      // Clipboard may be unavailable in restricted contexts.
    }
  }, []);

  if (desktop || standalone) return null;

  const onboardingBusy = onboarding.eligible || onboarding.flowActive || onboarding.replay;
  const autoOpen = !dismissed && !onboardingBusy && (env === 'ios-safari' || env === 'mac-safari');
  if (!manualOpen && !autoOpen) return null;

  return (
    <div
      className="safari-install-region"
      role="dialog"
      aria-label={t('添加到主屏幕或程序坞', 'Add to Home Screen or Dock')}
    >
      <div className="safari-install-card">
        <div className="safari-install-head">
          <div className="safari-install-title">
            {env === 'ios-safari'
              ? t('把 GoalCal 添加到主屏幕', 'Add GoalCal to Home Screen')
              : env === 'mac-safari'
                ? t('把 GoalCal 添加到程序坞', 'Add GoalCal to Dock')
                : t('在 Safari 中添加到桌面', 'Add to Home Screen or Dock in Safari')}
          </div>
          <button
            type="button"
            className="safari-install-close"
            aria-label={t('关闭提示', 'Dismiss guide')}
            onClick={handleClose}
          >
            ×
          </button>
        </div>

        {env === 'ios-safari' ? (
          <ol className="safari-install-steps">
            <li>
              {lang === 'zh' ? (
                <>轻点 Safari 底部的「分享」<ShareGlyph />按钮</>
              ) : (
                <>Tap the Share <ShareGlyph /> button in Safari</>
              )}
            </li>
            <li>{t('选择「添加到主屏幕」，即可像 App 一样打开', 'Choose “Add to Home Screen” to open like an app')}</li>
          </ol>
        ) : env === 'mac-safari' ? (
          <ol className="safari-install-steps">
            <li>
              {lang === 'zh' ? (
                <>点击 Safari 工具栏的「分享」<ShareGlyph />（或菜单栏「文件」）</>
              ) : (
                <>Click Share <ShareGlyph /> in Safari (or the File menu)</>
              )}
            </li>
            <li>{t('选择「添加到程序坞」，即可在独立窗口中使用', 'Choose “Add to Dock” to run in a dedicated window')}</li>
          </ol>
        ) : (
          <p className="safari-install-body">
            {t(
              '当前不是 Safari 浏览器。复制下方链接在 Safari 中打开，再通过「分享」添加到主屏幕或程序坞。',
              'You’re not in Safari right now. Copy the link below, open it in Safari, then use Share to add it to your Home Screen or Dock.',
            )}
          </p>
        )}

        <div className="safari-install-actions">
          {env === 'other' ? (
            <button type="button" className="btn small primary" onClick={() => void handleCopyUrl()}>
              {copied ? t('已复制链接', 'Link copied') : t('复制应用链接', 'Copy app link')}
            </button>
          ) : null}
          <button type="button" className="btn small" onClick={handleClose}>
            {env === 'other' ? t('关闭', 'Close') : t('知道了', 'Got it')}
          </button>
        </div>
      </div>
    </div>
  );
}
