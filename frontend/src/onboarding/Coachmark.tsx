import { useEffect, useState } from 'react';
import { useI18n } from '../i18n';

const ANCHOR_POLL_MS = 300;
const CARD_WIDTH = 300;
const CARD_GAP = 12;
const VIEWPORT_MARGIN = 16;

function useAnchorElement(anchor: string): HTMLElement | null {
  const [element, setElement] = useState<HTMLElement | null>(null);

  useEffect(() => {
    const find = () => {
      // Anchors can exist in both the desktop sidebar and the mobile nav;
      // prefer the one that is actually rendered. jsdom reports zero rects for
      // everything, so fall back to the first non-hidden candidate.
      const candidates = Array.from(document.querySelectorAll<HTMLElement>(`[data-tour="${anchor}"]`));
      const found =
        candidates.find((el) => {
          const rect = el.getBoundingClientRect();
          return rect.width > 0 && rect.height > 0;
        }) ??
        candidates.find((el) => getComputedStyle(el).display !== 'none') ??
        null;
      setElement(found);
    };
    find();
    const timer = window.setInterval(find, ANCHOR_POLL_MS);
    return () => window.clearInterval(timer);
  }, [anchor]);

  return element && element.isConnected ? element : null;
}

interface CoachmarkProps {
  anchor: string;
  title: string;
  body: string;
  onDismiss: () => void;
  onBack?: () => void;
  onSkipAll?: () => void;
  dismissLabel?: string;
}

/**
 * Non-blocking bubble anchored to a [data-tour] element. Renders nothing until
 * the anchor exists, so callers can render steps for page states that have not
 * mounted yet. The page stays fully interactive while a coachmark is visible.
 */
export function Coachmark({ anchor, title, body, onDismiss, onBack, onSkipAll, dismissLabel }: CoachmarkProps) {
  const { t } = useI18n();
  const element = useAnchorElement(anchor);
  const [, setTick] = useState(0);

  useEffect(() => {
    if (!element) return undefined;
    element.classList.add('tour-highlight');
    const reposition = () => setTick((n) => n + 1);
    window.addEventListener('resize', reposition);
    window.addEventListener('scroll', reposition, true);
    return () => {
      element.classList.remove('tour-highlight');
      window.removeEventListener('resize', reposition);
      window.removeEventListener('scroll', reposition, true);
    };
  }, [element]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onDismiss();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [onDismiss]);

  if (!element) return null;

  const rect = element.getBoundingClientRect();
  const left = Math.min(
    Math.max(rect.left, VIEWPORT_MARGIN),
    Math.max(window.innerWidth - CARD_WIDTH - VIEWPORT_MARGIN, VIEWPORT_MARGIN),
  );
  const belowTop = rect.bottom + CARD_GAP;
  const placeAbove = belowTop + 190 > window.innerHeight && rect.top > 210;
  const style: React.CSSProperties = placeAbove
    ? { left, bottom: window.innerHeight - rect.top + CARD_GAP, width: CARD_WIDTH }
    : { left, top: belowTop, width: CARD_WIDTH };

  return (
    <div className="tour-coachmark" role="dialog" aria-label={title} style={style}>
      <div className="tour-coachmark-title">{title}</div>
      <div className="tour-coachmark-body">{body}</div>
      <div className="tour-coachmark-actions">
        {onSkipAll ? (
          <button type="button" className="inline-link-btn" onClick={onSkipAll}>
            {t('跳过引导', 'Skip tour')}
          </button>
        ) : (
          <span />
        )}
        <div style={{ display: 'flex', gap: 6 }}>
          {onBack ? (
            <button type="button" className="btn small" onClick={onBack}>
              {t('上一步', 'Back')}
            </button>
          ) : null}
          <button type="button" className="btn small primary" onClick={onDismiss}>
            {dismissLabel ?? t('知道了', 'Got it')}
          </button>
        </div>
      </div>
    </div>
  );
}
