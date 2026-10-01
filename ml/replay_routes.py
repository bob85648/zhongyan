import io
from fastapi import APIRouter, HTTPException, UploadFile, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from ml import replay

router = APIRouter(prefix="/replays")


class ReplayRequest(BaseModel):
    sourceId: str
    processKey: str
    horizonSeconds: int = 60
    modelVersion: str
    speed: int = 10


def call(fn, *args):
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/sources")
def sources():
    return replay.sources()


@router.post("/inputs")
async def upload(file: UploadFile):
    content = await file.read(30 * 1024 * 1024 + 1)
    return call(replay.upload_input, content, file.filename)


@router.post("/inspect")
def inspect(req: ReplayRequest):
    return call(replay.inspect, req.sourceId, req.processKey, req.horizonSeconds, req.modelVersion)


@router.post("")
def create(req: ReplayRequest):
    return call(replay.create, req.sourceId, req.processKey, req.horizonSeconds, req.modelVersion, req.speed)


@router.get("")
def history():
    return replay.list_sessions()


@router.get("/{session_id}")
def get(session_id: str, after: int = Query(default=0, ge=0)):
    return call(replay.get_session, session_id, after)


@router.post("/{session_id}/{action}")
def control(session_id: str, action: str):
    return call(replay.control, session_id, action)


@router.get("/{session_id}/report")
def report(session_id: str):
    content = call(replay.report, session_id)
    return StreamingResponse(io.BytesIO(content), media_type="text/csv;charset=utf-8")
