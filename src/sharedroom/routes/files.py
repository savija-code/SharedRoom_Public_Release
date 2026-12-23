from urllib.parse import quote

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException
from starlette.requests import ClientDisconnect

from sharedroom.auth import require_csrf, require_host, require_session
from sharedroom.errors import RoomError
from sharedroom.multipart import LocalMultipartParser

router = APIRouter(prefix="/api/files")


class DownloadResponse(StreamingResponse):
    """Release the Windows file lease even if sending response headers fails."""

    def __init__(self, content, *, close_download, **kwargs):
        super().__init__(content, **kwargs)
        self.close_download = close_download

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.close_download()


@router.get("")
async def list_files(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=100),
    q: str = Query("", max_length=180),
):
    session = require_session(request)
    rate = request.app.state.settings.list_requests_per_minute
    request.app.state.traffic.check("list", session.id, per_minute=rate, burst=min(120, rate))
    records = await run_in_threadpool(request.app.state.storage.records)
    matches = [record for record in records if q.casefold() in record.display_name.casefold()]
    start = (page - 1) * page_size
    return {
        "items": [r.public() for r in matches[start : start + page_size]],
        "total": len(matches),
        "room_total": len(records),
        "page": page,
        "page_size": page_size,
    }


@router.post("", status_code=201)
async def upload_file(request: Request):
    session = require_session(request)
    require_csrf(request, session)
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data;"):
        raise RoomError(400, "INVALID_UPLOAD", "Send one file using multipart/form-data.")
    # Parsing happens only after authentication, ingress cap, and upload-slot checks.
    parser = LocalMultipartParser(
        request.headers, request.stream(), temp_dir=request.app.state.settings.data_dir / "temp"
    )
    try:
        form = await parser.parse()
    except ClientDisconnect:
        raise RoomError(
            400, "UPLOAD_CANCELED", "The upload connection ended before completion."
        ) from None
    except MultiPartException:
        raise RoomError(400, "INVALID_UPLOAD", "Select exactly one file per request.") from None
    try:
        entries = list(form.multi_items())
        if (
            len(entries) != 1
            or entries[0][0] != "file"
            or not isinstance(entries[0][1], UploadFile)
        ):
            raise RoomError(400, "INVALID_UPLOAD", "Select exactly one file per upload request.")
        upload = entries[0][1]
        record = await run_in_threadpool(
            request.app.state.storage.save_upload,
            upload,
            session.display_name,
            lambda: request.app.state.auth.get(session.id, touch=False),
            request.app.state.auth.lock,
        )
        return record.public()
    finally:
        await form.close()


@router.get("/{file_id}/download")
async def download_file(file_id: str, request: Request):
    session = require_session(request)
    rate = request.app.state.settings.download_requests_per_minute
    request.app.state.traffic.check("download", session.id, per_minute=rate, burst=min(20, rate))
    storage = request.app.state.storage
    record, stream = await run_in_threadpool(storage.open_download, file_id, session.id)

    async def chunks():
        while chunk := await run_in_threadpool(stream.read, storage.settings.chunk_bytes):
            yield chunk

    return DownloadResponse(
        chunks(),
        close_download=lambda: storage.close_download(file_id, stream, session.id),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"download\"; filename*=UTF-8''{quote(record.display_name)}"
            ),
            "Content-Length": str(record.size_bytes),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{file_id}")
async def delete_file(file_id: str, request: Request):
    session = require_host(request)
    require_csrf(request, session)
    await run_in_threadpool(request.app.state.storage.delete, file_id)
    return {"ok": True}
