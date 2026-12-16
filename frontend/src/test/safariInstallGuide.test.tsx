import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SafariInstallGuide, openSafariInstallGuide } from '../components/SafariInstallGuide';
import { I18nProvider } from '../i18n';

const originalUserAgent = navigator.userAgent;

function setUserAgent(ua: string) {
  Object.defineProperty(navigator, 'userAgent', {
    configurable: true,
    value: ua,
  });
}

function renderGuide(initialEntry = '/', desktop = false) {
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={[initialEntry]}>
        <SafariInstallGuide desktop={desktop} />
      </MemoryRouter>
    </I18nProvider>,
  );
}

describe('SafariInstallGuide', () => {
  afterEach(() => {
    setUserAgent(originalUserAgent);
    localStorage.clear();
  });

  it('auto-opens with iPhone steps on iOS Safari and remembers dismissal', async () => {
    setUserAgent('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1');
    const user = userEvent.setup();
    renderGuide();

    expect(screen.getByText('把 GoalCal 添加到主屏幕')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '知道了' }));
    expect(screen.queryByText('把 GoalCal 添加到主屏幕')).not.toBeInTheDocument();
    expect(localStorage.getItem('goalcal.safari_install.dismissed')).toBe('1');
  });

  it('stays hidden on Chrome unless explicitly opened via query param or settings event', async () => {
    setUserAgent('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36');
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);

    const { unmount } = renderGuide('/');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    unmount();

    renderGuide('/?install=safari');
    expect(screen.getByText('在 Safari 中添加到桌面')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '复制应用链接' }));
    expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/app/`);
    await user.click(screen.getByRole('button', { name: '关闭' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    openSafariInstallGuide();
    expect(await screen.findByText('在 Safari 中添加到桌面')).toBeInTheDocument();
  });

  it('never renders in desktop native app', () => {
    setUserAgent('Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15');
    renderGuide('/?install=safari', true);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});
