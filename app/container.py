"""애플리케이션 의존성 조립(DI) 컨테이너."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from zoneinfo import ZoneInfo

from app.adapters.ai.fix_folder import FixFolder
from app.adapters.ai.llm_analyzers import BudgetedNoticeAnalyzer
from app.adapters.ai.redactor import PiiRedactor
from app.adapters.auth.kakao_oauth import KakaoOAuthAdapter, SessionTokenCodec
from app.adapters.calendar.korean_holidays import KoreanHolidays
from app.adapters.crawler.asset_reader import SafeImageCache
from app.adapters.crawler.politeness_gate import ServerPolitenessGate
from app.adapters.crawler.school_relay import SchoolRelay
from app.adapters.crawler.url_guard import AllowlistedUrlGuard
from app.adapters.db.backlog_repository import SqliteBacklog
from app.adapters.db.board_watch_repository import SqliteBoardWatchRepository
from app.adapters.db.collection_repository import SqliteCollectionLog
from app.adapters.db.connection import SqliteManager
from app.adapters.db.daily_counter import SqliteDailyCounter
from app.adapters.db.deadline_change_repository import SqliteDeadlineChangeRepository
from app.adapters.db.operator_repository import SqliteOperatorRepository
from app.adapters.db.ops_repository import SqliteOpsRepository
from app.adapters.db.past_repository import SqlitePastNoticeRepository
from app.adapters.db.push_repository import SqlitePushRepository
from app.adapters.db.question_repository import SqliteQuestionRepository
from app.adapters.db.report_repository import SqliteReportRepository
from app.adapters.db.repositories import (
    SqliteBookmarkRepository,
    SqliteCampusInfoRepository,
    SqliteNoticeRepository,
    SqliteStudentRepository,
)
from app.adapters.db.rule_repository import SqliteRuleRepository
from app.adapters.db.term_repository import SqliteTermRepository
from app.adapters.db.traffic_repository import SqliteTrafficRepository
from app.adapters.db.usage_repository import SqliteUsage
from app.adapters.db.watch_repository import SqliteWatchRepository
from app.adapters.documents import DocumentReader
from app.adapters.probes.ai import AiProbe
from app.adapters.probes.cache import CacheProbe
from app.adapters.probes.cgroup import Cgroup, ThrottleProbe
from app.adapters.probes.connections import ConnectionProbe
from app.adapters.probes.database import DatabaseProbe
from app.adapters.probes.event_loop import POOL_SIZE, EventLoopProbe
from app.adapters.probes.gc_pause import GcProbe
from app.adapters.probes.process import ProcessProbe
from app.adapters.probes.push import CountingPushSender
from app.adapters.probes.storage import StorageProbe
from app.adapters.push.web_push import ServerIdentity, WebPushSender
from app.adapters.question_source import SignedQuestionSource
from app.config import AppConfig
from app.domain.cache_stats import CacheStats
from app.domain.capacity import HARD_CONNECTIONS, MAX_CONNECTIONS, MAX_IN_FLIGHT
from app.domain.corrected_days import corrected_days
from app.domain.departments import COLLEGE_OF_DEPARTMENT
from app.domain.notice import Notice
from app.scheduler.side_loop import SideLoop
from app.scheduler.sync_scheduler import SyncScheduler
from app.seed.guide import journeys
from app.seed.past_facts import past_facts
from app.seed.upkeep import plan as upkeep_plan
from app.services._sync_support import listen_to_fetches, send_through
from app.services.address_move import AddressMove
from app.services.admin_access import AdminAccess
from app.services.board_watch import FULL_ROUND_HOURS, BoardWatch
from app.services.cafeteria_service import CafeteriaService
from app.services.campus_services import (
    AuthService,
    NoticeFeedService,
    ScheduleService,
)
from app.services.catch_up import CatchUpService
from app.services.deadline_change_service import DeadlineChangeService
from app.services.deadline_compare import DeadlineCompare
from app.services.follow_up_service import FollowUpService
from app.services.guide_service import GuideService
from app.services.kept_fresh import TURNS
from app.services.monitor.alert_watch import AlertWatch
from app.services.monitor.crawl_board import CrawlBoard
from app.services.monitor.crawl_status import CrawlStatus
from app.services.monitor.dashboard import Build, Capacity, Dashboard
from app.services.monitor.error_log import ErrorLog
from app.services.monitor.job_board import JobBoard
from app.services.monitor.lifetimes import Lifetimes
from app.services.monitor.log_tail import LogTail
from app.services.monitor.minute_facts import MinuteFacts
from app.services.monitor.monitor import EVERY_S, Monitor
from app.services.monitor.signals import SignalReader
from app.services.monitor.state_keeper import StateKeeper
from app.services.next_dates import NextDates
from app.services.notice_copies import NoticeCopies
from app.services.notice_fixes import NoticeFixes
from app.services.notice_review import NoticeReview
from app.services.opening_service import OpeningService
from app.services.operator_alerts import OperatorAlerts
from app.services.past_backfill import PastNoticeBackfill
from app.services.past_service import PastNoticeService
from app.services.pauses import Pauses, Switch
from app.services.question_book import QuestionBook
from app.services.reminder_service import ReminderService
from app.services.rule_reader import RuleReader
from app.services.search_service import CampusSearch
from app.services.silent_alerts import SilentAlerts
from app.services.sync_service import CampusSyncService
from app.services.term_service import TermService
from app.services.theme_service import ThemeService
from app.services.traffic_meter import TrafficMeter
from app.services.traffic_report import TrafficReport
from app.services.upkeep_service import UpkeepService
from app.services.visitor_counter import VisitorCounter

KST = ZoneInfo("Asia/Seoul")


def _say_failed(name: str, error: Exception) -> None:
    print(f"[monitor] {name} 실패: {type(error).__name__}", flush=True)


def _never_mind(step: Callable[[], object]) -> None:
    """서버를 지켜보는 일은 실패해도 학생의 서비스를 막지 않는다. 한 줄 남기고 이어 간다."""
    try:
        step()
    except Exception as error:
        _say_failed(getattr(step, "__qualname__", "attach"), error)


def _stats_in(service: object, attribute: str) -> CacheStats:
    """서비스 안에 있는 캐시의 성적. 이름이 바뀌어 못 찾으면 빈 것을 준다."""
    return getattr(getattr(service, attribute, None), "stats", None) or CacheStats()


class AppContainer:
    """백엔드 모든 객체 그래프를 단일 위치에서 생성·연결한다."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.db_probe = DatabaseProbe()
        self.db = SqliteManager(config.db_path, observe=self.db_probe)
        self.db.initialize()

        # Repositories
        self.notice_repo = SqliteNoticeRepository(self.db, follows_ids=config.follows_deadline_ids)
        self.student_repo = SqliteStudentRepository(self.db)
        self.bookmark_repo = SqliteBookmarkRepository(self.db)
        self.campus_repo = SqliteCampusInfoRepository(self.db)
        self._push = push_repo = SqlitePushRepository(self.db)
        self._watches = SqliteWatchRepository(self.db)
        self._term_steps = SqliteTermRepository(self.db)
        self.reports = SqliteReportRepository(self.db)
        self.counter = SqliteDailyCounter(self.db)
        self.pauses = Pauses(
            SqliteOpsRepository(self.db),
            off=[
                *([] if config.anthropic_api_key else [Switch.AI]),
                *([] if config.sync_enabled else [Switch.CRAWL]),
            ],
            off_parts={Switch.ALERTS: [] if config.tells_moved_deadlines else ["moved_deadlines"]},
        )
        alerts_paused = partial(self.pauses.is_paused, Switch.ALERTS)

        # Gateways / Adapters
        self.url_guard = AllowlistedUrlGuard()
        self.politeness = ServerPolitenessGate(
            self.db, is_paused=partial(self.pauses.is_paused, Switch.CRAWL)
        )
        relay = SchoolRelay.from_settings(
            config.crawl_relay_url, config.crawl_relay_token, config.crawl_relay_cert
        )
        send_through(relay.transport if relay else None)
        if self.politeness.leave_from(relay.base_url if relay else "direct"):
            print(f"[relay] 학교로 나가는 길: {'중계 서버' if relay else '직접'}", flush=True)
        self.image_cache = SafeImageCache(config.image_cache_dir)
        fix_folder = FixFolder(config.data_dir / "readings")
        self.analyzer = BudgetedNoticeAnalyzer(
            config,
            SqliteDailyCounter(self.db),
            fixes=fix_folder,
            is_paused=partial(self.pauses.is_paused, Switch.AI),
        )
        self.kakao = KakaoOAuthAdapter(config)
        self.codec = SessionTokenCodec(config.session_secret)

        # Services
        deadline_changes = SqliteDeadlineChangeRepository(self.db)
        copies = NoticeCopies(self.notice_repo, deadline_changes.changes_of)
        self.auth_service = AuthService(
            self.student_repo,
            self.kakao,
            self.codec,
            self.bookmark_repo,
            copies,
            (push_repo, self._watches, self._term_steps),
            on_merge=lambda profile: self.term.settle(profile),
        )
        self.address_move = AddressMove(self.codec, self.student_repo, self.auth_service)
        self.schedule_service = ScheduleService(
            self.notice_repo, self.bookmark_repo, self.campus_repo, copies, KoreanHolidays()
        )
        self.push_probe = push_sender = CountingPushSender(
            WebPushSender(ServerIdentity(config.session_secret, config.public_base_url))
        )
        self.reminders = ReminderService(
            self.student_repo,
            self.schedule_service,
            push_repo,
            push_sender,
            is_paused=alerts_paused,
        )
        self.operator_alerts = OperatorAlerts(
            SqliteOperatorRepository(self.db), push_repo, push_sender
        )
        self.cafeteria_service = CafeteriaService(self.campus_repo)
        self.sync_service = CampusSyncService(
            config=config,
            notice_repo=self.notice_repo,
            campus_repo=self.campus_repo,
            url_guard=self.url_guard,
            politeness=self.politeness,
            analyzer=self.analyzer,
            reader=DocumentReader(),
            image_cache=self.image_cache,
        )
        self.fixes = self.sync_service.corrections = NoticeFixes(
            self.notice_repo,
            fix_folder,
            self.analyzer,
            self.sync_service,
            on_corrected=self._keep_quiet,
        )
        past_repo = SqlitePastNoticeRepository(self.db)
        past_repo.fill_facts(past_facts())
        backfill = PastNoticeBackfill(past_repo, self.url_guard, self.politeness)
        self.catch_up = CatchUpService(
            self.sync_service,
            past_repo,
            backfill,
            self.url_guard,
            self.politeness,
            self.campus_repo,
        )
        question_repo = SqliteQuestionRepository(self.db)
        self.questions = QuestionBook(
            question_repo,
            self.campus_repo,
            SignedQuestionSource(config.kw_campus_data_url),
            self.notice_repo,
            next_dates=NextDates(self.notice_repo),
            refresh_behind=not config.testing,
        )
        self.notice_review = NoticeReview(
            self.notice_repo,
            lambda: datetime.now(KST).replace(tzinfo=None),
            journeys(),
            self.fixes.troubles,
        )
        self.search = CampusSearch(
            self.notice_repo,
            past_repo,
            self.questions,
            COLLEGE_OF_DEPARTMENT,
            refresh_behind=not config.testing,
        )
        self.feed_service = NoticeFeedService(
            self.notice_repo,
            self.bookmark_repo,
            self.search,
            copies,
            refresh_behind=not config.testing,
        )
        self.rules = RuleReader(
            SqliteRuleRepository(self.db),
            self.url_guard,
            self.politeness,
            counter=SqliteDailyCounter(self.db),
            editions=question_repo,
            cited=self.questions.cited_rules,
        )
        self.past_service = PastNoticeService(
            past_repo,
            self.notice_repo,
            backfill,
            self.analyzer,
            SqliteDailyCounter(self.db),
            self.campus_repo,
            refresh_behind=not config.testing,
        )
        self.guide = GuideService(
            journeys(), self.feed_service, self.questions, self.campus_repo, self.notice_repo
        )
        self.themes = ThemeService(
            self.feed_service, self.questions, self.past_service, self.campus_repo, self.guide
        )
        self.openings = OpeningService(
            self._watches,
            self.student_repo,
            self.past_service,
            self.notice_repo,
            push_repo,
            push_sender,
            is_paused=alerts_paused,
            gaps=partial(self.pauses.gaps, Switch.ALERTS),
        )
        self.deadline_changes = DeadlineChangeService(
            deadline_changes,
            self.notice_repo,
            self.schedule_service,
            self.bookmark_repo,
            self.student_repo,
            push_repo,
            push_sender,
            tells=config.tells_moved_deadlines,
            is_paused=alerts_paused,
        )
        self.term = TermService(
            journeys(),
            self.guide,
            self.schedule_service,
            self.feed_service,
            self.openings,
            self.past_service,
            self._term_steps,
            moved=self.deadline_changes.moved,
        )
        self.follow_ups = FollowUpService(
            self.term,
            self.schedule_service,
            self.openings,
            self.feed_service,
            self.student_repo,
            push_repo,
            is_paused=alerts_paused,
        )
        self.reminders.follow_ups = self.follow_ups
        redact = PiiRedactor().redact
        self.errors = ErrorLog(redact)
        self.logs = LogTail(redact)
        self.jobs = JobBoard(self.errors)
        self.scheduler = SyncScheduler(
            self.sync_service,
            run_startup_sync=(self.notice_repo.count_real() == 0),
            night_step=self.past_service.night_step,
            daily_step=self._tidy_up,
            catch_up=self._fill_gaps,
            jobs=self.jobs,
        )

        self.reminder_loop = SideLoop("reminders", self.reminders.step, 60.0, self.jobs)
        self.opening_loop = SideLoop("openings", self.openings.step, 60.0, self.jobs)
        self.follow_up_loop = SideLoop("follow_ups", self.follow_ups.step, 60.0, self.jobs)
        self.change_loop = SideLoop("deadline_changes", self.deadline_changes.step, 60.0, self.jobs)

        self.board_watch = BoardWatch(
            SqliteBoardWatchRepository(self.db),
            past_repo,
            SqliteCollectionLog(self.db),
            self.operator_alerts,
        )
        self.board_loop = SideLoop("boards", self._watch_boards, 300.0, self.jobs)
        self.upkeep = UpkeepService(
            upkeep_plan(),
            self.questions,
            SqliteOpsRepository(self.db),
            self.operator_alerts,
            self.guide,
            SilentAlerts(self.reminders, self.follow_ups, self.openings, push_repo),
            SqliteBacklog(self.db),
            self.fixes,
            self.pauses,
        )
        self.upkeep_loop = SideLoop("upkeep", self.upkeep.step, 300.0, self.jobs)

        self.deadline_compare = DeadlineCompare(
            self.schedule_service,
            self.notice_repo,
            SqliteOpsRepository(self.db),
            is_switched_on=config.follows_deadline_ids,
        )
        self.compare_loop = SideLoop(
            "deadline_compare", self.deadline_compare.step, 300.0, self.jobs
        )

        self.admin_access = AdminAccess(config.admin_token, config.session_secret)
        self._build_monitor(past_repo)

        self._seed_if_empty()

    def _keep_quiet(self, before: Notice, after: Notice) -> None:
        """우리가 잘못 읽은 날을 바로잡은 것으로는 이미 알린 기기에 또 알리지 않는다."""
        today = datetime.now(KST).date().isoformat()
        for old, new in corrected_days(before, after):
            self._push.carry_sent(self.schedule_service.copies_of(after.id), old, new, today)

    def watch_server(self) -> None:
        """서버가 켜질 때 이벤트 루프 안에서 부른다. 시험에서는 저절로 돌지 않는다."""
        if self.config.testing:
            return
        for step in (
            self.state_keeper.restore,
            self.lifetimes.started,
            self.event_loop.start,
            self.gc_probe.start,
            self.monitor.step,  # 켜자마자 연 화면에도 값이 있게 한다
            self.monitor_loop.start,
        ):
            _never_mind(step)

    async def stop_watching(self) -> None:
        if self.config.testing:
            return
        _never_mind(self.monitor_loop.stop)
        _never_mind(self.gc_probe.stop)
        try:
            await self.event_loop.stop()
        except Exception as error:
            _say_failed("EventLoopProbe.stop", error)
        _never_mind(self.monitor.close)
        _never_mind(self.lifetimes.stopped)

    def _build_monitor(self, past_repo: SqlitePastNoticeRepository) -> None:
        """관리자 화면이 보는 것. 재는 것 하나가 한 가지만 재고, 여기서 모두 잇는다."""
        config = self.config
        traffic_repo, ops_repo = SqliteTrafficRepository(self.db), SqliteOpsRepository(self.db)
        cgroup, storage = Cgroup(), StorageProbe(config.db_path)
        self.event_loop, self.gc_probe = EventLoopProbe(), GcProbe()
        self.connections, self.ai_probe = ConnectionProbe(), AiProbe()
        _never_mind(partial(self.ai_probe.attach, self.analyzer))
        self.crawls = CrawlBoard()
        listen_to_fetches(self.crawls.fetched)
        self.reply_stats = CacheStats()  # 목록 응답의 캐시는 app_factory.py가 만들어 여기에 센다
        caches = {
            "reply": self.reply_stats,
            "feed": _stats_in(self.feed_service, "_kept"),
            "forecast": _stats_in(self.past_service, "_forecasts"),
            "search": self.search.stats,
        }

        self.traffic_meter = TrafficMeter(traffic_repo, VisitorCounter())
        self.traffic_report = TrafficReport(traffic_repo, self.traffic_meter)
        self.lifetimes = Lifetimes(ops_repo, config.build_sha)
        facts = MinuteFacts(self.traffic_report.slo, self._ai_share)
        signals = SignalReader(
            self.traffic_meter,
            self.jobs,
            self.crawls,
            memory_limit_mb=cgroup.memory_limit_mb,
            rebuilding_s=TURNS.longest_s,
            facts=facts,
            restarts=self.lifetimes.starts_since,
            ai_failures=lambda: self.ai_probe.failures_in_a_row,
            crawling_since=self._crawling_since,
        )
        self.alerts = AlertWatch(
            ops_repo, signals.read, unsettled=signals.unsettled, tell=self.operator_alerts.tell
        )
        self.state_keeper = StateKeeper(
            ops_repo, {"jobs": self.jobs, "crawler": self.crawls, "ai": self.ai_probe}
        )
        probes = [
            ProcessProbe(),
            ThrottleProbe(cgroup),
            storage,
            CacheProbe(caches),
            *(self.event_loop, self.gc_probe, self.connections, self.db_probe),
            *(self.push_probe, self.ai_probe, self.crawls, self.errors, self.logs),
        ]
        self.monitor = Monitor(
            self.traffic_meter, probes, self.errors, facts, self.alerts, self.state_keeper
        )
        self.monitor_loop = SideLoop("monitor", self.monitor.step, EVERY_S, self.jobs)
        backlog = SqliteBacklog(self.db)
        self.dashboard = Dashboard(
            build=Build(config.build_sha, config.environment, config.anthropic_model),
            capacity=Capacity(MAX_IN_FLIGHT, MAX_CONNECTIONS, HARD_CONNECTIONS, POOL_SIZE),
            meter=self.traffic_meter,
            report=self.traffic_report,
            facts=facts,
            lifetimes=self.lifetimes,
            alerts=self.alerts,
            errors=self.errors,
            logs=self.logs,
            jobs=self.jobs,
            crawls=CrawlStatus(
                self.crawls, SqliteCollectionLog(self.db), past_repo, backlog, self.url_guard
            ),
            boards=self.board_watch,
            ai=self.ai_probe,
            ai_calls=lambda: self.counter.by_day("ai_calls"),
            ai_cap=self._ai_cap,
            backlog=backlog,
            usage=SqliteUsage(self.db),
            cgroup=cgroup,
            storage=storage,
        )

    def _crawling_since(self) -> float | None:
        return self.pauses.running_since(Switch.CRAWL) if self.config.sync_enabled else None

    def _watch_boards(self) -> None:
        """수집을 멈춘 동안과, 다시 켜고 게시판을 한 바퀴 돌 때까지는 끊겼다고 하지 않는다."""
        since = self.pauses.running_since(Switch.CRAWL)
        if since is not None and time.time() - since >= FULL_ROUND_HOURS * 3600:
            self.board_watch.step()

    def _ai_share(self) -> float:
        today = datetime.now(KST).date().isoformat()
        return self.counter.used("ai_calls", today) / self._ai_cap()

    def _ai_cap(self) -> int:
        """오늘 AI에게 물을 수 있는 횟수. 밀린 공지를 몰아서 읽는 동안에는 크다."""
        usual, backfill = self.config.ai_daily_call_cap, self.config.ai_backfill_cap
        return max(usual, backfill) if self.analyzer.backfilling else usual

    def _fill_gaps(self) -> None:
        """서로 막지 않는다. 하나가 실패해도 나머지는 이어서 한다."""
        for step in (
            self.warm_screens,
            self.make_cards,
            self.questions.step,
            self.rules.step,
            self.catch_up.step,
        ):
            name = type(step.__self__).__name__
            job = step.__name__ if step.__self__ is self else name
            try:
                with self.jobs.run(job, every_s=30.0):
                    step()
            except Exception as error:
                print(f"[fill] {name} 실패: {type(error).__name__}", flush=True)

    def _tidy_up(self) -> None:
        """개인정보 처리방침에 적은 보관 기간이 지난 것을 지운다."""
        today = datetime.now(UTC).date().isoformat()
        self.reports.forget_old(today)
        self._push.forget_old(today)
        # 기다림이 끝난 손님도 같은 날 지워지게 기다리는 공지를 먼저 지운다
        self._watches.forget_old(today)
        self.auth_service.delete_inactive()

    def make_cards(self) -> None:
        """받아 둔 표지의 작은 그림을 조금씩 미리 만든다."""
        self.sync_service.make_cards(self.feed_service.cover_urls())

    def warm_screens(self, opened: Callable[[], None] = lambda: None) -> None:
        """홈과 검색이 쓰는 것을 학생이 열기 전에 만들어 둔다. 그만큼 되면 `opened`를 부른다."""
        self.feed_service.warm()
        self.past_service.warm()
        self.questions.warm()
        self.search.warm()
        opened()
        self.search.warm_suggestions()

    def _seed_if_empty(self) -> None:
        self.notice_repo.purge_samples()
        self.notice_repo.sanitize_stored_notices()
        self.campus_repo.purge_samples()
