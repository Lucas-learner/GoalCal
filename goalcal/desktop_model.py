"""API credentials for a single desktop installation."""
from dataclasses import dataclass
import os
from tempfile import NamedTemporaryFile
from threading import Lock
from urllib.parse import urlsplit, urlunsplit

from .crypto import decrypt_secrets, encrypt_secrets
from .storage import database_path


@dataclass(frozen=True)
class DesktopModel:
    base_url: str = ""
    model: str = ""
    api_key: str = ""

    def public(self):
        return {"base_url": self.base_url, "model": self.model, "configured": bool(self.api_key)}


_write_lock = Lock()


def needs_model_setup() -> bool:
    directory = database_path().parent
    return not ((directory / "model.credentials").exists() or (directory / ".model-setup-complete").exists())


def complete_model_setup() -> None:
    (database_path().parent / ".model-setup-complete").touch(mode=0o600, exist_ok=True)


def read_model() -> DesktopModel:
    return DesktopModel(**read_credentials("model.credentials"))


def read_credentials(filename: str) -> dict:
    path = database_path().parent / filename
    try:
        encrypted = path.read_text(encoding="ascii")
    except FileNotFoundError:
        return {}
    return decrypt_secrets(encrypted)


def write_credentials(filename: str, data: dict) -> None:
    path = database_path().parent / filename
    encrypted = encrypt_secrets(data)
    with NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent, delete=False) as temp:
        try:
            temp.write(encrypted)
            temp.flush()
            os.fsync(temp.fileno())
            os.replace(temp.name, path)
        finally:
            if os.path.exists(temp.name):
                os.unlink(temp.name)


def normalize_base_url(raw: str) -> str:
    if any(char.isspace() or ord(char) < 32 or char == "\\" for char in raw) or "?" in raw or "#" in raw:
        raise ValueError("Invalid API base URL")
    parsed = urlsplit(raw)
    if (
        not parsed.hostname or parsed.username is not None or parsed.port == 0
        or (parsed.scheme != "https" and not (
            parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        ))
    ):
        raise ValueError("Invalid API base URL")
    return urlunsplit((parsed.scheme, parsed.netloc.lower(), parsed.path.rstrip("/"), "", ""))


def validated_api_key(api_key: str | None) -> str:
    if not api_key or any(not 33 <= ord(char) <= 126 for char in api_key):
        raise ValueError("An API key is required")
    return api_key


def save_model(base_url: str, model: str, api_key: str | None) -> DesktopModel:
    with _write_lock:
        if api_key is None:
            stored = read_model()
            if base_url == stored.base_url:
                api_key = stored.api_key
        config = DesktopModel(base_url, model, validated_api_key(api_key))
        write_credentials("model.credentials", vars(config))
        return config


def remove_model() -> DesktopModel:
    with _write_lock:
        complete_model_setup()
        (database_path().parent / "model.credentials").unlink(missing_ok=True)
    return DesktopModel()
