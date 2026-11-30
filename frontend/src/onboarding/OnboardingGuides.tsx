import { useCallback, useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import { queryKeys } from '../api/queryKeys';
import { useI18n } from '../i18n';
import { useAppState } from '../state/AppStateContext';
import { Coachmark } from './Coachmark';
import { OnboardingCard } from './OnboardingCard';
import { useOnboarding } from './OnboardingContext';

const HABITS_TIP_KEY = 'goalcal.tip.habits';

function readTipSeen(key: string): boolean {
  try {
    return typeof localStorage !== 'undefined' && localStorage.getItem(key) === '1';
  } catch {
    return false;
  }
}

function writeTipSeen(key: string): void {
  try {
    localStorage.setItem(key, '1');
  } catch {
    // Ignore storage access failures.
  }
}

/**
 * Orchestrates the first-run tour. Steps are derived from live conditions
 * (route, proposal modal, flags) instead of stored progress, so leaving and
 * returning mid-tour always resumes in a consistent place.
 */
export function OnboardingGuides() {
  const { t } = useI18n();
  const location = useLocation();
  const navigate = useNavigate();
  const { activeProposal, recordMutationResult } = useAppState();
  const onboarding = useOnboarding();
  const { eligible, flowActive, scheduled, calendarSeen, replay } = onboarding;
  const [muted, setMuted] = useState<string[]>([]);
  const [habitsTipSeen, setHabitsTipSeen] = useState(() => readTipSeen(HABITS_TIP_KEY));

  const handleDismiss = useCallback(() => {
    onboarding.dismiss();
    recordMutationResult({
      message: t('之后想再看，可到「设置」里重新观看新手引导。', 'Replay the tour anytime from Settings.'),
    });
  }, [onboarding, recordMutationResult, t]);

  const mute = useCallback((id: string) => {
    setMuted((prev) => (prev.includes(id) ? prev : [...prev, id]));
  }, []);

  const pathname = location.pathname;
  const onToday = pathname === '/' || pathname === '/today';

  // Reaching the new-goal page while eligible means the user is in the flow,
  // regardless of which entry point (welcome card or empty state) brought them.
  useEffect(() => {
    if (eligible && !flowActive && pathname === '/goals/new') {
      onboarding.startFlow();
    }
  }, [eligible, flowActive, pathname, onboarding]);

  const showWelcome = (eligible && !flowActive) || replay;
  const showWrapUp = flowActive && scheduled && calendarSeen && onToday;
  const coachmarksEnabled = flowActive && !showWelcome && !showWrapUp;

  // Cache-only observer: HabitsPage fetches this list itself, we just read it.
  const habitsCache = useQuery({ queryKey: queryKeys.habits, queryFn: api.getHabits, enabled: false });
  const showHabitsTip =
    !flowActive &&
    !eligible &&
    !replay &&
    !habitsTipSeen &&
    pathname === '/habits' &&
    (habitsCache.data?.habits?.length ?? 1) === 0;

  const dismissHabitsTip = useCallback(() => {
    writeTipSeen(HABITS_TIP_KEY);
    setHabitsTipSeen(true);
  }, []);

  return (
    <>
      {showWelcome ? (
        <OnboardingCard
          title={t('欢迎来到 GoalCal', 'Welcome to GoalCal')}
          body={
            replay
              ? t(
                  'GoalCal 把一个长期目标拆成可编辑的步骤，再按你的可用时间排进日历。每天打开「今天」，完成当下的一步。',
                  'GoalCal breaks a long-term goal into editable steps and schedules them around your availability. Open Today each day and complete the step in front of you.',
                )
              : t(
                  '从一个想实现的结果开始：描述目标，我们会生成可编辑的步骤草稿，并帮你把第一步排进日历。',
                  "Start with an outcome that matters: describe your goal, we'll draft editable steps, and help you schedule the first one.",
                )
          }
          onEscape={replay ? onboarding.stopReplay : handleDismiss}
          actions={
            replay ? (
              <button type="button" className="btn primary" onClick={onboarding.stopReplay}>
                {t('知道了', 'Got it')}
              </button>
            ) : (
              <>
                <button type="button" className="btn" onClick={handleDismiss}>
                  {t('先自己看看', 'Explore on my own')}
                </button>
                <button
                  type="button"
                  className="btn primary"
                  onClick={() => {
                    onboarding.startFlow();
                    navigate('/goals/new');
                  }}
                >
                  {t('创建我的第一个目标', 'Create my first goal')}
                </button>
              </>
            )
          }
        />
      ) : null}

      {showWrapUp ? (
        <OnboardingCard
          title={t('准备就绪', "You're all set")}
          body={t(
            '你的第一个目标已经排进日历。以后每天从「今天」开始，完成当下的一步；提醒可以通过系统日历闹钟和邮件摘要送达。',
            'Your first goal is on the calendar. Start each day from Today and complete the step in front of you — reminders can arrive via system calendar alarms and email digests.',
          )}
          onEscape={onboarding.complete}
          actions={
            <>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  onboarding.complete();
                  navigate('/habits/new');
                }}
              >
                {t('创建新习惯', 'New habit')}
              </button>
              <button type="button" className="btn primary" onClick={onboarding.complete}>
                {t('完成', 'Done')}
              </button>
            </>
          }
        >
          <div className="tour-card-note">
            {t(
              '还有想坚持的日常小事？比如「每周跑三次步」——把它设成习惯，就会按自己的节奏重复出现。',
              'Have a small routine you want to keep? Like "run three times a week" — make it a habit and it will repeat on its own rhythm.',
            )}
          </div>
        </OnboardingCard>
      ) : null}

      {coachmarksEnabled && pathname === '/goals/new' && !muted.includes('newgoal-title') ? (
        <Coachmark
          anchor="new-goal-title"
          title={t('第一步：描述你的目标', 'Step 1: describe your goal')}
          body={t(
            '写下一个想实现的结果，并选一个期限。之后可能需要回答一两个问题，用来让步骤真正适合你的节奏。',
            'Write down an outcome and pick a deadline. You may get one or two follow-up questions so the steps fit your reality.',
          )}
          onDismiss={() => mute('newgoal-title')}
          onSkipAll={handleDismiss}
        />
      ) : null}

      {coachmarksEnabled && pathname === '/goals/new' && !muted.includes('newgoal-schedule') ? (
        <Coachmark
          anchor="save-and-schedule"
          title={t('保存并安排第一步', 'Save & schedule step 1')}
          body={t(
            '草稿里的每一步都可以改。点这里保存后，我们会立刻为第一步找出空档。',
            'Every step in the draft is editable. Save here and we will immediately find open time for the first step.',
          )}
          onDismiss={() => mute('newgoal-schedule')}
          onSkipAll={handleDismiss}
        />
      ) : null}

      {coachmarksEnabled && activeProposal && !muted.includes('proposal-slots') ? (
        <Coachmark
          anchor="proposal-slots"
          title={t('挑一个空档', 'Pick an open slot')}
          body={t(
            '这些时段根据你的可用时间偏好算出（可在设置中调整）。点击一个时段，第一步就排进日历了。',
            'These slots come from your availability preferences (adjustable in Settings). Click one and the first step lands on your calendar.',
          )}
          onDismiss={() => mute('proposal-slots')}
          onSkipAll={handleDismiss}
        />
      ) : null}

      {coachmarksEnabled && scheduled && !calendarSeen && pathname !== '/calendar' ? (
        <Coachmark
          anchor="nav-calendar"
          title={t('第一步已经排进日历', 'Step 1 is on the calendar')}
          body={t('去日历看看它落在什么时间。', 'See where it landed on your calendar.')}
          onDismiss={onboarding.noteCalendarSeen}
          onSkipAll={handleDismiss}
        />
      ) : null}

      {coachmarksEnabled && scheduled && !calendarSeen && pathname === '/calendar' ? (
        <Coachmark
          anchor="calendar-sync"
          title={t('日历是你的时间全貌', 'Your time, in one place')}
          body={t(
            '日程块可以直接拖动改期，外部日程冲突时会提示一键改期。点这里还能同步 Apple / Google 日历。',
            'Drag blocks to reschedule; conflicts with external events offer one-click rescheduling. You can also sync Apple / Google calendars here.',
          )}
          onDismiss={onboarding.noteCalendarSeen}
          onSkipAll={handleDismiss}
        />
      ) : null}

      {coachmarksEnabled && scheduled && calendarSeen && !onToday ? (
        <Coachmark
          anchor="nav-today"
          title={t('最后：回到「今天」', 'Last stop: Today')}
          body={t('每天从这里开始，完成当下的一步。', 'Start each day here and complete the step in front of you.')}
          onDismiss={() => mute('nav-today')}
          onSkipAll={handleDismiss}
        />
      ) : null}

      {showHabitsTip ? (
        <Coachmark
          anchor="habit-new-cta"
          title={t('把重复做的事变成习惯', 'Turn routines into habits')}
          body={t(
            '比如「每周跑三次步」——设成习惯后，它会按自己的节奏重复出现，不用每次都重新安排。',
            'Like "run three times a week" — once it is a habit, it repeats on its own rhythm without rescheduling each time.',
          )}
          onDismiss={dismissHabitsTip}
        />
      ) : null}
    </>
  );
}
