class AutoCCMSystemError(Exception):
    """AutoCCM 系統層級的基礎異常類別。"""
    pass

class ModelAPIError(AutoCCMSystemError):
    pass

class ConfigurationError(AutoCCMSystemError):
    pass