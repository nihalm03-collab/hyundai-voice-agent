import functools
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException
import structlog

import app.main as main_module
from app.voice.pjsua_files.pjsua2_account import make_outbound_call
from app.voice.session_store import create_session
from app.voice.warmup import get_warm_components
from app.voice.pipecat_pipeline import build_call_pipeline
from app.voice.pjsua_files.pjsua2_call_session import CallSession

logger = structlog.get_logger(__name__)
router = APIRouter()

class OutboundCallRequest(BaseModel):
    destination_number: str
    customer_name: str | None = None

_account_index = 0

@router.post("/outbound")
async def initiate_outbound_call(request: OutboundCallRequest):
    global _account_index

    if not main_module._accounts:
        raise HTTPException(status_code=500, detail="No PJSUA2 accounts registered")

    # Round-robin account selection
    account = main_module._accounts[_account_index]
    _account_index = (_account_index + 1) % len(main_module._accounts)

    destination_uri = f"sip:{request.destination_number}@{main_module.UCM_IP}"
    logger.info("Initiating outbound call", destination=destination_uri)

    try:
        call = make_outbound_call(account, destination_uri)
    except Exception as e:
        logger.error("Failed to initiate outbound call", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to initiate call: {str(e)}")

    call_sid = call.getInfo().callIdString

    # We use destination_number as caller_number in state for outbound calls
    # so the prompt and pipeline know the number being called.
    extension_number = account.getInfo().uri.split("@")[0].replace("sip:", "")
    state = create_session(
        call_sid,
        caller_number=request.destination_number,
        extension_number=extension_number
    )

    warm = get_warm_components()
    pipeline_factory = functools.partial(build_call_pipeline, caller_number=request.destination_number)

    session = CallSession(main_module._main_loop, call, call_sid, state, warm, pipeline_factory)
    call.session = session
    main_module.active_sessions[call_sid] = session

    return {"status": "success", "call_sid": call_sid, "destination": request.destination_number}
