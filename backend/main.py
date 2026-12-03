"""ForkCast same-origin API; model calls require explicit user actions."""
import sqlite3
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.concurrency import run_in_threadpool
from .config import ROOT, Settings
from .models import PutState, DeleteState
from .security import SecurityMiddleware
from .storage import connection, get_state, write_state, empty_state, TTL, guest_id, request_workspace


def create_app(settings=None):
    settings = settings or Settings.from_env()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    from .auth import AuthMiddleware
    app.add_middleware(AuthMiddleware, settings=settings)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
    app.add_middleware(SecurityMiddleware)

    async def unavailable(request, error):
        return JSONResponse({'detail': 'Database unavailable'}, status_code=503)
    app.add_exception_handler(sqlite3.Error, unavailable)
    app.add_exception_handler(OSError, unavailable)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        return JSONResponse({'detail': 'Invalid request'}, status_code=422)

    @app.get('/api/health')
    def health():
        with connection(settings) as db:
            db.execute('SELECT id FROM guests LIMIT 1').fetchall()
        return {'ok': True, 'database': {'ok': True, 'schema_version': 5}, 'services': {name: {'configured': getattr(settings, name).configured} for name in ('text', 'vision')}, 'features': {'menu_import': True, 'menu_extraction': True, 'recommendations': True, 'preference_learning': True, 'accounts': True}, 'menu_text_service': settings.menu_text_service, 'recommendation_service': settings.recommendation_service, 'personalization_service': settings.personalization_service}

    @app.get('/api/state')
    def read_state(request: Request):
        envelope, cookie = get_state(settings, request_workspace(request))
        response = JSONResponse(envelope)
        if cookie:
            response.set_cookie('forkcast_guest', cookie, max_age=TTL, httponly=True, secure=settings.secure_cookie, samesite='strict')
        return response

    async def parse_write(request, model):
        if request.headers.get('X-ForkCast-Request') != '1':
            raise HTTPException(403, 'Request header required')
        origin = request.headers.get('origin')
        if origin is not None and origin != f'{request.url.scheme}://{request.url.netloc}':
            raise HTTPException(403, 'Origin not allowed')
        if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
            raise HTTPException(415, 'JSON required')
        # Missing/expired guests must never be created by a write, even an invalid one.
        with connection(settings) as db:
            import time
            if not db.execute('SELECT 1 FROM guests WHERE id=? AND expires_at>?', (guest_id(request_workspace(request)), int(time.time()))).fetchone():
                raise HTTPException(403, 'Guest session required')
        try:
            return model.model_validate(await request.json())
        except (ValueError, ValidationError, UnicodeError, RecursionError):
            raise HTTPException(422, 'Invalid request') from None

    @app.put('/api/state')
    async def put_state(request: Request):
        body = await parse_write(request, PutState)
        return await run_in_threadpool(write_state, settings, request_workspace(request), body.state.model_dump(exclude_unset=True), body.revision)

    @app.delete('/api/state')
    async def delete_state(request: Request):
        body = await parse_write(request, DeleteState)
        return await run_in_threadpool(write_state, settings, request_workspace(request), empty_state(), body.revision, True)

    @app.get('/api/personalization')
    def read_personalization(request: Request):
        from .personalization import read_personalization
        return read_personalization(settings, request_workspace(request))

    @app.post('/api/feedback')
    async def create_feedback(request: Request):
        from .personalization_models import CreateReview
        from .personalization import mutate_review
        body = await parse_write(request, CreateReview)
        return await run_in_threadpool(mutate_review, settings, request_workspace(request), body, 'create')

    @app.patch('/api/feedback/{review_id}')
    async def edit_feedback(review_id: str, request: Request):
        from .personalization_models import ReviewFields
        from .personalization import mutate_review
        body = await parse_write(request, ReviewFields)
        return await run_in_threadpool(mutate_review, settings, request_workspace(request), body, 'edit', review_id)

    @app.delete('/api/feedback/{review_id}')
    async def delete_feedback(review_id: str, request: Request):
        from .personalization_models import PersonalizationVersion
        from .personalization import mutate_review
        body = await parse_write(request, PersonalizationVersion)
        return await run_in_threadpool(mutate_review, settings, request_workspace(request), body, 'delete', review_id)

    @app.delete('/api/feedback')
    async def clear_feedback(request: Request):
        from .personalization_models import PersonalizationVersion
        from .personalization import mutate_review
        body = await parse_write(request, PersonalizationVersion)
        return await run_in_threadpool(mutate_review, settings, request_workspace(request), body, 'clear')

    @app.post('/api/personalization/analyze')
    async def analyze_preferences(request: Request):
        from .personalization_models import AnalyzePreferences
        from .personalization import analyze
        body = await parse_write(request, AnalyzePreferences)
        return await run_in_threadpool(analyze, settings, request_workspace(request), body, getattr(app.state, 'model_transport', None))

    @app.patch('/api/personalization/preferences/{preference_id}')
    async def edit_preference(preference_id: str, request: Request):
        from .personalization_models import PreferenceEdit
        from .personalization import mutate_preference
        body = await parse_write(request, PreferenceEdit)
        return await run_in_threadpool(mutate_preference, settings, request_workspace(request), body, 'edit', preference_id)

    @app.delete('/api/personalization/preferences/{preference_id}')
    async def delete_preference(preference_id: str, request: Request):
        from .personalization_models import PersonalizationVersion
        from .personalization import mutate_preference
        body = await parse_write(request, PersonalizationVersion)
        return await run_in_threadpool(mutate_preference, settings, request_workspace(request), body, 'delete', preference_id)

    @app.delete('/api/personalization/preferences')
    async def reset_preferences(request: Request):
        from .personalization_models import PersonalizationVersion
        from .personalization import mutate_preference
        body = await parse_write(request, PersonalizationVersion)
        return await run_in_threadpool(mutate_preference, settings, request_workspace(request), body, 'reset')

    @app.get('/api/menu')
    def read_menu(request: Request):
        from .workflow import read_workflow
        return read_workflow(settings, request_workspace(request))[0]

    @app.put('/api/menu')
    async def put_menu(request: Request):
        from .menu_models import PutMenu
        from .workflow import reviewed_menu
        body = await parse_write(request, PutMenu)
        return await run_in_threadpool(reviewed_menu, settings, request_workspace(request), body)

    @app.delete('/api/menu')
    async def delete_menu(request: Request):
        from .menu_models import WorkflowVersion
        from .workflow import write_workflow
        body = await parse_write(request, WorkflowVersion)
        return await run_in_threadpool(write_workflow, settings, request_workspace(request), body, None)

    @app.post('/api/menu/extract')
    async def extract_menu(request: Request):
        from .menu_models import ExtractMenu
        from .pipeline import extract
        body = await parse_write(request, ExtractMenu)
        return await run_in_threadpool(extract, settings, request_workspace(request), body, getattr(app.state, 'model_transport', None))

    @app.post('/api/menu/import')
    async def import_menu(request: Request):
        from .menu_models import ImportMenu
        body = await parse_write(request, ImportMenu)
        from .web_import import import_menu_url
        return await run_in_threadpool(import_menu_url, settings, request_workspace(request), body, getattr(app.state, 'model_transport', None))

    @app.post('/api/menu/import-upload')
    async def import_uploaded_menu(request: Request):
        from .menu_models import UploadMenu
        from .web_import import import_pdf_upload
        body = await parse_write(request, UploadMenu)
        return await run_in_threadpool(import_pdf_upload, settings, request_workspace(request), body, getattr(app.state, 'model_transport', None))

    @app.post('/api/menu/import-jobs', status_code=202)
    async def create_import_job(request: Request):
        from .menu_models import ImportMenu
        from .import_jobs import start_job
        body = await parse_write(request, ImportMenu)
        return await run_in_threadpool(start_job, settings, request_workspace(request), body, getattr(app.state, 'model_transport', None), getattr(app.state, 'import_fetcher', None))

    @app.get('/api/menu/import-jobs/active')
    def active_import_job(request: Request):
        from .import_jobs import get_job
        return get_job(settings, request_workspace(request), active_only=True)

    @app.get('/api/menu/import-jobs/latest')
    def latest_import_job(request: Request):
        from .import_jobs import get_job
        return get_job(settings, request_workspace(request))

    @app.get('/api/menu/import-jobs/{jid}')
    def read_import_job(jid: str, request: Request):
        from .import_jobs import get_job
        return get_job(settings, request_workspace(request), jid)

    @app.post('/api/menu/import-jobs/{jid}/cancel')
    async def cancel_import_job(jid: str, request: Request):
        from .import_jobs import cancel_job, JobAction
        await parse_write(request, JobAction)
        return await run_in_threadpool(cancel_job, settings, request_workspace(request), jid)

    @app.post('/api/menu/import-jobs/{jid}/retry', status_code=202)
    async def retry_import_job(jid: str, request: Request):
        from .import_jobs import start_job
        from .menu_models import WorkflowVersion
        body = await parse_write(request, WorkflowVersion)
        return await run_in_threadpool(start_job, settings, request_workspace(request), body, getattr(app.state, 'model_transport', None), getattr(app.state, 'import_fetcher', None), jid)

    @app.post('/api/recommendations')
    async def recommendations(request: Request):
        from .menu_models import WorkflowVersion
        from .pipeline import recommend
        body = await parse_write(request, WorkflowVersion)
        return await run_in_threadpool(recommend, settings, request_workspace(request), body, getattr(app.state, 'model_transport', None))

    from .auth import install_auth
    install_auth(app, settings)

    static_names = {'auth.js', 'index.html', 'app.js', 'state.js', 'styles.css', 'server-state.js', 'system-status.js', 'menu-flow.js', 'personalization.js'}
    asset_names = {p.relative_to(ROOT).as_posix() for p in (ROOT / 'assets').glob('*.svg') if p.is_file() and not p.is_symlink()}

    @app.api_route('/{path:path}', methods=['GET', 'HEAD'])
    def static_file(path: str):
        path = path or 'index.html'
        target = ROOT / path
        if path not in static_names | asset_names or not target.is_file() or target.is_symlink() or target.resolve().parent not in (ROOT, ROOT / 'assets'):
            raise HTTPException(404, 'Not found')
        return FileResponse(target)

    return app

app = create_app()
