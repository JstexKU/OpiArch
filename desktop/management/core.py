# SPDX-License-Identifier: GPL-3.0-only
"""Protocol and bounded access to installed system tools."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

VERSION = "0.1.0"
SCHEMA_VERSION = 1
EXIT = {
    "INVALID_ARGUMENT": 2, "UNSUPPORTED": 3, "NOT_INSTALLED": 4,
    "NOT_AUTHORIZED": 5, "BUSY": 6, "PRECONDITION_FAILED": 7,
    "OPERATION_FAILED": 8, "TIMEOUT": 9, "CANCELLED": 10, "STALE_PLAN": 11,
}
MESSAGES = {
    "INVALID_ARGUMENT": ("Invalid arguments.", "Недопустимые аргументы."),
    "UNSUPPORTED": ("This operation is unavailable.", "Операция недоступна."),
    "NOT_INSTALLED": ("A required component is missing.", "Не установлен необходимый компонент."),
    "NOT_AUTHORIZED": ("Authorization is required or was denied.", "Требуется авторизация или в ней отказано."),
    "BUSY": ("Another operation is in progress.", "Уже выполняется другая операция."),
    "PRECONDITION_FAILED": ("Required conditions are not met.", "Не выполнены предварительные условия."),
    "OPERATION_FAILED": ("The operation failed.", "Не удалось выполнить операцию."),
    "TIMEOUT": ("The operation timed out.", "Истекло время ожидания операции."),
    "CANCELLED": ("The operation was cancelled.", "Операция отменена."),
    "STALE_PLAN": ("The system changed. Review a new plan.", "Состояние изменилось. Проверьте новый план."),
}


class Error(Exception):
    def __init__(self, code, reason=None, detail=None, *, repository=None):
        super().__init__(code)
        self.code = code
        self.reason = reason
        self.detail = detail
        self.repository = repository
        self.data = None


def localized(en, ru):
    return {"en": en, "ru": ru}


def unavailable(en, ru):
    return {"available": False, "reason": localized(en, ru)}


def response(module, operation, *, data=None, error=None):
    info = data if data is not None else {}
    if error is not None and error.data is not None:
        info = error.data
    result = {
        "schema_version": SCHEMA_VERSION, "module": module, "module_version": 1,
        "operation": operation, "ok": error is None, "data": info,
        "warnings": info.get("warnings", []), "capabilities": info.get("capabilities", {}),
        "requires_reboot": info.get("requires_reboot", False),
    }
    if error:
        result["error"] = {"code": error.code, "message": localized(*MESSAGES[error.code])}
        if error.reason:
            result["error"]["reason"] = error.reason
        if error.repository:
            result["error"]["repository"] = error.repository
        if error.detail:
            result["error"]["detail"] = error.detail
    return result


def text(path):
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return None


def command(*args, optional=False, accepted=(0,), timeout=5):
    """Call a fixed system executable. Never include captured stderr in the API."""
    try:
        proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, errors="replace", timeout=timeout)
    except FileNotFoundError:
        if optional:
            return None
        raise Error("NOT_INSTALLED") from None
    except subprocess.TimeoutExpired:
        if optional:
            return None
        raise Error("TIMEOUT") from None
    except OSError:
        if optional:
            return None
        raise Error("OPERATION_FAILED") from None
    if proc.returncode not in accepted:
        if optional:
            return None
        raise Error("OPERATION_FAILED")
    return proc.stdout.strip()


def tool(name, *args, **kwargs):
    return command("/usr/bin/" + name, *args, **kwargs)


def json_tool(name, *args, optional=False):
    data = tool(name, *args, optional=optional)
    if data is None:
        return None
    try:
        return json.loads(data)
    except ValueError:
        if optional:
            return None
        raise Error("OPERATION_FAILED") from None


def digest(state):
    payload = json.dumps(state, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def require_token(token):
    if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{64}", token):
        raise Error("INVALID_ARGUMENT")
