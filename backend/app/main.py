"""E-WasteTrace API.

    uvicorn app.main:app --reload            (from the backend folder)
Interactive API docs: http://localhost:8000/docs
"""
import logging
import traceback
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from . import config
from .errors import explain
from .routers import auth, batches, evidence, findings, other

from contextlib import asynccontextmanager


def startup_check():
    """Pick the databases once, say which ones are in use, and train the ML model if none exists."""
    import threading
    from . import db as dbm, nosql
    from .services import ml
    try:
        d = dbm.connect()
        n = d.scalar('SELECT COUNT(*) FROM BATCH')
        d.close()
        s = nosql.get_store()
        print('\n' + '=' * 70)
        print(f"  E-WasteTrace API ready: {dbm.STATE['active']} ({n} batches), documents in {nosql.STORE_STATE['active']}")
        if dbm.STATE['reason']:
            print(f"  NOTE: {dbm.STATE['reason']}  -> running on the offline copy instead.")
        if nosql.STORE_STATE['reason']:
            print(f"  NOTE: {nosql.STORE_STATE['reason']}  -> using the offline document store.")
        print('  Open the UI at http://localhost:5173  (API docs: http://127.0.0.1:8000/docs)')
        print('=' * 70 + '\n')
    except Exception as exc:
        print(f'\n*** E-WasteTrace could not open a database: {explain(exc)}\n')
        return

    def train_if_missing():
        if ml.load() is None:
            d2 = dbm.connect()
            try:
                ml.train(d2)
                d2.commit()
                print('  ML models trained (first start).')
            except Exception as exc:
                print(f'  ML training skipped: {exc}')
            finally:
                d2.close()
    threading.Thread(target=train_if_missing, daemon=True).start()


@asynccontextmanager
async def lifespan(_app):
    startup_check()
    yield


app = FastAPI(lifespan=lifespan, title='E-WasteTrace API', version='1.0',
              description='Intelligent lifecycle management and decision support for e-waste: '
                          'Track, Verify, Investigate, Analyze, Predict, Recommend.')
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_credentials=True,
                   allow_methods=['GET', 'POST', 'PUT', 'PATCH'], allow_headers=['Authorization', 'Content-Type'])


@app.middleware('http')
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'DENY')
    response.headers.setdefault('Referrer-Policy', 'no-referrer')
    return response


log = logging.getLogger('ewastetrace')


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.error('Unhandled error on %s %s\n%s', request.method, request.url.path, traceback.format_exc())
    return JSONResponse({'detail': explain(exc)}, status_code=500)


for r in (auth.router, batches.router, evidence.router, findings.router, other.router):
    app.include_router(r)

# Serve the built React app (frontend/dist) from the same server, if it exists.
DIST = Path(__file__).resolve().parents[2] / 'frontend' / 'dist'
if DIST.exists():
    @app.get('/{path:path}', include_in_schema=False)
    def spa(path: str):
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST in f.parents:
            return FileResponse(f)
        return FileResponse(DIST / 'index.html')
