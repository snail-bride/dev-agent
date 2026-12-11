import logging

from fastapi import Request
from fastapi.responses import JSONResponse

from app.llm.base import LLMQuotaExceeded, LLMUnavailable

logger = logging.getLogger(__name__)


async def generic_exception_handler(request: Request, exception: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    if isinstance(exception, LLMQuotaExceeded):
        return JSONResponse(status_code=429, content={"detail": str(exception), "request_id": request_id})
    if isinstance(exception, LLMUnavailable):
        return JSONResponse(status_code=503, content={"detail": str(exception), "request_id": request_id})
    # 내부 예외 문장(외부 API 응답, 프로젝트 정보 등)은 화면에 보내지 않고 로그에만 남긴다
    logger.exception("unhandled error (request_id=%s)", request_id)
    return JSONResponse(status_code=500, content={"detail": "처리 중 문제가 생겼어요. 잠시 뒤 다시 해 주세요.",
                                                  "request_id": request_id})
