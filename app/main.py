import asyncio
import os
import sys
from contextlib import asynccontextmanager
from app.poptalk import load_poptalk_vehicle_models
from loguru import logger as loguru_logger
# ── Silence Pipecat's per-turn "Generating chat from context" DEBUG log ──────
# pipecat/services/google/llm.py eagerly serialises the full conversation
# history on every LLM call.  That f-string evaluation (Unicode + nested
# dicts) adds ~50-200 ms of CPU+stdout I/O inside the async event loop.
# We keep all WARNING+ logs from pipecat so errors are never hidden.
_NOISY_PIPECAT_MODULES = {
    "pipecat.services.google.llm",
    "pipecat.services.openai.base_llm",   # same pattern, guard against future switch
    "pipecat.adapters.services.gemini_adapter",
}
def _pipecat_debug_filter(record):
    """Drop DEBUG records from known high-volume pipecat logging modules."""
    if record["level"].name == "DEBUG" and record["name"] in _NOISY_PIPECAT_MODULES:
        return False
    return True
loguru_logger.remove()          # remove the default stderr handler
loguru_logger.add(
    sys.stderr,
    level="DEBUG",              # keep DEBUG from everything else (e.g. your own code)
    filter=_pipecat_debug_filter,
    format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} - {message}",
    colorize=False,             # plain text is faster in Docker
    enqueue=False,              # synchronous — keeps ordering; set True if you want async sink
)
# ────────────────────────────────────────────────────────────────────────────


import structlog
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from prometheus_client import make_asgi_app
from app.config import settings
from app.voice.warmup import prewarm, get_warm_components
from app.voice.session_store import create_session, get_serialized_sessions
from app.voice.pipecat_pipeline import build_call_pipeline
from app.voice.pjsua_files.pjsua2_engine import pj_engine
from app.voice.pjsua_files.pjsua2_account import register_account
from app.voice.pjsua_files.pjsua2_call_session import CallSession
import aiomysql

# Setup structlog for JSON logging in production, console otherwise
structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.StackInfoRenderer(),
        structlog.dev.set_exc_info,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer() if sys.stdout.isatty() else structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(20),  # INFO
    context_class=dict,
    logger_factory=structlog.PrintLoggerFactory(),
    cache_logger_on_first_use=True,
)

async def get_active_ports():
    from app.config import settings
    try:
        conn = await aiomysql.connect(
            host=settings.mysql_host,
            port=settings.mysql_port,
            user=settings.mysql_user,
            password=settings.mysql_password,
            db=settings.mysql_db,
        )
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute("SELECT Port_Number FROM mas_extension_ports WHERE Active_Status = 1 AND Port_Number IS NOT NULL")
            results = await cur.fetchall()
            return [row["Port_Number"] for row in results]
    except Exception as e:
        logger.error("Error fetching active ports", exc_info=True)
        return {"error": str(e)}
    finally:
        if 'conn' in locals() and conn:
            conn.close()

logger = structlog.get_logger()

UCM_IP = "192.168.0.25:5088"
load_poptalk_vehicle_models()

active_sessions: dict[str, CallSession] = {}
_account = None
_accounts = []
_main_loop = None   # <- new: holds a reference to FastAPI's real event loop

def handle_incoming_call(call, caller_number: str | None = None, extension: str | None = None):
    """Fires on the PJSUA2 background thread via onIncomingCall.

    caller_number is a plain 10-digit Indian mobile string extracted from
    ci.remoteUri at INVITE time, or None when unavailable / anonymous.
    It is passed into build_call_pipeline so the system prompt is pre-loaded
    with the calling number — zero latency, no state machine involvement.
    """
    import functools
    loop = _main_loop   # <- use the saved reference, not get_event_loop()
    call_sid = call.getInfo().callIdString

    state = create_session(call_sid, caller_number=caller_number, extension_number=extension)
    warm = get_warm_components()

    pipeline_factory = functools.partial(build_call_pipeline, caller_number=caller_number)
    session = CallSession(loop, call, call_sid, state, warm, pipeline_factory)
    call.session = session
    active_sessions[call_sid] = session

    logger.info("Incoming PJSUA2 call", call_sid=call_sid, caller_number_available=caller_number is not None)



@asynccontextmanager
async def lifespan(app: FastAPI):
    global _account, _main_loop, _accounts
    _main_loop = asyncio.get_running_loop()

    logger.info("Application starting up", version="1.0.0", env="production")
    await prewarm()

    PUBLIC_IP = settings.sip_public_ip

    # Fetch active ports dynamically from DB
    # extensions_list = await get_active_ports()
    # if isinstance(extensions_list, dict) and "error" in extensions_list:
    #     logger.error(f"Failed to fetch extensions from DB: {extensions_list['error']}")
    #     extensions_list = []
    extensions_list = [600, 601, 602, 603, 604, 605]  # Fallback to default extensions if DB fetch fails

    # _account = register_account(pj_engine, UCM_IP, EXTENSION, EXTENSION_PASSWORD, handle_incoming_call, PUBLIC_IP)
    _accounts.clear()
    _account_extensions = {}

    import functools
    for ext in extensions_list:
        acc = register_account(
            pj_engine,
            UCM_IP,
            str(ext),
            "Popular@123",
            functools.partial(handle_incoming_call, extension=ext),
            PUBLIC_IP,
        )
        _accounts.append(acc)
        _account_extensions[id(acc)] = ext


    # # --- One-off test outbound call, fired once at startup ---
    # TEST_DESTINATION_NUMBER = "919895011408"  # <- put the real number here

    # async def _place_test_call():
    #     await asyncio.sleep(3)  # give registration a moment to complete first
    #     from app.voice.pjsua_files.pjsua2_account import make_outbound_call
    #     from app.voice.session_store import create_session
    #     from app.voice.warmup import get_warm_components
    #     from app.voice.pipecat_pipeline import build_call_pipeline
    #     from app.voice.pjsua_files.pjsua2_call_session import CallSession
    #     import functools as ft

    #     account = _accounts[0]  # just use the first registered extension
    #     actual_extension = _account_extensions.get(id(account), 600)
    #     destination_uri = f"sip:{TEST_DESTINATION_NUMBER}@{UCM_IP}"
    #     logger.info("Placing startup test call", destination=destination_uri)

    #     try:
    #         call = make_outbound_call(account, destination_uri)
    #     except Exception as exc:
    #         logger.exception("Startup test call failed", error=str(exc))
    #         return

    #     call_sid = call.getInfo().callIdString
    #     state = create_session(
    #         call_sid,
    #         caller_number=TEST_DESTINATION_NUMBER,
    #         extension_number=actual_extension,
    #     )
    #     warm = get_warm_components()
    #     pipeline_factory = ft.partial(build_call_pipeline, caller_number=TEST_DESTINATION_NUMBER)
    #     session = CallSession(_main_loop, call, call_sid, state, warm, pipeline_factory)
    #     call.session = session
    #     active_sessions[call_sid] = session

    # asyncio.create_task(_place_test_call())

    yield

    pj_engine.shutdown()
    logger.info("Application shutting down")


from app.api.outbound import router as outbound_router

app = FastAPI(title="Hyundai Malayalam Voice Demo", lifespan=lifespan)
app.include_router(outbound_router, prefix="/call", tags=["outbound"])

# Mount Prometheus metrics
metrics_app = make_asgi_app()
app.mount("/metrics", metrics_app)

settings.audio_dir.mkdir(parents=True, exist_ok=True)
app.mount("/audio", StaticFiles(directory=settings.audio_dir), name="audio")


@app.get("/health")
async def health():
    return {"status": "ok", "active_calls": len(active_sessions)}


@app.get("/pjsua2/logs")
async def pjsua2_logs():
    return get_serialized_sessions()