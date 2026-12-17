import json
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from .context import get_request_id

_RESERVED = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "request_id", "request"}
_IST = ZoneInfo("Asia/Kolkata")


class RequestIDFilter(logging.Filter):
    def filter(self, record):
        record.request_id = get_request_id()
        return True


class JSONFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "time": datetime.fromtimestamp(record.created, _IST).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        payload.update({k: v for k, v in vars(record).items() if k not in _RESERVED})
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)
