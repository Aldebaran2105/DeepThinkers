from fastapi import HTTPException


class NotAvailableError(HTTPException):
    def __init__(self, module: str):
        super().__init__(status_code=501, detail={
            "code": "module_not_available",
            "message": f"{module} is not implemented yet",
            "source": "unavailable",
        })
