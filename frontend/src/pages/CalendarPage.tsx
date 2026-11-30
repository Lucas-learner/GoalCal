import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import FullCalendar from '@fullcalendar/react';
import type {
  DateSelectArg,
  DatesSetArg,
  EventChangeArg,
  EventClickArg,
  EventContentArg,
  EventInput,
} from '@fullcalendar/core';
import zhCnLocale from '@fullcalendar/core/locales/zh-cn';
import dayGridPlugin from '@fullcalendar/daygrid';
import interactionPlugin, {
  Draggable,
  type DateClickArg,
  type EventReceiveArg,
} from '@fullcalendar/interaction';
import luxonPlugin from '@fullcalendar/luxon3';
import timeGridPlugin from '@fullcalendar/timegrid';
import { DateTime } from 'luxon';
import { api } from '../api/client';
import { invalidateAfterWrite, queryKeys } from '../api/queryKeys';
import type {
  CalendarEvent,
  HabitActionBody,
  HabitOccurrence,
  HabitProgress,
  WeeklyPlan,
  WeeklyPlanItem,
  WeeklyPlanScope,
  WeeklyPlanStrategy,
} from '../api/types';
import { EventDialog } from '../components/EventDialog';
import { HabitForm } from '../components/HabitForm';
import { HabitOccurrenceDialog, useHabitAction, useHabitLabels } from '../components/HabitOccurrenceDialog';
import { SparkleIcon, SyncIcon } from '../components/Icons';
import { NewEventDialog } from '../components/NewEventDialog';
import { EmptyState, ErrorBanner } from '../components/StateFeedback';
import { WeeklyPlanPanel } from '../components/WeeklyPlanPanel';
import {
  calendarStrToUtcIso,
  durationMinutes,
  formatTimeRange,
  getRangeBoundsUtc,
  todayIsoDateInZone,
} from '../lib/datetime';
import { useIdempotentAction } from '../lib/useIdempotentMutation';
import { useI18n } from '../i18n';
import { getEditorialPigmentKey } from '../lib/calendarColors';
import { useAppState } from '../state/AppStateContext';

const STATUS_BADGE: Record<string, [string, string]> = {
  moved: ['已调整', 'Moved'],
  done: ['已完成', 'Done'],
  partial: ['部分完成', 'Partial'],
  missed: ['未完成', 'Missed'],
};

function readMediaMatch(query: string, fallbackWidthCheck?: () => boolean): boolean {
  if (typeof window === 'undefined') return false;
  if (typeof window.matchMedia === 'function') {
    return window.matchMedia(query).matches;
  }
  return fallbackWidthCheck ? fallbackWidthCheck() : false;
}

function useMediaQuery(query: string, fallbackWidthCheck?: () => boolean): boolean {
  const [matches, setMatches] = useState(() => readMediaMatch(query, fallbackWidthCheck));

  useEffect(() => {
    if (typeof window === 'undefined') return;
    if (typeof window.matchMedia === 'function') {
      const mql = window.matchMedia(query);
      setMatches(mql.matches);
      const onChange = (e: MediaQueryListEvent) => setMatches(e.matches);
      mql.addEventListener('change', onChange);
      return () => mql.removeEventListener('change', onChange);
    }
    if (!fallbackWidthCheck) return;
    const onResize = () => setMatches(fallbackWidthCheck());
    onResize();
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  return matches;
}

export function CalendarPage({ timezone }: { timezone: string }) {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const { openAssistant, openProposalModal, recordMutationResult } = useAppState();
  const { lang, t } = useI18n();
  const calendarRef = useRef<FullCalendar | null>(null);
  const [backlogEl, setBacklogEl] = useState<HTMLElement | null>(null);

  const deepDateParam = searchParams.get('date');
  const deepEventParam = searchParams.get('event');
  const validDeepDate = deepDateParam && /^\d{4}-\d{2}-\d{2}$/.test(deepDateParam) ? deepDateParam : null;
  const targetEventId = deepEventParam && /^[1-9]\d*$/.test(deepEventParam) ? Number(deepEventParam) : null;

  const isMobile = useMediaQuery('(max-width: 720px)', () => window.innerWidth <= 720);
  const isSingleColumn = useMediaQuery('(max-width: 960px)', () => window.innerWidth <= 960);
  const isCoarsePointer = useMediaQuery('(pointer: coarse)');
  const enableDrag = !isMobile && !isCoarsePointer;

  const [viewMode, setViewMode] = useState<'week' | 'day'>(() =>
    readMediaMatch('(max-width: 720px)', () => window.innerWidth <= 720) ? 'day' : 'week',
  );
  const [anchorDate, setAnchorDate] = useState(() => validDeepDate ?? todayIsoDateInZone(timezone));
  const [backlogOpen, setBacklogOpen] = useState(false);

  const appliedDeepDateRef = useRef<string | null>(validDeepDate);
  useEffect(() => {
    if (validDeepDate && appliedDeepDateRef.current !== validDeepDate) {
      appliedDeepDateRef.current = validDeepDate;
      setAnchorDate(validDeepDate);
      calendarRef.current?.getApi().gotoDate(validDeepDate);
    } else if (!validDeepDate) {
      appliedDeepDateRef.current = null;
    }
  }, [validDeepDate]);

  const initialBounds = useMemo(
    () => getRangeBoundsUtc(anchorDate, viewMode, timezone),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );
  const [range, setRange] = useState(() => ({
    startUtc: initialBounds.startUtc,
    endUtc: initialBounds.endUtc,
  }));

  const [selectedEvent, setSelectedEvent] = useState<CalendarEvent | null>(null);
  const [selectedHabit, setSelectedHabit] = useState<{ item: HabitOccurrence; edit?: boolean } | null>(null);
  const [selectedWeek, setSelectedWeek] = useState<HabitProgress | null>(null);
  const [newHabit, setNewHabit] = useState<{ date: string; time: string; minutes: number } | null>(null);
  const habitLabels = useHabitLabels();
  const [newEventRange, setNewEventRange] = useState<{
    startLocal: string;
    endLocal: string;
  } | null>(null);
  const [hiddenSourceIds, setHiddenSourceIds] = useState<number[]>([]);
  const [weeklyPlan, setWeeklyPlan] = useState<WeeklyPlan | null>(null);
  const [selectedWeeklyStepIds, setSelectedWeeklyStepIds] = useState<number[]>([]);
  const [weeklyGoalFilter, setWeeklyGoalFilter] = useState<number[] | null>(null);

  const toggleSourceVisibility = (sourceId: number) => {
    setHiddenSourceIds((prev) =>
      prev.includes(sourceId) ? prev.filter((id) => id !== sourceId) : [...prev, sourceId],
    );
  };

  const eventsQuery = useQuery({
    queryKey: queryKeys.calendarRange(range.startUtc, range.endUtc),
    queryFn: () => api.getCalendarEvents(range.startUtc, range.endUtc),
  });

  useEffect(() => {
    if (targetEventId === null || !eventsQuery.data) return;
    const match = eventsQuery.data.events.find((ev) => ev.id === targetEventId);
    if (match) {
      if (match.habit) {
        setSelectedHabit({ item: match.habit });
      } else {
        setSelectedEvent(match);
      }
      const next = new URLSearchParams(searchParams);
      next.delete('event');
      next.delete('date');
      setSearchParams(next, { replace: true });
      return;
    }
    if (!eventsQuery.isFetching) {
      const targetBounds = validDeepDate ? getRangeBoundsUtc(validDeepDate, 'day', timezone) : null;
      const rangeCoversDate =
        !targetBounds || (range.startUtc <= targetBounds.startUtc && range.endUtc >= targetBounds.endUtc);
      if (rangeCoversDate) {
        const next = new URLSearchParams(searchParams);
        next.delete('event');
        setSearchParams(next, { replace: true });
      }
    }
  }, [
    targetEventId,
    eventsQuery.data,
    eventsQuery.isFetching,
    validDeepDate,
    timezone,
    range.startUtc,
    range.endUtc,
    searchParams,
    setSearchParams,
  ]);

  const availabilityQuery = useQuery({
    queryKey: queryKeys.availability,
    queryFn: api.getAvailability,
  });

  const goalsQuery = useQuery({
    queryKey: queryKeys.goals,
    queryFn: api.getGoals,
  });

  const habitsQuery = useQuery({
    queryKey: queryKeys.habits,
    queryFn: api.getHabits,
  });

  const habitAction = useHabitAction();
  const habitItems = eventsQuery.data?.habits?.items ?? [];
  const habitWeeks = eventsQuery.data?.habits?.weeks ?? [];
  const activeHabits = useMemo(
    () => (habitsQuery.data?.habits ?? []).filter((habit) => habit.status === 'active'),
    [habitsQuery.data?.habits],
  );
  const backlogHabits = useMemo(() => {
    const items: HabitOccurrence[] = [];
    for (const habit of activeHabits) {
      if (habit.next_unscheduled) items.push(habit.next_unscheduled);
    }
    return items.sort((a, b) => a.date.localeCompare(b.date) || a.habit_id - b.habit_id);
  }, [activeHabits]);
  const backlogHabitWeeks = useMemo(() => {
    const weeks: HabitProgress[] = [];
    for (const habit of activeHabits) {
      if (!habit.next_unscheduled && habit.next_week) weeks.push(habit.next_week);
    }
    return weeks.sort((a, b) => a.week.localeCompare(b.week) || a.habit_id - b.habit_id);
  }, [activeHabits]);
  const backlogCount = backlogHabits.length + backlogHabitWeeks.length;
  const backlogHabitCards = new Map<string, HabitOccurrence | HabitProgress>([
    ...backlogHabits.map((item) => [item.id, item] as const),
    ...backlogHabitWeeks.map((week) => [`week:${week.habit_id}:${week.week}`, week] as const),
  ]);

  const moveFn = useCallback(
    async (
      args: { event: CalendarEvent; startUtc: string; endUtc: string; revert: () => void },
      key: string,
    ) => {
      if (args.event.habit) {
        const item = args.event.habit;
        const targetDate = DateTime.fromISO(args.startUtc).setZone(item.timezone).toISODate()!;
        return api.habitAction(item.habit_id, { version: item.version, action: 'schedule', date: item.date,
          target_date: targetDate, start: args.startUtc, minutes: Math.round(durationMinutes(args.startUtc, args.endUtc)) }, key);
      }
      return api.moveCalendarEvent(
        args.event.id,
        { version: args.event.version, start: args.startUtc, end: args.endUtc },
        key,
      );
    },
    [],
  );

  const moveAction = useIdempotentAction(moveFn, {
    onSuccess: async (res, args) => {
      recordMutationResult(res);
      await invalidateAfterWrite(queryClient, { goalId: args.event.goal_id });
    },
    onError: async (err, args) => {
      args.revert();
      if (err.status === 409) {
        await invalidateAfterWrite(queryClient, { goalId: args.event.goal_id });
      }
    },
  });

  const proposeFn = useCallback(
    async (stepId: number, key: string) => api.createStepProposals(stepId, {}, key),
    [],
  );

  const proposeAction = useIdempotentAction(proposeFn, {
    onSuccess: async (proposal) => {
      await invalidateAfterWrite(queryClient, { goalId: proposal.goal_id });
      openProposalModal(proposal);
    },
  });

  const scheduleStepFn = useCallback(
    async (
      args: {
        stepId: number;
        version: string;
        goalId: number;
        startUtc: string;
        removeTempEvent: () => void;
      },
      key: string,
    ) => api.scheduleStep(args.stepId, { version: args.version, start: args.startUtc }, key),
    [],
  );

  const scheduleStepAction = useIdempotentAction(scheduleStepFn, {
    onSuccess: async (res, args) => {
      recordMutationResult(res);
      await invalidateAfterWrite(queryClient, { goalId: args.goalId });
      args.removeTempEvent();
    },
    onError: async (err, args) => {
      args.removeTempEvent();
      if (err.status === 409) {
        await invalidateAfterWrite(queryClient, { goalId: args.goalId });
      }
    },
  });

  const createWeeklyPlanFn = useCallback(
    async (
      args: {
        scope?: WeeklyPlanScope;
        strategy?: WeeklyPlanStrategy;
        goal_ids?: number[];
        keep_existing_blocks?: boolean;
      },
      key: string,
    ) => api.createWeeklyPlan(args, key),
    [],
  );

  const createWeeklyPlanAction = useIdempotentAction(createWeeklyPlanFn, {
    onSuccess: (plan, args) => {
      setWeeklyPlan(plan);
      setSelectedWeeklyStepIds(plan.items.map((item) => item.step_id));
      if (args.goal_ids !== undefined) {
        setWeeklyGoalFilter(args.goal_ids);
      }
      setAnchorDate(plan.week_start);
      const apiFc = calendarRef.current?.getApi();
      if (apiFc) {
        if (!isMobile && viewMode !== 'week') {
          setViewMode('week');
          apiFc.changeView('timeGridWeek', plan.week_start);
        } else {
          apiFc.gotoDate(plan.week_start);
        }
      }
    },
  });

  const acceptWeeklyPlanFn = useCallback(
    async (args: { planId: string; version: string; stepIds: number[] }, key: string) =>
      api.acceptWeeklyPlan(args.planId, { version: args.version, step_ids: args.stepIds }, key),
    [],
  );

  const acceptWeeklyPlanAction = useIdempotentAction(acceptWeeklyPlanFn, {
    onSuccess: async (res) => {
      recordMutationResult(res);
      setWeeklyPlan(null);
      setSelectedWeeklyStepIds([]);
      await invalidateAfterWrite(queryClient);
    },
  });

  const toggleWeeklyStep = useCallback((stepId: number) => {
    setSelectedWeeklyStepIds((prev) =>
      prev.includes(stepId) ? prev.filter((id) => id !== stepId) : [...prev, stepId],
    );
  }, []);

  useEffect(() => {
    if (!enableDrag || !backlogEl) return;
    const draggable = new Draggable(backlogEl, {
      itemSelector: '.backlog-item:not(.no-drag)',
      minDistance: 5,
      eventData: (el) => {
        const estMin = Math.max(5, Number(el.dataset.estMin) || 30);
        return {
          title: el.dataset.title || t('待办步骤', 'Todo step'),
          duration: { minutes: estMin },
          create: true,
          classNames: ['gc-ev-block'],
          extendedProps: {
            backlogStepId: Number(el.dataset.stepId),
            backlogStepVersion: el.dataset.stepVersion ?? '',
            backlogGoalId: Number(el.dataset.goalId),
            backlogHabitId: el.dataset.habitId,
          },
        };
      },
    });
    return () => draggable.destroy();
  }, [backlogEl, enableDrag, t]);

  const syncedSources = useMemo(() => {
    const map = new Map<number, { id: number; name: string }>();
    for (const ev of eventsQuery.data?.events ?? []) {
      if (ev.sync_source_id != null && !map.has(ev.sync_source_id)) {
        map.set(ev.sync_source_id, {
          id: ev.sync_source_id,
          name: ev.sync_source_name || t('同步日历', 'Synced'),
        });
      }
    }
    return Array.from(map.values());
  }, [eventsQuery.data?.events, t]);

  const visibleEvents = useMemo(
    () =>
      (eventsQuery.data?.events ?? []).filter(
        (ev) =>
          (ev.status !== 'skipped' || ev.habit) &&
          (ev.sync_source_id == null || !hiddenSourceIds.includes(ev.sync_source_id)),
      ),
    [eventsQuery.data?.events, hiddenSourceIds],
  );

  const hasAllDay = useMemo(() => visibleEvents.some((ev) => Boolean(ev.all_day)), [visibleEvents]);

  const fcEvents: EventInput[] = useMemo(() => {
    const replacedIds = new Set<number>();
    if (weeklyPlan && !weeklyPlan.keep_existing_blocks) {
      const activeGhostSet = new Set(selectedWeeklyStepIds);
      for (const item of weeklyPlan.items) {
        if (item.replaces_event_id != null && activeGhostSet.has(item.step_id)) {
          replacedIds.add(item.replaces_event_id);
        }
      }
    }

    const normalEvents: EventInput[] = visibleEvents.map((ev) => {
      const classes = [`gc-ev-${ev.kind}`];
      if (ev.source === 'sync') {
        classes.push('gc-ev-synced', `gc-pigment-${getEditorialPigmentKey(ev.sync_source_color)}`);
      }
      if (ev.source === 'sync' && ev.blocks_scheduling === false) classes.push('gc-ev-reference');
      if (ev.status === 'done' || ev.status === 'skipped') classes.push('gc-ev-done');
      if (replacedIds.has(ev.id)) classes.push('gc-ev-replaced');
      return {
        id: String(ev.id),
        title: ev.title,
        start: ev.start,
        end: ev.end,
        allDay: Boolean(ev.all_day),
        editable: enableDrag && ev.source !== 'sync' && ['planned', 'moved'].includes(ev.status),
        classNames: classes,
        extendedProps: { rawEvent: ev },
      };
    });

    const ghostEvents: EventInput[] = weeklyPlan
      ? weeklyPlan.items
          .filter((item) => selectedWeeklyStepIds.includes(item.step_id))
          .map((item) => ({
            id: `weekly-ghost-${item.step_id}`,
            title: `${item.goal_title} · ${item.step_title}`,
            start: item.start,
            end: item.end,
            editable: false,
            classNames: ['gc-ev-block', 'gc-ev-ghost'],
            extendedProps: { ghostItem: item },
          }))
      : [];

    const protectedBg: EventInput[] = (availabilityQuery.data?.protected_windows ?? []).map(
      (win, idx) => ({
        id: `protected-${idx}`,
        title: t('保护时段', 'Protected'),
        display: 'background',
        daysOfWeek: win.days.map((d) => (d + 1) % 7),
        startTime: `${win.start}:00`,
        endTime: `${win.end}:00`,
        classNames: ['gc-protected-bg'],
      }),
    );

    return [...protectedBg, ...normalEvents, ...ghostEvents];
  }, [visibleEvents, availabilityQuery.data?.protected_windows, enableDrag, t, weeklyPlan, selectedWeeklyStepIds]);

  const scheduledStepIds = useMemo(() => {
    const ids = new Set<number>();
    for (const ev of visibleEvents) {
      if (ev.kind === 'block' && ['planned', 'moved'].includes(ev.status) && ev.step_id != null) {
        ids.add(ev.step_id);
      }
    }
    return ids;
  }, [visibleEvents]);

  const backlogSteps = useMemo(() => {
    const items: Array<{
      stepId: number;
      stepTitle: string;
      stepVersion: string;
      estMin: number;
      goalId: number;
      goalTitle: string;
    }> = [];
    for (const goal of goalsQuery.data?.goals ?? []) {
      if (goal.status !== 'active') continue;
      for (const step of goal.steps) {
        if (step.status === 'todo' && !step.scheduled_event && !scheduledStepIds.has(step.id)) {
          items.push({
            stepId: step.id,
            stepTitle: step.title,
            stepVersion: step.version,
            estMin: step.est_min,
            goalId: goal.id,
            goalTitle: goal.title,
          });
          break;
        }
      }
    }
    return items;
  }, [goalsQuery.data?.goals, scheduledStepIds]);

  const handleDatesSet = (arg: DatesSetArg) => {
    const startUtc = calendarStrToUtcIso(arg.startStr, timezone);
    const endUtc = calendarStrToUtcIso(arg.endStr, timezone);
    const nextAnchor = DateTime.fromISO(arg.startStr, { zone: timezone }).toISODate();
    if (nextAnchor) setAnchorDate(nextAnchor);
    if (startUtc && endUtc) {
      setRange({ startUtc, endUtc });
    }
  };

  const switchView = (mode: 'week' | 'day') => {
    setViewMode(mode);
    const apiFc = calendarRef.current?.getApi();
    if (apiFc) {
      apiFc.changeView(mode === 'day' ? 'timeGridDay' : 'timeGridWeek');
    }
  };

  const handleNav = (dir: 'prev' | 'next') => {
    const apiFc = calendarRef.current?.getApi();
    if (!apiFc) return;
    if (dir === 'prev') apiFc.prev();
    else apiFc.next();
  };

  const handleDateJump = (isoDate: string) => {
    if (!isoDate) return;
    setAnchorDate(isoDate);
    calendarRef.current?.getApi().gotoDate(isoDate);
  };

  const handleNavLinkDayClick = (date: Date) => {
    const iso = DateTime.fromJSDate(date, { zone: timezone }).toISODate();
    if (!iso) return;
    setAnchorDate(iso);
    setViewMode('day');
    calendarRef.current?.getApi().changeView('timeGridDay', iso);
  };

  const openNewEventAt = (startDt: DateTime, endDt?: DateTime) => {
    const start = startDt.setZone(timezone);
    const end = (endDt ?? start.plus({ minutes: 60 })).setZone(timezone);
    setNewEventRange({
      startLocal: start.toFormat("yyyy-MM-dd'T'HH:mm"),
      endLocal: end.toFormat("yyyy-MM-dd'T'HH:mm"),
    });
  };

  const handleDateClick = (info: DateClickArg) => {
    const base = DateTime.fromISO(info.dateStr, { zone: timezone });
    if (!base.isValid) return;
    const start = info.allDay ? base.set({ hour: 9, minute: 0 }) : base;
    openNewEventAt(start);
  };

  const handleSelect = (info: DateSelectArg) => {
    const start = DateTime.fromISO(info.startStr, { zone: timezone });
    const end = DateTime.fromISO(info.endStr, { zone: timezone });
    if (!start.isValid || !end.isValid) return;
    openNewEventAt(start, end);
  };

  const handleEventClick = (info: EventClickArg) => {
    const ghost = info.event.extendedProps?.ghostItem as WeeklyPlanItem | undefined;
    if (ghost) {
      toggleWeeklyStep(ghost.step_id);
      return;
    }
    const raw = info.event.extendedProps?.rawEvent as CalendarEvent | undefined;
    if (raw?.habit) {
      setSelectedHabit({ item: raw.habit });
    } else if (raw) {
      setSelectedEvent(raw);
    }
  };

  const handleEventChange = (info: EventChangeArg) => {
    const raw = info.event.extendedProps?.rawEvent as CalendarEvent | undefined;
    if (!raw || raw.source === 'sync') {
      info.revert();
      return;
    }
    const startUtc = calendarStrToUtcIso(info.event.startStr, timezone);
    const endUtc = calendarStrToUtcIso(info.event.endStr, timezone);
    if (!startUtc || !endUtc || endUtc <= startUtc) {
      info.revert();
      return;
    }
    void moveAction.run({ event: raw, startUtc, endUtc, revert: info.revert });
  };

  const handleEventReceive = (info: EventReceiveArg) => {
    const props = info.event.extendedProps as {
      backlogStepId?: number;
      backlogStepVersion?: string;
      backlogGoalId?: number;
      backlogHabitId?: string;
    };
    if (props.backlogHabitId) {
      const item = backlogHabitCards.get(props.backlogHabitId);
      const start = calendarStrToUtcIso(info.event.startStr, timezone);
      const targetDate = start && item ? DateTime.fromISO(start).setZone(item.timezone).toISODate() : null;
      info.revert();
      if (item && start && targetDate) {
        const body: HabitActionBody = {
          action: 'schedule',
          target_date: targetDate,
          start,
          ...('date' in item
            ? { date: item.date, version: item.version }
            : { date: targetDate, habit_version: item.version }),
        };
        void habitAction.run({ id: item.habit_id, body });
      }
      return;
    }
    if (
      scheduleStepAction.isPending ||
      !props.backlogStepId ||
      !props.backlogStepVersion ||
      !props.backlogGoalId
    ) {
      info.revert();
      return;
    }
    const startUtc = calendarStrToUtcIso(info.event.startStr, timezone);
    if (!startUtc) {
      info.revert();
      return;
    }
    void scheduleStepAction.run({
      stepId: props.backlogStepId,
      version: props.backlogStepVersion,
      goalId: props.backlogGoalId,
      startUtc,
      removeTempEvent: () => info.event.remove(),
    });
  };

  const renderEventContent = (arg: EventContentArg) => {
    const ghost = arg.event.extendedProps?.ghostItem as WeeklyPlanItem | undefined;
    if (ghost) {
      const timeText = formatTimeRange(ghost.start, ghost.end, timezone);
      return (
        <div>
          <div style={{ fontWeight: 620, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            [{t('预览', 'Preview')}] {ghost.goal_title} · {ghost.step_title}
          </div>
          <div className="tabular-nums" style={{ opacity: 0.85, fontSize: 9 }}>
            {timeText}
          </div>
        </div>
      );
    }
    const raw = arg.event.extendedProps?.rawEvent as CalendarEvent | undefined;
    if (!raw) {
      return <div>{arg.event.title}</div>;
    }
    const statusPair = STATUS_BADGE[raw.status];
    const statusText = raw.habit?.status === 'skipped' ? habitLabels.status.skipped : statusPair ? t(statusPair[0], statusPair[1]) : undefined;
    const timeText = formatTimeRange(raw.start, raw.end, timezone);
    return (
      <div>
        <div style={{ fontWeight: 620, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {statusText ? `[${statusText}] ` : ''}
          {raw.habit && <span aria-label={habitLabels.habit} title={habitLabels.habit}>↻ </span>}
          {raw.kind === 'buffer' ? `${t('缓冲', 'Buffer')} · ${raw.title}` : raw.title}
        </div>
        <div className="tabular-nums" style={{ opacity: 0.85, fontSize: 9 }}>
          {raw.all_day ? t('全天', 'All day') : timeText}
        </div>
      </div>
    );
  };

  const showDragCopy = enableDrag && !isSingleColumn;
  const emptyBannerText = showDragCopy
    ? viewMode === 'day'
      ? t('当天暂无日程，点击空白处新建或从右侧拖入。', 'No events today — click a slot to add or drag from Unscheduled.')
      : t('本周暂无日程，点击空白处新建或从右侧拖入。', 'No events this week — click a slot to add or drag from Unscheduled.')
    : viewMode === 'day'
      ? t('当天暂无日程，点击空白处新建，或通过「尚未安排」找时间。', 'No events today — tap a slot to add or find time from Unscheduled.')
      : t('本周暂无日程，点击空白处新建，或通过「尚未安排」找时间。', 'No events this week — tap a slot to add or find time from Unscheduled.');

  const backlogBody = (
    <>
      <div className="backlog-copy">
        {showDragCopy
          ? t('拖入日历，或点找时间', 'Drag to calendar, or click Find time')
          : t('点击「找时间」挑推荐空档，或自选开始时间', 'Click Find time for open slots or a custom time')}
      </div>

      {goalsQuery.isLoading ? (
        <div className="muted" style={{ fontSize: 11 }}>
          {t('加载中…', 'Loading…')}
        </div>
      ) : goalsQuery.isError ? (
        <ErrorBanner error={goalsQuery.error} onRetry={() => void goalsQuery.refetch()} />
      ) : backlogSteps.length === 0 ? (
        backlogCount === 0 ? <EmptyState title={t('暂无待安排事项', 'Nothing unscheduled')} /> : null
      ) : (
        backlogSteps.map((item) => (
          <div
            key={item.stepId}
            className={`backlog-item${enableDrag ? '' : ' no-drag'}`}
            data-step-id={item.stepId}
            data-step-version={item.stepVersion}
            data-goal-id={item.goalId}
            data-est-min={item.estMin}
            data-title={item.stepTitle}
          >
            <div className="backlog-item-title">{item.stepTitle}</div>
            <div className="backlog-item-meta">
              {item.estMin} {t('分钟', 'min')} · {item.goalTitle}
            </div>
            <button
              type="button"
              className="btn small"
              disabled={proposeAction.isPending || scheduleStepAction.isPending}
              onPointerDown={(e) => e.stopPropagation()}
              onMouseDown={(e) => e.stopPropagation()}
              onClick={() => void proposeAction.run(item.stepId)}
            >
              {t('找时间 →', 'Find time →')}
            </button>
          </div>
        ))
      )}
      {Array.from(backlogHabitCards, ([id, item]) => {
        const occurrence = 'date' in item ? item : null;
        const week = 'week' in item ? item : null;
        const canSchedule = Boolean(occurrence || week?.schedule_from);
        let dateLabel = occurrence?.date;
        if (week) {
          const currentMonday = DateTime.fromISO(week.today, { zone: week.timezone }).startOf('week').toISODate();
          dateLabel = week.week === currentMonday
            ? t(`本周 ${week.done}/${week.target} 次`, `This week ${week.done}/${week.target}`)
            : t(`${week.week.slice(5)} 周 ${week.done}/${week.target} 次`, `Week of ${week.week.slice(5)} · ${week.done}/${week.target}`);
        }
        return (
          <div
            key={id}
            className={`backlog-item${enableDrag && canSchedule ? '' : ' no-drag'}`}
            data-habit-id={id}
            data-est-min={item.est_min}
            data-title={item.title}
          >
            <div className="backlog-item-title">{item.title}</div>
            <div className="backlog-item-meta">{habitLabels.habit} · {dateLabel} · {item.est_min} {t('分钟', 'min')}</div>
            {occurrence?.reason && <div className="backlog-item-meta">{habitLabels.reason(occurrence.reason)}</div>}
            {canSchedule && (
              <button
                type="button"
                className="btn small"
                onPointerDown={(e) => e.stopPropagation()}
                onMouseDown={(e) => e.stopPropagation()}
                onClick={() => occurrence ? setSelectedHabit({ item: occurrence, edit: true }) : setSelectedWeek(week)}
              >
                {t('找时间 →', 'Find time →')}
              </button>
            )}
          </div>
        );
      })}
    </>
  );

  const backlogAside = (
    <aside
      ref={setBacklogEl}
      className={`card-flat backlog${isMobile ? ' backlog-mobile' : ''}${isMobile && backlogSteps.length + backlogCount > 0 ? ' has-items' : ''}`}
      aria-label={t('尚未安排的事项', 'Unscheduled items')}
    >
      {isMobile ? (
        <>
          <button
            type="button"
            className="backlog-toggle-btn"
            aria-expanded={backlogOpen}
            onClick={() => setBacklogOpen((prev) => !prev)}
          >
            <span className="backlog-toggle-left">
              <span className="backlog-title">{t('尚未安排', 'Unscheduled')}</span>
              {goalsQuery.isLoading ? (
                <span className="backlog-toggle-hint">· {t('加载中…', 'Loading…')}</span>
              ) : backlogSteps.length + backlogCount > 0 ? (
                <span className="backlog-count">{backlogSteps.length + backlogCount}</span>
              ) : (
                <span className="backlog-toggle-hint">· {t('暂无待安排步骤', 'Nothing unscheduled')}</span>
              )}
            </span>
            <span className="backlog-toggle-state">
              {backlogOpen ? t('收起 ▴', 'Hide ▴') : t('展开 ▾', 'Show ▾')}
            </span>
          </button>
          {backlogOpen ? <div className="backlog-mobile-body">{backlogBody}</div> : null}
        </>
      ) : (
        <>
          <div className="backlog-title">{t('尚未安排', 'Unscheduled')}</div>
          {backlogBody}
        </>
      )}
    </aside>
  );

  const weeklyPlanBusy = createWeeklyPlanAction.isPending || acceptWeeklyPlanAction.isPending;

  const sidePanel = weeklyPlan ? (
    <WeeklyPlanPanel
      plan={weeklyPlan}
      timezone={timezone}
      selectedStepIds={selectedWeeklyStepIds}
      includedGoalIds={weeklyGoalFilter}
      busy={weeklyPlanBusy}
      onToggleStep={toggleWeeklyStep}
      onChangeParams={(next) => void createWeeklyPlanAction.run(next)}
      onAccept={() =>
        void acceptWeeklyPlanAction.run({
          planId: weeklyPlan.id,
          version: weeklyPlan.version,
          stepIds: selectedWeeklyStepIds,
        })
      }
      onClose={() => {
        setWeeklyPlan(null);
        setSelectedWeeklyStepIds([]);
      }}
    />
  ) : (
    backlogAside
  );

  return (
    <div className="calendar-page">
      <div className="topbar">
        <h1>{t('日历', 'Calendar')}</h1>
        <div className="topbar-actions">
          <button
            type="button"
            className="btn weekly-plan-trigger"
            disabled={weeklyPlanBusy}
            onClick={() =>
              void createWeeklyPlanAction.run({
                scope: 'auto',
                strategy: 'balanced',
                keep_existing_blocks: true,
              })
            }
          >
            <span>{weeklyPlanBusy ? t('排期中…', 'Planning…') : t('排本周', 'Plan week')}</span>
          </button>
          <button
            type="button"
            className="btn calendar-sync-btn"
            data-tour="calendar-sync"
            onClick={() => navigate('/settings?section=sync')}
          >
            <SyncIcon />
            <span>{t('日历同步', 'Calendar Sync')}</span>
          </button>
          <button
            type="button"
            className="assistant-trigger"
            onClick={(e) => openAssistant(e.currentTarget)}
          >
            <SparkleIcon />
            <span>{t('问 GoalCal', 'Ask GoalCal')}</span>
          </button>
          <button
            type="button"
            className="btn primary"
            onClick={() => {
              const now = DateTime.now().setZone(timezone).plus({ hours: 1 }).startOf('hour');
              openNewEventAt(now);
            }}
          >
            {t('+ 新日程', '+ New event')}
          </button>
        </div>
      </div>

      <p className="subtitle calendar-subtitle">
        {t('固定日程、目标和习惯', 'Fixed events, goals & habits')}
      </p>

      <div className="calendar-toolbar">
        <div className="calendar-date-nav">
          <button
            type="button"
            className="calendar-nav-arrow"
            aria-label={viewMode === 'day' ? t('上一天', 'Prev day') : t('上一周', 'Prev week')}
            onClick={() => handleNav('prev')}
          >
            ‹
          </button>
          <input
            id="calendar-mobile-date"
            type="date"
            aria-label={t('跳转日期', 'Jump to date')}
            className="calendar-date-input tabular-nums"
            value={anchorDate}
            onChange={(e) => handleDateJump(e.target.value)}
          />
          <button
            type="button"
            className="calendar-nav-arrow next"
            aria-label={viewMode === 'day' ? t('下一天', 'Next day') : t('下一周', 'Next week')}
            onClick={() => handleNav('next')}
          >
            ›
          </button>
        </div>

        <div className="calendar-view-seg" role="group" aria-label={t('视图切换', 'Switch view')}>
          <button
            type="button"
            className={`calendar-seg-btn${viewMode === 'week' ? ' active' : ''}`}
            aria-pressed={viewMode === 'week'}
            onClick={() => switchView('week')}
          >
            {t('周', 'Week')}
          </button>
          <button
            type="button"
            className={`calendar-seg-btn${viewMode === 'day' ? ' active' : ''}`}
            aria-pressed={viewMode === 'day'}
            onClick={() => switchView('day')}
          >
            {t('日', 'Day')}
          </button>
        </div>
      </div>

      <ErrorBanner
        error={
          eventsQuery.error ??
          moveAction.actionError ??
          scheduleStepAction.actionError ??
          proposeAction.actionError ??
          habitAction.actionError ??
          createWeeklyPlanAction.actionError ??
          acceptWeeklyPlanAction.actionError
        }
        onRetry={eventsQuery.isError ? () => void eventsQuery.refetch() : undefined}
        onRefresh={() => void invalidateAfterWrite(queryClient)}
      />

      {isMobile ? sidePanel : null}

      {(eventsQuery.data?.sync_conflicts?.length ?? 0) > 0 ? (
        <div className="sync-conflict-banner" role="alert">
          <div className="sync-conflict-head">
            <strong>
              {t(
                `外部日程与 ${eventsQuery.data!.sync_conflicts!.length} 个目标安排冲突`,
                `External calendar overlaps ${eventsQuery.data!.sync_conflicts!.length} goal block(s)`,
              )}
            </strong>
          </div>
          <div className="sync-conflict-list">
            {eventsQuery.data!.sync_conflicts!.map((conflict) => (
              <div key={conflict.block_event_id} className="sync-conflict-row">
                <div className="sync-conflict-copy">
                  <span>
                    {conflict.goal_title ? `${conflict.goal_title} · ` : ''}
                    <strong>{conflict.block_title}</strong>
                    {' '}
                    <span className="tabular-nums">({formatTimeRange(conflict.block_start, conflict.block_end, timezone)})</span>
                    {t(' 与 ', ' overlaps ')}
                    <strong>{conflict.external_title}</strong>
                  </span>
                </div>
                {conflict.step_id != null ? (
                  <button
                    type="button"
                    className="btn small"
                    disabled={proposeAction.isPending}
                    onClick={() => void proposeAction.run(conflict.step_id!)}
                  >
                    {t('找新时间', 'Find new time')}
                  </button>
                ) : null}
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {syncedSources.length > 0 ? (
        <div className="calendar-source-filters" role="group" aria-label={t('筛选日历来源', 'Filter calendar sources')}>
          {syncedSources.map((src) => {
            const isHidden = hiddenSourceIds.includes(src.id);
            return (
              <button
                key={src.id}
                type="button"
                className={`calendar-filter-chip${isHidden ? ' hidden-source' : ''}`}
                aria-pressed={!isHidden}
                onClick={() => toggleSourceVisibility(src.id)}
              >
                <span>{src.name}</span>
              </button>
            );
          })}
        </div>
      ) : null}

      {!eventsQuery.isLoading && !eventsQuery.isError && visibleEvents.length === 0 ? (
        <div className="status-banner info" role="status">
          <div className="status-banner-body">{emptyBannerText}</div>
        </div>
      ) : null}

      <div className={`calendar-layout${isMobile ? ' is-mobile' : ''}`}>
        <div>
          <div className="card-flat calendar-card gc-fc">
            <FullCalendar
              ref={calendarRef}
              plugins={[timeGridPlugin, dayGridPlugin, interactionPlugin, luxonPlugin]}
              initialView={viewMode === 'day' ? 'timeGridDay' : 'timeGridWeek'}
              initialDate={anchorDate}
              timeZone={timezone}
              locale={lang === 'zh' ? zhCnLocale : 'en'}
              firstDay={1}
              headerToolbar={false}
              allDaySlot={hasAllDay}
              slotMinTime="00:00:00"
              slotMaxTime="24:00:00"
              scrollTime="08:00:00"
              slotDuration="00:30:00"
              slotLabelFormat={{ hour: '2-digit', minute: '2-digit', hour12: false }}
              eventTimeFormat={{ hour: '2-digit', minute: '2-digit', hour12: false }}
              height={640}
              nowIndicator
              navLinks={viewMode === 'week'}
              navLinkDayClick={handleNavLinkDayClick}
              selectable={enableDrag}
              selectMirror={enableDrag}
              editable={enableDrag}
              droppable={enableDrag}
              eventInteractive
              events={fcEvents}
              datesSet={handleDatesSet}
              dateClick={handleDateClick}
              select={handleSelect}
              eventClick={handleEventClick}
              eventDrop={handleEventChange}
              eventResize={handleEventChange}
              eventAllow={(drop, event) => {
                const item = backlogHabitCards.get(event?.extendedProps.backlogHabitId);
                if (!item || !('week' in item)) return true;
                const date = DateTime.fromJSDate(drop.start, { zone: item.timezone }).toISODate();
                return Boolean(!drop.allDay && date && item.schedule_from && date >= item.schedule_from && date <= item.end);
              }}
              eventReceive={handleEventReceive}
              eventContent={renderEventContent}
              eventDidMount={(info) => {
                const raw = info.event.extendedProps?.rawEvent as CalendarEvent | undefined;
                if (raw?.source === 'sync' && raw.sync_source_color) {
                  info.el.style.setProperty('--ev-src-color', raw.sync_source_color);
                }
              }}
            />
          </div>

          <div className="legend" aria-label={t('日历图例', 'Calendar legend')}>
            <span className="legend-item">
              <i className="legend-swatch goal" aria-hidden="true" />
              {t('目标时间块', 'Goal block')}
            </span>
            <span className="legend-item">
              <i className="legend-swatch habit" aria-hidden="true" />
              <span aria-hidden="true">↻</span>
              {habitLabels.habit}
            </span>
            <span className="legend-item">
              <i className="legend-swatch manual" aria-hidden="true" />
              {t('固定日程', 'Fixed event')}
            </span>
            <span className="legend-item">
              <i className="legend-swatch protected" aria-hidden="true" />
              {t('保护时段', 'Protected')}
            </span>
          </div>
        </div>

        {!isMobile ? sidePanel : null}
      </div>

      {(() => {
        const liveSelected = selectedEvent
          ? visibleEvents.find((e) => e.id === selectedEvent.id) ?? selectedEvent
          : null;
        return liveSelected ? (
          <EventDialog
            event={liveSelected}
            timezone={timezone}
            onClose={() => setSelectedEvent(null)}
          />
        ) : null;
      })()}

      {newEventRange ? (
        <NewEventDialog
          timezone={timezone}
          initialStartLocal={newEventRange.startLocal}
          initialEndLocal={newEventRange.endLocal}
          onClose={() => setNewEventRange(null)}
          onNewHabit={(start, end) => {
            const startDate = DateTime.fromISO(start, { zone: timezone });
            const endDate = DateTime.fromISO(end, { zone: timezone });
            const minutes = Math.round(endDate.diff(startDate, 'minutes').minutes);
            setNewEventRange(null);
            setNewHabit({ date: startDate.toISODate() || todayIsoDateInZone(timezone),
              time: startDate.isValid ? startDate.toFormat('HH:mm') : '',
              minutes: minutes >= 5 && minutes <= 480 ? minutes : 30 });
          }}
        />
      ) : null}
      {newHabit && <HabitForm timezone={timezone} initial={newHabit} onClose={() => setNewHabit(null)} />}
      {selectedHabit && <HabitOccurrenceDialog
        occurrence={[...backlogHabits, ...habitItems].find((item) => item.id === selectedHabit.item.id) ?? selectedHabit.item}
        startInEditor={selectedHabit.edit} onClose={() => setSelectedHabit(null)} />}
      {selectedWeek && <HabitOccurrenceDialog week={[...backlogHabitWeeks, ...habitWeeks].find((week) => week.habit_id === selectedWeek.habit_id && week.week === selectedWeek.week) ?? selectedWeek}
        onClose={() => setSelectedWeek(null)} />}
    </div>
  );
}
