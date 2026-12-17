"""Composition root for the loopback-only, public-sample preview API."""

from functools import lru_cache
from pathlib import Path
from contextlib import asynccontextmanager
import os
import json

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.repositories import PublicOpportunityRepository
from app.routes import public_preview_router
from app.services import Clock, OpportunityService, current_time
from app.sources import PublicDataError, PublicFileSource
from app.collection.routes import collection_router
from app.importing.service import ImportService
from app.importing.routes import import_router
from app.importing.opportunities import imported_documents,opportunity_cards
from app.importing.shared_browser import SharedPublicBrowser
from app.processing import ReportCoordinator
from app.model_budget import ModelBudget,parse_daily_limit
from app.importing.activity import ActivityGenerator
from app.personal.service import PersonalService
from app.personal.routes import personal_router
from app.accounts.service import AccountService
from app.accounts.personal import AccountPersonalService
from app.accounts.routes import account_router, validate_origin, trusted as account_trusted, COOKIE, error as account_error
from app.subscriptions.service import SubscriptionService
from app.subscriptions.routes import subscriptions_router
from app.subscriptions.verifier import SourceVerificationService
from app.subscriptions.probe import SourceProbe
from app.subscriptions.collection import RegisteredSourceCollector
from app.collection.config import SOURCES
from app.collection.store import CollectionStore
from app.retention import RetentionService
from app.personal.scoring import DirectionScorer
from app.personal.policies import PolicyRegistry
from app.personal.awards import AwardRegistry
from app.personal.quality import source_complete
from app.assistant.service import AssistantService
from app.assistant.generator import AssistantGenerator
from app.assistant.notices import NoticeResolver
from app.assistant.routes import assistant_router
from app.actions.service import ActionService
from app.actions.routes import action_router


REPO_ROOT = Path(__file__).resolve().parents[2]


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def create_app(*, catalog_path: Path | None = None, data_root: Path | None = None,
               schema_path: Path | None = None, clock: Clock = current_time,
               collection_db_path: Path | None = None,
               personal_db_path: Path | None = None,
               accounts_db_path: Path | None = None, auth_origin: str | None = None,
               public_feed=None,
               source_probe=None,
               report_daily_limit=6,
               model_budget_path: Path | None = None,
               import_root: Path | None = None, import_fetcher=None, import_reviews=None) -> FastAPI:
    root = Path(data_root) if data_root is not None else REPO_ROOT / "data"
    source = PublicFileSource(
        catalog_path=catalog_path if catalog_path is not None else root / "public_catalog.json",
        data_root=root,
        schema_path=schema_path if schema_path is not None else REPO_ROOT / "contracts/opportunity-extraction.schema.json",
    )

    @lru_cache(maxsize=1)
    def loaded_service() -> OpportunityService | None:
        # Load a reviewed snapshot once; no request parameter is a filesystem path.
        # Cache failures too, so a broken catalog does not cause repeated reads.
        try:
            return OpportunityService(PublicOpportunityRepository(source), clock)
        except PublicDataError:
            return None

    def service_provider() -> OpportunityService:
        service = loaded_service()
        if service is None:
            raise PublicDataError
        return service

    @asynccontextmanager
    async def lifespan(application):
        matcher = account_personal if accounts else personal
        # Establish the single report/scoring owner before any paid background
        # worker can touch caches or send a model request.
        coordinator.start()
        try:
            matcher.start()
            if source_verifier:source_verifier.start()
            if registered_collector:registered_collector.start()
            if retention:retention.start()
            if assistant:assistant.start()
            yield
        finally:
            if assistant:assistant.stop()
            if retention:retention.stop()
            if source_verifier:source_verifier.stop()
            if registered_collector:registered_collector.stop()
            matcher.stop()
            coordinator.stop()
    application = FastAPI(title="CampusPilot public sample preview", version="0.1.0",lifespan=lifespan,
                          docs_url=None, redoc_url=None, openapi_url=None)
    runtime_root = root.parent / "runtime_data/imports" if data_root is not None else REPO_ROOT / "runtime_data/imports"
    budget_path = Path(model_budget_path) if model_budget_path is not None else Path(accounts_db_path).with_name('model-requests.sqlite3') if accounts_db_path is not None else None
    model_budget=ModelBudget(budget_path,limit=report_daily_limit) if budget_path is not None else None
    imports = ImportService(import_root if import_root is not None else runtime_root, fetcher=import_fetcher,
                            reviews=import_reviews, reviews_path=root / "import_reviews.json",browser_reader=SharedPublicBrowser() if import_fetcher is None else None,recover_running=False,activity_generator=ActivityGenerator(call_budget=model_budget) if model_budget else None)
    if collection_db_path is not None:
        collection_path=Path(collection_db_path)
    elif import_root is not None:
        # A caller that brought its own import root gets its own queue database too, so a
        # test or an alternate root can never share the queue flags of the real runtime.
        collection_path=Path(import_root).parent/'collector/collection.sqlite3'
    elif data_root is not None:
        collection_path=root.parent/'runtime_data/collector/collection.sqlite3'
    else:
        collection_path=REPO_ROOT/'runtime_data/collector/collection.sqlite3'
    coordinator=ReportCoordinator(imports,None,root.parent,database=collection_path,model_budget=model_budget)
    direction_scorer=DirectionScorer(imports.activity_generator,model_budget,policies=PolicyRegistry(root/'direction-policies.json'),awards=AwardRegistry(REPO_ROOT/'contracts/award-registry.json')) if model_budget else None
    application.state.direction_scorer=direction_scorer
    application.state.model_budget=model_budget
    def personal_documents():
        documents = [dict(key='reference:'+record.id, title=record.extraction.title or '标题待核实',
                          text=record.source.text, url=record.source.url, href='/opportunities/'+record.id,source_ids=[],
                          content_complete=source_complete({'report':record.source.inspection}))
                     for record in service_provider().repository.all()]
        if public_feed is not None:
            documents+=public_feed.documents()
        for path in (collection_path, *collection_path.parents):
            if path.is_symlink() or path.is_junction():
                raise ValueError('path_not_allowed')
        if collection_path.exists():
            collection_sources=subscriptions.collector_sources() if subscriptions else SOURCES
            source_ids=tuple(source.id for source in collection_sources)
            wechat_ids={source.id for source in collection_sources if source.wechat_only}
            with CollectionStore(collection_path, readonly=True).connect() as db:
                rows = db.execute('SELECT id,title,source_text,url,source_id,metadata,processing_reason,report_id,status,core_passed,extraction FROM notices WHERE source_id IN ('+','.join('?' for _ in source_ids)+')', source_ids)
                for row in rows:
                    metadata=json.loads(row['metadata'] or '{}')
                    historical=(metadata.get('initial_follow_backfill') is True or row['processing_reason']=='historical_backfill_text_only')
                    # Before the report queue's first scan, identify only the
                    # old held WX backlog. Normal public and processed rows keep
                    # their existing scoring policy, even without active follows.
                    if (not historical and subscriptions and row['source_id'] in wechat_ids
                            and row['processing_reason']=='仅保留原文，等待符合关注时间窗口'
                            and not row['report_id'] and not row['core_passed'] and not row['extraction']
                            and row['status']!='validated' and subscriptions.collection_followed_at(row['source_id'])):
                        historical=not coordinator.automatic_report_allowed(dict(row))
                    documents.append(dict(key='collected:'+row['id'], title=row['title'] or '标题待核实', text=row['source_text'] or '',
                                      url=row['url'], href='/updates/'+row['id'],source_ids=[row['source_id']],published_date=json.loads(row['metadata'] or '{}').get('published_date'),
                                      initial_follow_backfill=historical,content_complete=source_complete(metadata)))
        merged={}
        for document in documents:
            previous=merged.get(document['key'])
            if previous:document={**document,'source_ids':list(set(previous.get('source_ids',[])+document.get('source_ids',[])))}
            merged[document['key']]=document
        return list(merged.values())
    personal = PersonalService(personal_db_path if personal_db_path is not None else collection_path.with_name('personal.sqlite3'), lambda:personal_documents()+(imported_documents(imports) if accounts_db_path is None else []))
    accounts = AccountService(accounts_db_path) if accounts_db_path is not None else None
    if accounts:
        auth_origin=validate_origin(auth_origin)
    subscriptions=SubscriptionService(accounts) if accounts else None
    source_verifier=SourceVerificationService(subscriptions,source_probe or SourceProbe(lambda:subscriptions.catalog)) if subscriptions else None
    registered_collector=RegisteredSourceCollector(subscriptions,collection_path,collection_path.parent/'registered-source-runtime',original_root=root.parent) if subscriptions else None
    if subscriptions:
        original_ids={s.id for s in SOURCES}
        coordinator.sources_provider=subscriptions.collector_sources
        coordinator.snapshot_root_provider=lambda row:root.parent if row['source_id'] in original_ids else registered_collector.root
        coordinator.automatic_source_ids_provider=lambda:tuple(s.id for s in subscriptions.collector_sources() if subscriptions.collection_start(s.id) is not None)
    if subscriptions:
        from app.collection.window import publication_in_window
        from datetime import datetime,timezone
        def automatic_window(row):
            start=subscriptions.collection_start(row['source_id'])
            return bool(start) and publication_in_window(json.loads(row['metadata'] or '{}'),datetime.fromisoformat(start),datetime.now(timezone.utc)) is True
        coordinator.automatic_notice_filter=automatic_window
        def automatic_report_window(row):
            # Reading history and automatically paying for it have distinct
            # boundaries, including older unmarked rows already in storage.
            is_wechat=subscriptions.catalog.get(row['source_id'],{}).get('kind')=='wechat'
            start=(subscriptions.collection_followed_at(row['source_id']) if is_wechat
                   else subscriptions.collection_start(row['source_id']))
            return bool(start) and publication_in_window(json.loads(row['metadata'] or '{}'),datetime.fromisoformat(start),datetime.now(timezone.utc)) is True
        coordinator.automatic_report_filter=automatic_report_window
        subscriptions.collection_status=registered_collector.status
        subscriptions.collection_details=registered_collector.details
    application.state.registered_collector=registered_collector
    application.state.source_verifier=source_verifier
    account_personal=AccountPersonalService(accounts,personal_documents,subscriptions,scorer=direction_scorer,imports=imports) if accounts else None
    assistant=AssistantService(accounts,NoticeResolver(lambda:service_provider().repository,coordinator,public_feed),
        AssistantGenerator(imports.activity_generator,model_budget),model_budget,
        profiles=lambda owner:account_personal.for_user(owner).get()) if accounts else None
    application.state.assistant_service=assistant
    actions=ActionService(accounts,assistant.resolve,profiles=lambda owner:account_personal.for_user(owner).get(),
        profile_lock=lambda owner:account_personal.for_user(owner).scan_lock) if accounts else None
    application.state.action_service=actions
    if assistant:assistant.actions=actions
    application.state.subscription_service=subscriptions
    application.state.account_service=accounts
    application.state.account_personal_service=account_personal
    application.state.personal_service = personal
    application.state.import_service = imports
    application.state.report_coordinator=coordinator
    def retention_aliases():
        aliases={}
        for record in service_provider().repository.all():
            aliases.setdefault(record.source.url,set()).add(record.id)
        return aliases
    retention=RetentionService(coordinator,accounts.path,aliases_provider=retention_aliases) if accounts else None
    application.state.retention_service=retention
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:3000", "http://localhost:3000"],
        allow_credentials=False, allow_methods=["GET"], allow_headers=[],
    )

    @application.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        return _error(422, "invalid_request", "请求参数无效")

    @application.exception_handler(PublicDataError)
    async def unavailable_data(request: Request, exc: PublicDataError):
        return _error(503, "data_unavailable", "公开样本暂不可用")

    @application.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        if exc.status_code == 404:
            return _error(404, "not_found", "未找到该公告")
        if exc.status_code == 405:
            return _error(405, "method_not_allowed", "仅支持只读请求")
        return _error(exc.status_code, "request_error", "请求无法处理")

    @application.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        return _error(500, "internal_error", "服务暂时不可用")

    application.include_router(public_preview_router(service_provider, imports, private_imports=accounts is not None))
    application.include_router(collection_router(collection_path,coordinator,public_feed=public_feed,sources_provider=subscriptions.collector_sources if subscriptions else None,auth_origin=auth_origin if accounts else None))
    application.include_router(import_router(imports,coordinator,accounts=accounts,origin=auth_origin))
    if accounts:
        @application.middleware('http')
        async def protect_paid_operations(request: Request, call_next):
            is_paid_write = request.method not in ('GET','HEAD','OPTIONS') and request.url.path.startswith('/api/v1/updates/') and request.url.path.endswith('/retry')
            if is_paid_write:
                if not account_trusted(request,auth_origin):return account_error(403,'untrusted_context')
                try:user=accounts.resolve(request.cookies.get(COOKIE))
                except (OSError,ValueError):return account_error(503,'accounts_unavailable')
                if user is None:return account_error(401,'authentication_required')
                if user['role']!='admin':return account_error(403,'admin_required')
            return await call_next(request)
    application.include_router(personal_router(personal,accounts=accounts,owners=account_personal,origin=auth_origin,local_opportunities=lambda:opportunity_cards(imported_documents(imports))))
    application.include_router(account_router(accounts,auth_origin))
    application.include_router(assistant_router(assistant,accounts,auth_origin))
    application.include_router(action_router(actions,accounts,auth_origin))
    if subscriptions:
        application.include_router(subscriptions_router(subscriptions,accounts,account_personal,auth_origin))
    return application


app = create_app(model_budget_path=Path(os.environ['CAMPUSPILOT_MODEL_BUDGET_DB']) if os.environ.get('CAMPUSPILOT_MODEL_BUDGET_DB') else None,
                 accounts_db_path=Path(os.environ['CAMPUSPILOT_ACCOUNTS_DB']) if os.environ.get('CAMPUSPILOT_ACCOUNTS_DB') else None,
                 auth_origin=os.environ.get('CAMPUSPILOT_SITE_ORIGIN'),report_daily_limit=parse_daily_limit(os.environ.get('CAMPUSPILOT_MODEL_DAILY_LIMIT','unlimited')))
