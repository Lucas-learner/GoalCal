import { useEffect, useState } from 'react';
import { BrandMark } from '../components/BrandMark';
import { useI18n } from '../i18n';
import {
  AssistantDemo,
  CalendarSyncDemo,
  HabitDemo,
  HeroProduct,
  ReminderDemo,
  StoryVisual,
  type StoryIndex,
} from './ProductVisuals';

const GITHUB_URL = 'https://github.com/Lucas-learner/GoalCal';
const MACOS_RELEASE_URL = 'https://github.com/Lucas-learner/GoalCal/releases';

function GitHubIcon() {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
    </svg>
  );
}

function AppleIcon() {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <path d="M12.66 8.47c-.02-2.02 1.65-2.99 1.72-3.04-.94-1.37-2.4-1.56-2.92-1.58-1.23-.13-2.42.74-3.05.74-.63 0-1.6-.72-2.63-.7-1.35.02-2.6.79-3.29 2-.1 0 0 0 0 0-1.41 2.44-.36 6.06 1.01 8.04.67.97 1.47 2.06 2.52 2.02 1.01-.04 1.39-.65 2.61-.65 1.22 0 1.56.65 2.63.63 1.09-.02 1.77-.98 2.44-1.95.77-1.12 1.09-2.21 1.11-2.27-.02-.01-2.13-.82-2.15-3.24ZM10.65 2.63c.56-.68.94-1.62.84-2.56-.81.03-1.79.54-2.37 1.22-.52.6-.98 1.56-.85 2.48.9.07 1.82-.46 2.38-1.14Z" />
    </svg>
  );
}

function ShareIcon() {
  return (
    <svg className="edition-inline-icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M8 2.25v7.5" />
      <path d="M5.25 5 8 2.25 10.75 5" />
      <path d="M3.25 7.75v4.5a1.5 1.5 0 0 0 1.5 1.5h6.5a1.5 1.5 0 0 0 1.5-1.5v-4.5" />
    </svg>
  );
}

function useReducedMotion() {
  const [reduced, setReduced] = useState(() => typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return undefined;
    const query = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setReduced(query.matches);
    query.addEventListener('change', update);
    return () => query.removeEventListener('change', update);
  }, []);
  return reduced;
}

function Brand() {
  return <span className="intro-brand"><BrandMark /><span>GoalCal</span></span>;
}

export function IntroPage() {
  const { lang, t, setPreference } = useI18n();
  const reducedMotion = useReducedMotion();
  const [activeStory, setActiveStory] = useState<StoryIndex>(0);
  const [openFaq, setOpenFaq] = useState<number | null>(null);

  const faqs = [
    {
      question: t('GoalCal 和普通待办清单、系统日历有什么区别？', 'How is GoalCal different from a to-do list or a regular calendar?'),
      answer: t(
        '普通待办清单只记录任务不落时间，系统日历只记录固定日程不帮拆解目标。GoalCal 把两者连起来：帮你把长期目标拆成具体行动，在日历里找到合适空档，并持续跟踪推进。',
        'To-do lists pile up tasks without time, while calendars track fixed events without breaking down big goals. GoalCal connects both: turning long-term goals into concrete steps, placing them in open slots, and tracking your progress.',
      ),
    },
    {
      question: t('计划赶不上变化，某天没完成或临时有事怎么办？', 'What if my schedule changes or I miss a day?'),
      answer: t(
        '不会打乱全部进度。GoalCal 会保留已完成记录，自动检测时间冲突，帮你顺延或重新安排后续步骤，不需要从头再来。',
        'You never lose what you already finished. GoalCal keeps your completed progress, detects conflicts, and helps you shift or replan upcoming steps without starting over.',
      ),
    },
    {
      question: t('AI 会擅自修改我的日程吗？需要自己配置 AI 吗？', 'Will AI change my calendar without asking? Do I need my own AI setup?'),
      answer: t(
        '不会。AI 只负责澄清目标、起草计划和推荐时段，所有保存和排期都由你确认。Web 版自带云端 AI 服务开箱即用；macOS 本机版既可登录使用云端 AI 服务，也支持自备 AI 服务。',
        'Never. AI drafts plans, clarifies goals, and suggests slots, but nothing is saved or scheduled until you confirm. The Web App includes hosted AI service out of the box; the macOS Native App supports both hosted AI service and your own AI setup.',
      ),
    },
    {
      question: t('支持哪些外部日历？会改动我原有的日程吗？', 'Which calendars are supported? Will it modify my existing events?'),
      answer: t(
        '支持 Apple 日历、Google 日历，以及任何支持 ICS 订阅链接的日历。GoalCal 会创建独立的专属子日历存放目标行动，并参考已有日程避让冲突，不会修改你原来的日程。',
        'GoalCal supports Apple Calendar, Google Calendar, and any calendar with an ICS subscription link. It places goal actions in a dedicated GoalCal sub-calendar and reads existing events to avoid conflicts—never overwriting your original schedule.',
      ),
    },
    {
      question: t('除了长期目标，日常习惯也能管理吗？', 'Can I track daily or weekly habits, not just long-term goals?'),
      answer: t(
        '可以。既支持固定日期的习惯，也支持「每周完成 3 次」这类弹性习惯，支持排入日历、打卡完成与事后补记。',
        'Yes. You can set fixed-day habits or flexible weekly targets (such as 3 times a week), with calendar scheduling, completion check-ins, and backfill.',
      ),
    },
    {
      question: t('手机和电脑怎么用最方便？Web 版和 macOS 本机版数据互通吗？', 'How do I use GoalCal across phone and Mac? Do Web and macOS Native share data?'),
      answer: t(
        '手机和电脑浏览器可直接用 Web 版，在 Safari 中「分享 → 添加到主屏幕 / 程序坞」即可获得独立应用图标与窗口体验，且共享同一份云端数据。macOS 本机版数据保存在本地设备，适合离线使用，目前与云端数据各自独立。',
        'Use the Web App in any browser, or add it via Safari (Share → Add to Home Screen / Dock) for a standalone app experience—all synced to your cloud account. The macOS Native App stores data locally on your Mac for offline use and stays separate from cloud data.',
      ),
    },
  ];

  const stories = [
    {
      number: '01',
      label: t('澄清目标', 'Clarify'),
      description: t('先从一句话开始。信息不够时，GoalCal 会先追问，再生成草稿。', 'Start with one sentence. GoalCal asks for missing details before generating a draft.'),
    },
    {
      number: '02',
      label: t('修改草稿', 'Revise'),
      description: t('检查、编辑或重新生成，合适再保存。', 'Review, edit, or regenerate. Save when you’re ready.'),
    },
    {
      number: '03',
      label: t('安排时间', 'Schedule'),
      description: t('选择推荐时段，或自定义时间。', 'Pick a suggested slot or set a custom time.'),
    },
    {
      number: '04',
      label: t('当天执行', 'Start'),
      description: t('打开「今天」，开始训练并记录进度。', 'Open Today to start training and log progress.'),
    },
    {
      number: '05',
      label: t('批量安排', 'Plan week'),
      description: t('把多个目标的步骤排进一周，检查后一次采纳。', 'Schedule steps from multiple goals, review the week, and accept them together.'),
    },
  ];

  useEffect(() => {
    document.title = lang === 'zh' ? 'GoalCal — 把长期目标，变成今天能做的一步' : 'GoalCal — Turn a long-term goal into something you can do today';
    document.querySelector('meta[name="description"]')?.setAttribute('content', lang === 'zh'
      ? 'GoalCal 帮你把长期目标拆成具体行动，在日历里安排时间，并在计划有变时保留进度。'
      : 'GoalCal turns long-term goals into concrete actions, finds time on your calendar, and helps you adjust what’s ahead without losing progress.');
  }, [lang]);

  useEffect(() => {
    const elements = Array.from(document.querySelectorAll<HTMLElement>('[data-reveal]'));
    if (reducedMotion || typeof IntersectionObserver === 'undefined') {
      elements.forEach((element) => element.classList.add('is-visible'));
      return undefined;
    }
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12, rootMargin: '0px 0px -8% 0px' });
    elements.forEach((element) => observer.observe(element));
    return () => observer.disconnect();
  }, [reducedMotion]);

  useEffect(() => {
    const chapters = Array.from(document.querySelectorAll<HTMLElement>('[data-story-index]'));
    let frame = 0;
    const update = () => {
      frame = 0;
      const center = window.innerHeight * 0.42;
      const nearest = chapters.reduce<{ index: StoryIndex; distance: number }>((best, chapter) => {
        const rect = chapter.getBoundingClientRect();
        const distance = rect.top <= center && rect.bottom >= center
          ? 0
          : Math.min(Math.abs(rect.top - center), Math.abs(rect.bottom - center));
        return distance < best.distance
          ? { index: Number(chapter.dataset.storyIndex) as StoryIndex, distance }
          : best;
      }, { index: 0 as StoryIndex, distance: Number.POSITIVE_INFINITY });
      setActiveStory(nearest.index);
    };
    const schedule = () => {
      if (!frame) frame = window.requestAnimationFrame(update);
    };
    update();
    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', schedule);
    return () => {
      window.removeEventListener('scroll', schedule);
      window.removeEventListener('resize', schedule);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, []);

  const goToStory = (index: StoryIndex) => {
    setActiveStory(index);
    document.getElementById(`story-${index}`)?.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'start' });
  };

  return (
    <div className="intro-page" id="top">
      <a className="intro-skip-link" href="#main">{t('跳到主要内容', 'Skip to content')}</a>
      <header className="intro-nav">
        <div className="intro-nav-inner">
          <a href="#top" aria-label={t('GoalCal 首页', 'GoalCal home')}><Brand /></a>
          <div className="intro-nav-actions">
            <a
              className="intro-github"
              href={GITHUB_URL}
              target="_blank"
              rel="noopener noreferrer"
              aria-label="GitHub"
              title="GitHub"
            >
              <GitHubIcon />
            </a>
            <div className="intro-language" role="group" aria-label={t('语言', 'Language')}>
              <button type="button" className={lang === 'zh' ? 'active' : ''} aria-pressed={lang === 'zh'} onClick={() => setPreference('zh')}>中</button>
              <button type="button" className={lang === 'en' ? 'active' : ''} aria-pressed={lang === 'en'} onClick={() => setPreference('en')}>EN</button>
            </div>
            <a className="intro-login" href="/_goalcal/login?next=/app/">{t('登录', 'Log in')}</a>
            <a className="intro-nav-cta" href="/_goalcal/register?next=/app/">{t('注册', 'Sign up')}</a>
          </div>
        </div>
      </header>

      <main id="main">
        <section className="intro-hero" aria-labelledby="hero-title">
          <div className="hero-grid-pattern" aria-hidden="true" />
          <div className="hero-orbit orbit-one" aria-hidden="true" />
          <div className="hero-orbit orbit-two" aria-hidden="true" />
          <div className="intro-container hero-content">
            <div className="hero-eyebrow"><span className="eyebrow-pulse" />{t('为目标找到节奏', 'A RHYTHM FOR YOUR AMBITIONS')}<span>Goal → Cal</span></div>
            <h1 id="hero-title">{t('把长期目标，', 'Turn a long-term goal')}<br /><span>{t('变成今天', 'into something ')}<br className="hero-title-mobile-break" />{t('能做的一步。', 'you can do today.')}</span></h1>
            <p className="hero-subtitle">{t('说出目标，拆成行动，在日历里安排时间。计划有变时，保留进度，继续向前。', 'Turn your goal into actions and make time for them. When plans change, keep your progress and adjust what’s next.')}</p>
            <div className="hero-actions">
              <a className="intro-button primary" href="/_goalcal/register?next=/app/">{t('开始使用', 'Get started')}<span aria-hidden="true">↗</span></a>
              <a className="intro-button secondary" href="#how-it-works">{t('看看它如何工作', 'See how it works')}<span aria-hidden="true">↓</span></a>
            </div>
            <div className="hero-macos">
              <a href={MACOS_RELEASE_URL} target="_blank" rel="noopener noreferrer">
                <AppleIcon />
                <span>{t('下载 macOS 本机版（Apple Silicon）', 'Download for macOS (Apple Silicon)')}</span>
                <span aria-hidden="true">↗</span>
              </a>
            </div>
            <div className="hero-value-line"><span>{t('澄清目标', 'Clarify')}</span><i /><span>{t('灵活计划', 'Plan')}</span><i /><span>{t('专注今天', 'Focus')}</span><i /><span>{t('随时调整', 'Adapt')}</span></div>
            <HeroProduct />
          </div>
        </section>

        <section className="story-section" id="how-it-works" aria-labelledby="story-heading">
          <div className="intro-container">
            <div className="section-heading story-section-heading" data-reveal>
              <div><span className="section-kicker">{t('如何工作', 'HOW IT WORKS')}</span><h2 id="story-heading">{t('不是管理每一分钟。', 'It’s not about managing every minute.')}<br /><span>{t('是让每一步，都有着落。', 'It’s about giving every step a place.')}</span></h2></div>
              <p>{t('以「8 周内完成人生第一个 10 公里」为例，从一句目标到第一次训练。', 'From “my first 10K in eight weeks” to the first training session.')}</p>
            </div>
            <div className={`story-layout story-active-${activeStory}`}>
              <div className="story-copy-column">
                {stories.map((story, index) => <article className={`story-chapter${activeStory === index ? ' active' : ''}`} id={`story-${index}`} data-story-index={index} key={story.number}>
                  <h3><span className="story-chapter-number">{story.number}</span>{story.label}</h3>
                  <p>{story.description}</p>
                  <div className="story-mobile-visual" aria-hidden="true"><StoryVisual story={index as StoryIndex} /></div>
                </article>)}
              </div>
              <div className="story-sticky-column">
                <div className="story-sticky-stage">
                  <div className="story-progress" role="group" aria-label={t('产品步骤', 'Product story chapters')}>
                    {stories.map((story, index) => <button type="button" className={activeStory === index ? 'active' : ''} aria-current={activeStory === index ? 'step' : undefined} onClick={() => goToStory(index as StoryIndex)} key={story.number}><span>{story.number}</span>{story.label}</button>)}
                  </div>
                  <div className="story-stage-visual" aria-hidden="true"><StoryVisual story={activeStory} /></div>
                  <div className="story-stage-caption"><span>{stories[activeStory].number} / 05</span><i /><p>{stories[activeStory].label}</p><span>{t('滚动继续', 'SCROLL TO CONTINUE')} ↓</span></div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="features-section" id="features" aria-labelledby="features-heading">
          <div className="intro-container">
            <div className="section-heading features-heading" data-reveal>
              <div><span className="section-kicker">{t('与生活连接', 'CONNECTED TO REAL LIFE')}</span><h2 id="features-heading">{t('生活的变量，\n也是计划的一部分。', 'Real life is part of the plan.')}</h2></div>
              <p>{t('连接已有日历，让目标、习惯和提醒进入真实生活。', 'Bring goals, habits, and reminders into the calendar you already use.')}</p>
            </div>
            <div className="feature-bento">
              <article className="feature-card sync-feature" data-reveal>
                <div className="feature-card-copy"><span className="section-kicker">CALENDAR SYNC</span><h3>{t('你的日历，终于一起工作。', 'Your calendars, finally working together.')}</h3><p>{t('在同一日历查看外部日程和 GoalCal 行动。', 'See external events and GoalCal actions together.')}</p><div className="feature-point-list"><span><b>01</b>{t('专属 GoalCal 子日历', 'A dedicated GoalCal calendar')}</span><span><b>02</b>{t('来源配色与排期避让', 'Source colors and scheduling controls')}</span><span><b>03</b>{t('冲突检测与一键重排', 'Conflict detection and one-click replanning')}</span></div></div>
                <CalendarSyncDemo />
              </article>
              <article className="feature-card habit-feature" data-reveal>
                <div className="feature-card-copy"><span className="section-kicker">FLEXIBLE HABITS</span><h3>{t('习惯有固定，\n也有弹性。', 'Structure for habits. Flexibility for life.')}</h3><p>{t('固定日或每周次数，都能安排、完成与补记。', 'Fixed days or weekly frequency, with scheduling, completion, and backfill.')}</p></div>
                <HabitDemo />
              </article>
              <article className="feature-card assistant-feature" data-reveal>
                <div className="feature-card-copy"><span className="section-kicker">ASK GOALCAL</span><h3>{t('GoalCal 助手。\n从一句话，到下一步。', 'GoalCal Assistant. From one sentence to the next step.')}</h3><p>{t('起草目标与习惯，查找空档，安排或调整日程。', 'Draft goals and habits, find time, and schedule or adjust your calendar.')}</p></div>
                <AssistantDemo />
              </article>
              <article className="feature-card reminder-feature" data-reveal>
                <div className="feature-card-copy"><span className="section-kicker">GENTLE REMINDERS</span><h3>{t('提醒，但不轰炸。', 'A nudge, not a notification storm.')}</h3><p>{t('系统日历到点提醒，邮件发送早晚摘要与每周复盘。支持免打扰和合并发送。', 'Calendar alarms, daily email digests, and weekly reviews—with quiet hours and grouped delivery.')}</p></div>
                <ReminderDemo />
              </article>
              <article className="feature-card editions-feature" data-reveal>
                <div className="feature-card-copy editions-header">
                  <span className="section-kicker">WAYS TO USE</span>
                  <h3>{t('在线即用，放到桌面，或留在你的 Mac 上。', 'Use it online, pin it as an app, or keep it local on your Mac.')}</h3>
                  <p>{t('按你的习惯选择：浏览器随时打开、从 Safari 添加到桌面，或离线运行在 Mac。', 'Choose what fits your routine: open in a browser, pin from Safari, or run offline on Mac.')}</p>
                </div>
                <div className="editions-grid">
                  <div className="edition-panel">
                    <div className="edition-panel-top">
                      <span className="section-kicker">WEB APP</span>
                      <span className="edition-badge">{t('推荐入门', 'Instant start')}</span>
                    </div>
                    <h4>{t('Web 在线版', 'Web App')}</h4>
                    <p>{t('浏览器打开即用，电脑与手机随时同步。', 'Open in any browser across desktop and mobile.')}</p>
                    <div className="feature-point-list">
                      <span><b>01</b><span>{t('免安装，登录即可访问同一份计划', 'No install — sign in anywhere')}</span></span>
                      <span><b>02</b><span>{t('支持日历双向同步与邮件摘要', 'Calendar sync and email digests')}</span></span>
                      <span><b>03</b><span>{t('开箱即用，无需额外配置', 'Ready to use out of the box')}</span></span>
                    </div>
                    <a className="edition-link" href="/_goalcal/register?next=/app/">
                      <span>{t('开始使用 Web 版', 'Get started on Web')}</span>
                      <span aria-hidden="true">↗</span>
                    </a>
                  </div>
                  <div className="edition-panel edition-panel-safari">
                    <div className="edition-panel-top">
                      <span className="section-kicker">SAFARI WEB APP</span>
                      <span className="edition-badge">iPhone · iPad · Mac</span>
                    </div>
                    <h4>{t('添加到主屏幕 / 程序坞', 'Home Screen & Dock')}</h4>
                    <p>{t('免下载，从 Safari 保存为独立应用图标。', 'Save from Safari as a standalone app icon.')}</p>
                    <div className="feature-point-list">
                      <span><b>01</b><span>{lang === 'zh' ? <>iPhone / iPad：轻点 Safari「分享」<ShareIcon />→「添加到主屏幕」</> : <>iPhone / iPad: Share <ShareIcon /> → Add to Home Screen</>}</span></span>
                      <span><b>02</b><span>{lang === 'zh' ? <>Mac：点击 Safari「分享」<ShareIcon />→「添加到程序坞」</> : <>Mac: Share <ShareIcon /> → Add to Dock</>}</span></span>
                      <span><b>03</b><span>{t('独立窗口打开，数据与 Web 版实时同步', 'Opens like an app, synced with Web')}</span></span>
                    </div>
                    <a className="edition-link" href="/_goalcal/login?next=%2Fapp%2F%3Finstall%3Dsafari">
                      <span>{t('进入应用并添加', 'Open app to add')}</span>
                      <span aria-hidden="true">↗</span>
                    </a>
                  </div>
                  <div className="edition-panel edition-panel-local">
                    <div className="edition-panel-top">
                      <span className="section-kicker">MACOS NATIVE</span>
                      <span className="edition-badge">Apple Silicon</span>
                    </div>
                    <h4>{t('macOS 本机版', 'macOS Native App')}</h4>
                    <p>{t('独立运行在你的 Mac，数据保存在本地。', 'Runs natively on your Mac with local data.')}</p>
                    <div className="feature-point-list">
                      <span><b>01</b><span>{t('数据存在本机，无需账号即可离线使用', 'Data stays on your Mac — works offline')}</span></span>
                      <span><b>02</b><span>{t('支持自备 AI 服务，或登录使用云端 AI 服务', 'Use your own AI setup or hosted AI service')}</span></span>
                      <span><b>03</b><span>{t('免费开源安装包，直接下载即可运行', 'Free open-source installer, ready to run')}</span></span>
                    </div>
                    <a className="edition-link" href={MACOS_RELEASE_URL} target="_blank" rel="noopener noreferrer">
                      <AppleIcon />
                      <span>{t('下载 macOS 本机版', 'Download for macOS')}</span>
                      <span aria-hidden="true">↗</span>
                    </a>
                  </div>
                </div>
              </article>
            </div>
          </div>
        </section>

        <section className="faq-section" id="faq" aria-labelledby="faq-heading">
          <div className="intro-container">
            <div className="section-heading faq-heading" data-reveal>
              <div>
                <span className="section-kicker">FAQ</span>
                <h2 id="faq-heading">{t('常见问题', 'Frequently asked questions')}</h2>
              </div>
              <p>{t('关于 GoalCal 的使用方式、日历安全与多端同步。', 'Quick answers about how GoalCal works with your goals, calendars, and devices.')}</p>
            </div>
            <div className="faq-list" data-reveal>
              {faqs.map((item, index) => {
                const expanded = openFaq === index;
                return (
                  <div className={`faq-item${expanded ? ' open' : ''}`} key={index}>
                    <h3>
                      <button
                        type="button"
                        className="faq-trigger"
                        aria-expanded={expanded}
                        aria-controls={`faq-answer-${index}`}
                        onClick={() => setOpenFaq(expanded ? null : index)}
                      >
                        <span>{item.question}</span>
                        <span className="faq-icon" aria-hidden="true">
                          <svg viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
                            <path d="M2.5 7h9" />
                            {!expanded ? <path d="M7 2.5v9" /> : null}
                          </svg>
                        </span>
                      </button>
                    </h3>
                    {expanded ? (
                      <div className="faq-answer" id={`faq-answer-${index}`}>
                        <p>{item.answer}</p>
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        <section className="intro-closing">
          <div className="closing-grid" aria-hidden="true" />
          <div className="intro-container closing-content" data-reveal>
            <span className="section-kicker">YOUR NEXT STEP</span>
            <h2>{t('不是把生活塞满，', 'Don’t fill every moment.')}<br /><span>{t('是让重要的事有位置。', 'Make room for what matters.')}</span></h2>
            <p>{t('带上一个目标开始。', 'Start with one goal.')}</p>
            <div className="hero-actions"><a className="intro-button closing-primary" href="/_goalcal/register?next=/app/">{t('开始规划我的目标', 'Start planning my goal')}<span aria-hidden="true">↗</span></a><a className="closing-login" href="/_goalcal/login?next=/app/">{t('已有账号？登录', 'Already have an account? Log in')} →</a></div>
            <div className="closing-meta"><span><i />{t('桌面与手机 Web', 'Desktop & mobile web')}</span><span>macOS</span><span>中文 / English</span><span>Apple · Google</span></div>
          </div>
        </section>
      </main>

      <footer className="intro-footer">
        <div className="intro-container footer-inner"><a href="#top"><Brand /></a><p>{t('让计划适应你的生活节奏。', 'Plans that adapt to the rhythm of your life.')}</p><div><a href="#how-it-works">{t('如何工作', 'How it works')}</a><a href={MACOS_RELEASE_URL} target="_blank" rel="noopener noreferrer">{t('macOS 本机版', 'macOS App')}</a><a href={GITHUB_URL} target="_blank" rel="noopener noreferrer">GitHub</a><a href="/_goalcal/login?next=/app/">{t('登录', 'Log in')}</a><span>© {new Date().getFullYear()} GoalCal</span></div></div>
      </footer>
    </div>
  );
}
