"""Local migration launcher: preserve a legacy owner's report/model modules.

The operator supplies trusted local roots, never HTTP parameters. No secrets are
accepted as arguments; retain the existing credential-only child environment.
The legacy collector keeps running: SQLite retention guards apply to its writes.
"""
from contextlib import asynccontextmanager
from datetime import datetime
import argparse
import importlib.util
from pathlib import Path
import sys
import os


def load_extension(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def build_app(legacy_backend, favorites_db, *, protected_before=None,
              data_root=None, collection_db=None, import_root=None,
              model_budget_db=None, model_daily_limit=6):
    legacy_backend = Path(legacy_backend).resolve(strict=True)
    sys.path.insert(0,str(legacy_backend))
    # Raise the bounded capacity before the original ImportService loads journals.
    from app.importing import service
    service.MAX_REPORTS = 2000
    service.MAX_JOURNAL_BYTES = 256 * 1024 * 1024
    from app import main
    from app.sources import PublicFileSource
    from app.repositories import PublicOpportunityRepository
    if Path(main.__file__).resolve().parent != legacy_backend/'app':
        raise RuntimeError('legacy_module_mismatch')
    project = legacy_backend.parent
    root = Path(data_root) if data_root else project/'data'
    application = main.create_app(data_root=root,
        schema_path=project/'contracts/opportunity-extraction.schema.json',
        collection_db_path=collection_db, import_root=import_root)
    extension = Path(__file__).resolve().parents[1]/'backend/app'
    retention = load_extension('_campuspilot_retention',extension/'retention.py')
    store = load_extension('_campuspilot_paged_store',extension/'collection/store.py')
    routes = load_extension('_campuspilot_paged_routes',extension/'collection/routes.py')
    routes.CollectionStore = store.CollectionStore
    coordinator = application.state.report_coordinator
    if model_budget_db is not None:
        # Always use the reviewed implementation, even when the selected legacy
        # backend has an older module with the same name and a weaker policy.
        budget_module = load_extension('_campuspilot_shared_model_budget',extension/'model_budget.py')
        adapter = load_extension('_campuspilot_legacy_budget',extension/'legacy_budget.py')
        adapter.attach_legacy_budget(application,budget_module.ModelBudget(model_budget_db,limit=model_daily_limit))
    # Keep the original public report projection and ActivityGenerator intact.
    def is_updates(route):
        original = getattr(route,'original_router',None)
        return (getattr(original,'prefix',None) == '/api/v1/updates'
                or getattr(route,'path','').startswith('/api/v1/updates'))
    application.router.routes[:] = [r for r in application.router.routes if not is_updates(r)]
    application.include_router(routes.collection_router(coordinator.database,coordinator))
    def aliases():
        source=PublicFileSource(catalog_path=root/'public_catalog.json',data_root=root,
            schema_path=project/'contracts/opportunity-extraction.schema.json')
        result={}
        for record in PublicOpportunityRepository(source).all():
            result.setdefault(record.source.url,set()).add(record.id)
        return result
    subject = retention.RetentionService(coordinator, favorites_db,
                        aliases_provider=aliases,protected_before=protected_before)
    application.state.retention_service=subject
    prior_lifespan=application.router.lifespan_context
    @asynccontextmanager
    async def lifespan(app):
        async with prior_lifespan(app):
            subject.start()
            try:yield
            finally:subject.stop()
    application.router.lifespan_context=lifespan
    return application


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--legacy-backend',type=Path,required=True)
    parser.add_argument('--favorites-db',type=Path,required=True)
    parser.add_argument('--protected-before',type=datetime.fromisoformat)
    parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--preview-only',action='store_true')
    parser.add_argument('--model-budget-db',type=Path,default=os.environ.get('CAMPUSPILOT_MODEL_BUDGET_DB'))
    budget_config=load_extension('_campuspilot_budget_config',Path(__file__).resolve().parents[1]/'backend/app/model_budget.py')
    parser.add_argument('--model-daily-limit',type=budget_config.parse_daily_limit,default=os.environ.get('CAMPUSPILOT_MODEL_DAILY_LIMIT','unlimited'))
    args=parser.parse_args()
    app=build_app(args.legacy_backend,args.favorites_db,protected_before=args.protected_before,
                  model_budget_db=args.model_budget_db,model_daily_limit=args.model_daily_limit)
    if args.preview_only:
        import json
        print(json.dumps(app.state.retention_service.preview()))
    else:
        import uvicorn
        uvicorn.run(app,host='127.0.0.1',port=args.port,access_log=False)
