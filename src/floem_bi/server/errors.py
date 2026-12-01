from datetime import timezone


def iso(dt) -> str:
    """SQLite'a UTC yazılır, saat dilimi geri okunurken tamamlanır."""
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, detail: str = ""):
        self.status, self.code, self.message, self.detail = status, code, message, detail


def FORBIDDEN(what="Bu işlem için yetkiniz yok"):
    return ApiError(403, "forbidden", what)


def NOT_FOUND(what):
    return ApiError(404, "not_found", f"{what} bulunamadı")
