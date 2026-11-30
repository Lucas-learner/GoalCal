export interface User {
  id: number;
  name: string;
  email?: string | null;
  timezone: string;
  lang?: string;
  theme?: string;
  calendar_palette?: string;
  onboarding?: string;
  desktop?: boolean;
  desktop_setup_required?: boolean;
  can_manage?: boolean;
}

export interface DesktopModelSettings {
  base_url: string;
  model: string;
  configured: boolean;
}

export type DesktopAIMode = 'managed' | 'personal';

export interface DesktopAccount {
  username: string;
  email?: string | null;
  mode: DesktopAIMode;
  status: 'available' | 'signed_out' | 'offline' | 'unavailable' | 'session_expired' | 'quota_exhausted';
  can_manage?: boolean;
}

export type StepStatus = 'todo' | 'done' | 'dropped';

export interface Step {
  id: number;
  goal_id: number;
  title: string;
  outcome: string;
  est_min: number;
  status: StepStatus | string;
  milestone: string;
  version: string;
  scheduled_event?: CalendarEvent | null;
  active_execution?: Execution | null;
  energy?: number;
  kind?: string;
  seq?: number;
}

export type GoalStatus = 'active' | 'done' | 'paused' | 'archived';

export interface Goal {
  id: number;
  title: string;
  outcome: string;
  deadline: string | null;
  status: GoalStatus | string;
  pinned: boolean;
  version: string;
  progress: number;
  steps: Step[];
  outline?: string[];
  template_key?: string;
}

export type EventKind = 'block' | 'external' | 'buffer' | 'habit';
export type EventStatus = 'planned' | 'done' | 'partial' | 'missed' | 'skipped' | 'moved';

export interface CalendarEvent {
  id: number;
  title: string;
  start: string;
  end: string;
  kind: EventKind | string;
  status: EventStatus | string;
  source?: string;
  sync_source_id?: number | null;
  all_day?: boolean;
  sync_source_name?: string | null;
  sync_source_color?: string | null;
  blocks_scheduling?: boolean;
  step_id: number | null;
  step_version?: string | null;
  goal_id: number | null;
  goal_title: string | null;
  version: string;
  habit?: HabitOccurrence;
}

export type HabitStatus = 'active' | 'paused' | 'archived';

export interface HabitRule {
  title: string;
  mode: 'fixed' | 'weekly';
  weekdays: number[];
  est_min: number;
  start_time: string | null;
  weekly_target: number | null;
}

export interface HabitOccurrence {
  id: string;
  habit_id: number;
  title: string;
  date: string;
  today: string;
  timezone: string;
  mode: HabitRule['mode'];
  est_min: number;
  status: 'pending' | 'done' | 'skipped' | 'missed';
  can_record: boolean;
  reason: string | null;
  event_id: number | null;
  start: string | null;
  end: string | null;
  version: string;
  habit_version: string;
}

export interface HabitProgress {
  habit_id: number;
  title: string;
  est_min: number;
  version: string;
  timezone: string;
  week: string;
  end: string;
  today: string;
  done: number;
  target: number;
  mode: HabitRule['mode'];
  schedule_from: string | null;
  partial: boolean;
  offer?: HabitOccurrence;
}

export interface Habit {
  id: number;
  status: HabitStatus;
  pinned?: boolean;
  goal_id: number | null;
  goal_title: string | null;
  goal_status: string | null;
  timezone: string;
  today: string;
  start_date: string;
  version: string;
  rule: HabitRule;
  upcoming_rule: { date: string; rule: HabitRule } | null;
  progress: HabitProgress | null;
  next: HabitOccurrence | null;
  next_unscheduled?: HabitOccurrence | null;
  next_week?: HabitProgress | null;
}

export interface HabitSlotCandidate {
  start: string;
  end: string;
  date: string;
  reasons: string[];
}

export interface HabitDetail extends Habit {
  through: string;
  week_items: HabitOccurrence[];
  history: HabitOccurrence[];
  weeks: HabitProgress[];
  scheduled: HabitOccurrence[];
}

export interface HabitPreview {
  effective_date: string;
  week: string;
  weekly_target: number | null;
  slots: { date: string; start: string | null; end: string | null; reason: string | null }[];
  replaces: string[];
}

export interface HabitActionBody {
  date: string;
  version?: string;
  habit_version?: string;
  action: 'schedule' | 'done' | 'skip' | 'cancel' | 'restore' | 'start';
  target_date?: string;
  start?: string;
  minutes?: number;
}

export interface HabitRange {
  items: HabitOccurrence[];
  weeks: HabitProgress[];
}

export type ExecutionStatus = 'running' | 'completed' | 'adjusted';

export interface Execution {
  id: string | number;
  event_id: number | null;
  step_id: number | null;
  habit_id?: number | null;
  habit_occurrence_id?: string | null;
  goal_title: string;
  step_title: string;
  started_at: string;
  expected_end_at: string;
  status: ExecutionStatus | string;
  version: string;
}

export interface ProposalCandidate {
  start: string;
  end: string;
  reasons: string[];
  score: number;
}

export interface Proposal {
  id: string;
  version: string;
  status: string;
  goal_id: number;
  goal_title: string;
  step_id: number;
  step_title: string;
  expires_at: string;
  candidates: ProposalCandidate[];
}

export interface MutationResult {
  message: string;
  event?: CalendarEvent;
  execution?: Execution;
  proposal?: Proposal;
  goal?: Goal;
  operation_id?: string;
}

export interface DraftStep {
  title: string;
  outcome: string;
  est_min: number;
  energy: number;
  kind: string;
  milestone: string;
}

export interface Draft {
  id: string;
  title: string;
  deadline: string | null;
  outline: string[];
  steps: DraftStep[];
  source: string;
  version: string;
}

export interface GoalIntakeOption {
  id: string;
  label: string;
  suggested_title?: string | null;
  suggested_deadline?: string | null;
  adjusted_scope?: string | null;
}

export interface GoalIntakeQuestion {
  id: string;
  prompt: string;
  options: GoalIntakeOption[];
}

export interface GoalIntakeResponse {
  needs_calibration: boolean;
  conflict_kind: 'none' | 'scope_vs_time' | 'vague_target' | 'missing_baseline' | string;
  suggested_title: string;
  suggested_outcome?: string;
  reason?: string;
  questions: GoalIntakeQuestion[];
  source?: string;
}

export interface TimeWindow {
  days: number[];
  start: string;
  end: string;
}

export interface Availability {
  available_windows: TimeWindow[];
  protected_windows: TimeWindow[];
  preferred_windows: TimeWindow[];
  buffer_minutes: number;
  max_goal_minutes_per_day: number;
  version: string;
}

export interface AssistantMessage {
  id: string | number;
  role: 'user' | 'assistant' | string;
  content: string;
}

export interface CreateGoalIntent {
  title: string;
  deadline?: string | null;
}

export interface CreateHabitIntent {
  title: string;
  weekdays?: number[];
  weekly_target?: number;
  est_min?: number;
  start_time?: string;
}

export interface ReplanGoalIntent {
  goal_id: number;
  goal_title: string;
  goal_version: string;
  deadline?: string | null;
  previous_deadline?: string | null;
  steps_changed?: boolean;
  outline: string[];
  steps: DraftStep[];
  source?: string;
  instruction?: string;
}

export interface AssistantState {
  messages: AssistantMessage[];
  proposal: Proposal | null;
  version: string;
  create_goal?: CreateGoalIntent;
  create_habit?: CreateHabitIntent;
  replan_goal?: ReplanGoalIntent;
}

export interface AssistantTurnResponse extends AssistantState {
  message?: string;
  operation_id?: string;
  goal?: Goal;
}

export interface TodayNext {
  goal: Goal;
  step: Step;
  event: CalendarEvent | null;
}

export interface TodayResponse {
  date: string;
  timezone: string;
  next: TodayNext | null;
  execution: Execution | null;
  recovery: CalendarEvent[];
  events: CalendarEvent[];
  habits?: HabitRange;
  habit_next?: HabitOccurrence | null;
  sync_conflicts?: SyncConflict[];
}

export interface GoalsListResponse {
  goals: Goal[];
}

export interface CalendarEventsResponse {
  events: CalendarEvent[];
  habits?: HabitRange;
  sync_conflicts?: SyncConflict[];
}

export interface StepUpdateResponse {
  message: string;
  goal: Goal;
  operation_id?: string;
}

export interface IcsImportResponse {
  message: string;
  count: number;
}

export interface CalendarFeed {
  enabled: boolean;
  path: string | null;
  include_blocks: boolean;
  include_habits: boolean;
  include_manual: boolean;
  rotated_at: string | null;
  last_accessed_at: string | null;
  version: string | null;
}

export interface CalendarAlarmPrefs {
  enabled: boolean;
  block_minutes: number | null;
  habit_minutes: number | null;
  manual_minutes: number | null;
  version: string | null;
}

export interface CalendarAlarmsMutationResponse {
  alarms: CalendarAlarmPrefs;
  queued_push?: number;
  message: string;
}

export interface EmailDigestPrefs {
  enabled: boolean;
  morning_focus: boolean;
  morning_time: string;
  evening_wrapup: boolean;
  evening_time: string;
  weekly_habit_nudge: boolean;
  goal_stall_nudge: boolean;
  weekly_review: boolean;
  weekly_review_time: string;
  quiet_start: string;
  quiet_end: string;
  daily_cap: number;
  version: string | null;
}

export interface ReminderEmailChannelStatus {
  smtp_configured: boolean;
  from_address: string;
  user_email: string | null;
}

export interface NotificationLogItem {
  id: number;
  channel: string;
  kind: string;
  subject: string;
  status: 'pending' | 'sent' | 'skipped' | 'dead' | string;
  sent_at: string | null;
  scheduled_for: string | null;
}

export interface RemindersState {
  calendar_alarms: CalendarAlarmPrefs;
  calendar_sync_connected: {
    two_way: boolean;
    feed: boolean;
  };
  email_digests: EmailDigestPrefs;
  email_channel: ReminderEmailChannelStatus;
  recent_notifications: NotificationLogItem[];
}

export interface EmailRemindersMutationResponse {
  email_digests: EmailDigestPrefs;
  message: string;
}

export interface ProviderCapability {
  configured: boolean;
  label: string;
}

export interface CalendarConnection {
  id: number;
  provider: 'caldav' | 'google' | 'outlook' | string;
  account_label: string;
  server_url: string;
  username: string;
  status: 'active' | 'reauth_required' | 'error' | string;
  last_error: string;
  created_at: string | null;
  version: string;
}

export interface SyncConflict {
  block_event_id: number;
  block_title: string;
  block_start: string;
  block_end: string;
  step_id: number | null;
  goal_id: number | null;
  goal_title: string | null;
  external_event_id: number;
  external_title: string;
  external_start: string;
  external_end: string;
  source_name: string;
  source_color: string;
}

export interface CalendarSource {
  id: number;
  connection_id?: number | null;
  provider: 'ics_url' | 'caldav' | 'google' | 'outlook' | string;
  direction: 'inbound' | 'outbound' | 'bidirectional' | string;
  name: string;
  url: string;
  remote_calendar_id?: string;
  color?: string;
  blocks_scheduling?: boolean;
  all_day_mode?: 'ignore' | 'show' | 'busy' | string;
  writable?: boolean;
  is_goalcal_calendar?: boolean;
  outbox_pending?: number;
  enabled: boolean;
  sync_interval_minutes: number;
  last_synced_at: string | null;
  last_status: 'idle' | 'ok' | 'error' | string;
  last_error: string;
  last_added: number;
  last_updated: number;
  last_removed: number;
  last_skipped: number;
  version: string;
}

export interface CalendarSyncState {
  feed: CalendarFeed;
  alarms?: CalendarAlarmPrefs;
  providers?: Record<string, ProviderCapability>;
  connections?: CalendarConnection[];
  sources: CalendarSource[];
  conflicts?: SyncConflict[];
}

export interface CalendarConnectionMutationResponse {
  connection: CalendarConnection;
  sources: CalendarSource[];
  queued_push?: number;
  message: string;
}

export interface CalendarConnectionDeleteResponse {
  removed_events: number;
  message: string;
}

export interface CalendarFeedMutationResponse {
  feed: CalendarFeed;
  message: string;
}

export interface CalendarSourceMutationResponse {
  source: CalendarSource;
  message: string;
  added?: number;
  updated?: number;
  removed?: number;
  skipped?: number;
}

export interface CalendarSourceSyncResponse {
  ok: boolean;
  source: CalendarSource;
  message: string;
  added: number;
  updated: number;
  removed: number;
  skipped: number;
}

export interface CalendarSourceDeleteResponse {
  message: string;
  removed_events: number;
}

export interface MetricsResponse {
  acceptance_rate?: number | null;
  recovery_rate_72h?: number | null;
  progress_rate?: number | null;
  acceptance?: number | null;
  recovery_72h?: number | null;
  progress?: number | null;
  [key: string]: unknown;
}

export type FeedbackCategory =
  | '功能问题'
  | 'AI 理解或计划问题'
  | '速度或连接问题'
  | '建议或其他';

export interface FeedbackResponse {
  id: number;
  message: string;
}

export type WeeklyPlanScope = 'auto' | 'this_week' | 'next_week';
export type WeeklyPlanStrategy = 'balanced' | 'deadline' | 'pinned';

export interface WeeklyPlanAvailableGoal {
  goal_id: number;
  title: string;
  pinned: boolean;
  deadline: string | null;
  todo_count: number;
}

export interface WeeklyPlanCapacity {
  free_minutes: number;
  weekly_limit_minutes: number;
  existing_minutes: number;
  planned_minutes: number;
}

export interface WeeklyPlanGoalSummary {
  goal_id: number;
  goal_title: string;
  pinned: boolean;
  deadline: string | null;
  weight: number;
  existing_minutes: number;
  planned_minutes: number;
  planned_count: number;
  total_todo_minutes: number;
}

export interface WeeklyPlanItem {
  goal_id: number;
  goal_title: string;
  step_id: number;
  step_title: string;
  milestone: string;
  est_min: number;
  start: string;
  end: string;
  score: number;
  reasons: string[];
  replaces_event_id: number | null;
}

export interface WeeklyPlanUnscheduled {
  goal_id: number;
  goal_title: string;
  step_id: number;
  step_title: string;
  est_min: number;
  reason_code: string;
  reason: string;
}

export interface WeeklyPlan {
  id: string;
  version: string;
  status: string;
  scope: 'this_week' | 'next_week' | string;
  strategy: WeeklyPlanStrategy | string;
  keep_existing_blocks: boolean;
  week_start: string;
  week_end: string;
  window_start: string;
  window_end: string;
  expires_at: string;
  available_goals: WeeklyPlanAvailableGoal[];
  capacity: WeeklyPlanCapacity;
  goal_summaries: WeeklyPlanGoalSummary[];
  items: WeeklyPlanItem[];
  unscheduled: WeeklyPlanUnscheduled[];
}

export interface WeeklyPlanAcceptResponse {
  message: string;
  accepted_count: number;
  events: CalendarEvent[];
  operation_id?: string;
}
