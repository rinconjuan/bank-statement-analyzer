import os
import sys
import socket
import threading

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

sys.path.insert(0, os.path.dirname(__file__))

from models.database import init_db
from api.routes import statements, movements, categories, export, summary, budget
from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title='CARDINAL API', version='1.0.0', lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)
app.include_router(statements.router, prefix='/api/v1/statements', tags=['statements'])
app.include_router(movements.router, prefix='/api/v1/movements', tags=['movements'])
app.include_router(categories.router, prefix='/api/v1/categories', tags=['categories'])
app.include_router(export.router, prefix='/api/v1/export', tags=['export'])
app.include_router(summary.router, prefix='/api/v1/summary', tags=['summary'])
app.include_router(budget.router, prefix='/api/v1/budget', tags=['budget'])


@app.get('/health')
def health():
    return {'status': 'ok'}


def watch_parent(server):
    # Electron owns the write end of stdin. EOF also occurs if Electron crashes.
    try:
        sys.stdin.buffer.read()
    finally:
        server.should_exit = True


def run():
    # Keep the socket bound until uvicorn takes ownership of it.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        sock.listen(socket.SOMAXCONN)
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='error'))
        if os.environ.get('BANK_ANALYZER_PARENT_WATCH') == '1':
            threading.Thread(target=watch_parent, args=(server,), daemon=True).start()
        print(f'BANK_ANALYZER_PORT:{port}', flush=True)
        server.run(sockets=[sock])


if __name__ == '__main__':
    run()
