from ..config import Settings
from .base import AuthError, ConnectorError, PlaudConnector
from .demo import DemoConnector
from .web import PlaudWebConnector


def get_connector(settings: Settings) -> PlaudConnector:
    if settings.connector == "demo":
        return DemoConnector()
    if settings.connector == "web":
        return PlaudWebConnector(settings.token or "", settings.api_base)
    raise ConnectorError(f"Unknown connector '{settings.connector}'. Use 'web' or 'demo'.")


__all__ = [
    "AuthError",
    "ConnectorError",
    "DemoConnector",
    "PlaudConnector",
    "PlaudWebConnector",
    "get_connector",
]
