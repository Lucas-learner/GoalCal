import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import { queryKeys } from '../api/queryKeys';

const FLOW_KEY = 'goalcal.onboarding.flow';
const SCHEDULED_KEY = 'goalcal.onboarding.scheduled';
const CALENDAR_SEEN_KEY = 'goalcal.onboarding.calendar_seen';

function readFlag(key: string): boolean {
  try {
    return typeof localStorage !== 'undefined' && localStorage.getItem(key) === '1';
  } catch {
    return false;
  }
}

function writeFlag(key: string, on: boolean): void {
  try {
    if (on) {
      localStorage.setItem(key, '1');
    } else {
      localStorage.removeItem(key);
    }
  } catch {
    // Ignore storage access failures.
  }
}

function clearFlowFlags(): void {
  writeFlag(FLOW_KEY, false);
  writeFlag(SCHEDULED_KEY, false);
  writeFlag(CALENDAR_SEEN_KEY, false);
}

export type ReplayMode = 'none' | 'interactive' | 'walkthrough';

interface OnboardingContextValue {
  /** Server status is pending and the account has no goals/habits yet. */
  eligible: boolean;
  /** User accepted the welcome card (or landed on /goals/new while eligible). */
  flowActive: boolean;
  /** First step got scheduled while the flow was active. */
  scheduled: boolean;
  /** Calendar coachmark was acknowledged. */
  calendarSeen: boolean;
  /** Whether a Settings-triggered replay is currently active. */
  replay: boolean;
  /** Interactive full flow (no goals yet) vs. 4-step walkthrough (existing goals). */
  replayMode: ReplayMode;
  startFlow: () => void;
  noteScheduled: () => void;
  noteCalendarSeen: () => void;
  complete: () => void;
  dismiss: () => void;
  startReplay: () => void;
  stopReplay: () => void;
}

const OnboardingContext = createContext<OnboardingContextValue | null>(null);

export function OnboardingProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const meQuery = useQuery({ queryKey: queryKeys.me, queryFn: api.getMe, staleTime: 5 * 60_000 });
  const status = meQuery.data?.onboarding || '';
  const pending = Boolean(meQuery.data) && status === '';

  const goalsQuery = useQuery({
    queryKey: queryKeys.goals,
    queryFn: api.getGoals,
    enabled: pending,
  });
  const habitsQuery = useQuery({
    queryKey: queryKeys.habits,
    queryFn: api.getHabits,
    enabled: pending,
  });

  const eligible =
    pending &&
    Boolean(goalsQuery.data && habitsQuery.data) &&
    (goalsQuery.data?.goals?.length ?? 1) === 0 &&
    (habitsQuery.data?.habits?.length ?? 1) === 0;

  const [flowActive, setFlowActive] = useState(() => readFlag(FLOW_KEY));
  const [scheduled, setScheduled] = useState(() => readFlag(SCHEDULED_KEY));
  const [calendarSeen, setCalendarSeen] = useState(() => readFlag(CALENDAR_SEEN_KEY));
  const [replayMode, setReplayMode] = useState<ReplayMode>('none');
  const replay = replayMode !== 'none';

  // A finished/dismissed server status always wins over stale per-device flags,
  // except while the user is actively running an interactive replay from Settings.
  useEffect(() => {
    if ((status === 'done' || status === 'dismissed') && replayMode !== 'interactive') {
      clearFlowFlags();
      setFlowActive(false);
      setScheduled(false);
      setCalendarSeen(false);
    }
  }, [status, replayMode]);

  const startFlow = useCallback(() => {
    writeFlag(FLOW_KEY, true);
    setFlowActive(true);
  }, []);

  const noteScheduled = useCallback(() => {
    if (!readFlag(FLOW_KEY)) return;
    writeFlag(SCHEDULED_KEY, true);
    setScheduled(true);
  }, []);

  const noteCalendarSeen = useCallback(() => {
    writeFlag(CALENDAR_SEEN_KEY, true);
    setCalendarSeen(true);
  }, []);

  const settle = useCallback(
    (value: 'done' | 'dismissed') => {
      clearFlowFlags();
      setFlowActive(false);
      setScheduled(false);
      setCalendarSeen(false);
      setReplayMode('none');
      const cached = queryClient.getQueryData<import('../api/types').User>(queryKeys.me);
      if (cached) {
        queryClient.setQueryData(queryKeys.me, { ...cached, onboarding: value });
      }
      void api
        .updateMe({ onboarding: value })
        .then((user) => queryClient.setQueryData(queryKeys.me, user))
        .catch(() => queryClient.invalidateQueries({ queryKey: queryKeys.me }));
    },
    [queryClient],
  );

  const complete = useCallback(() => settle('done'), [settle]);
  const dismiss = useCallback(() => settle('dismissed'), [settle]);
  const startReplay = useCallback(() => {
    clearFlowFlags();
    setFlowActive(false);
    setScheduled(false);
    setCalendarSeen(false);
    void queryClient
      .fetchQuery({ queryKey: queryKeys.goals, queryFn: api.getGoals, staleTime: 30_000 })
      .then((res) => {
        setReplayMode((res.goals?.length ?? 0) === 0 ? 'interactive' : 'walkthrough');
      })
      .catch(() => {
        setReplayMode('walkthrough');
      });
  }, [queryClient]);
  const stopReplay = useCallback(() => {
    clearFlowFlags();
    setFlowActive(false);
    setScheduled(false);
    setCalendarSeen(false);
    setReplayMode('none');
  }, []);

  const value = useMemo<OnboardingContextValue>(
    () => ({
      eligible,
      flowActive,
      scheduled,
      calendarSeen,
      replay,
      replayMode,
      startFlow,
      noteScheduled,
      noteCalendarSeen,
      complete,
      dismiss,
      startReplay,
      stopReplay,
    }),
    [
      eligible,
      flowActive,
      scheduled,
      calendarSeen,
      replay,
      replayMode,
      startFlow,
      noteScheduled,
      noteCalendarSeen,
      complete,
      dismiss,
      startReplay,
      stopReplay,
    ],
  );

  return <OnboardingContext.Provider value={value}>{children}</OnboardingContext.Provider>;
}

const DISABLED_ONBOARDING: OnboardingContextValue = {
  eligible: false,
  flowActive: false,
  scheduled: false,
  calendarSeen: false,
  replay: false,
  replayMode: 'none',
  startFlow: () => {},
  noteScheduled: () => {},
  noteCalendarSeen: () => {},
  complete: () => {},
  dismiss: () => {},
  startReplay: () => {},
  stopReplay: () => {},
};

/**
 * Components that render below the provider get the live tour state; anything
 * rendered standalone (e.g. unit tests of a single page) gets an inert
 * disabled value instead of an error, so the tour never blocks rendering.
 */
export function useOnboarding(): OnboardingContextValue {
  return useContext(OnboardingContext) ?? DISABLED_ONBOARDING;
}
