import React, { useEffect, useRef } from 'react';

interface OnboardingCardProps {
  title: string;
  body: string;
  children?: React.ReactNode;
  actions: React.ReactNode;
  onEscape?: () => void;
}

/**
 * Centered overlay card for the onboarding milestones (welcome / wrap-up).
 * Unlike coachmarks it blocks the page, so it is reserved for the two moments
 * that require an explicit choice. Clicking the backdrop does nothing; only
 * the offered actions (or Escape) move on.
 */
export function OnboardingCard({ title, body, children, actions, onEscape }: OnboardingCardProps) {
  const panelRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const panel = panelRef.current;
    panel?.querySelector<HTMLElement>('button')?.focus();
  }, []);

  useEffect(() => {
    if (!onEscape) return undefined;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onEscape();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [onEscape]);

  return (
    <div className="tour-overlay">
      <div ref={panelRef} className="card tour-card" role="dialog" aria-modal="true" aria-label={title}>
        <div className="tour-card-title">{title}</div>
        <div className="tour-card-body">{body}</div>
        {children}
        <div className="tour-card-actions">{actions}</div>
      </div>
    </div>
  );
}
