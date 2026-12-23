from fastapi import Request
from fastapi.responses import JSONResponse


class RoomError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        self.message = message


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


async def room_error_handler(request: Request, error: RoomError) -> JSONResponse:
    return error_response(error.status, error.code, error.message)
