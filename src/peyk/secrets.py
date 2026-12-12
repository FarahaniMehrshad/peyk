"""Encrypt small secrets with Windows DPAPI or a private Linux profile key.

DPAPI ties the ciphertext to the current Windows user, so a copied file is
useless to another account or machine. It does not protect against programs
running as the same user.
"""

from __future__ import annotations

import ctypes
import json
import os
import stat
import sys
import tempfile
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from pathlib import Path

_ENTROPY = b"peyk/v1"
_UI_FORBIDDEN = 0x1


class SecretError(Exception):
    """Data could not be stored or read safely."""


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    @classmethod
    def of(cls, data: bytes) -> _Blob:
        buffer = ctypes.create_string_buffer(data, len(data))
        return cls(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))


def _crypt(function: str, data: bytes) -> bytes:
    if sys.platform != "win32":
        raise SecretError("secret storage needs Windows")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    call = getattr(crypt32, function)
    blob = ctypes.POINTER(_Blob)
    call.argtypes = [blob, ctypes.c_void_p, blob, ctypes.c_void_p, ctypes.c_void_p,
                     wintypes.DWORD, blob]  # fmt: skip
    call.restype = wintypes.BOOL
    source, entropy, out = _Blob.of(data), _Blob.of(_ENTROPY), _Blob()
    ok = call(
        ctypes.byref(source), None, ctypes.byref(entropy), None, None, _UI_FORBIDDEN,
        ctypes.byref(out),
    )  # fmt: skip
    if not ok:
        raise SecretError(f"Windows refused ({function}, error {ctypes.get_last_error()})")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel32.LocalFree(out.data)


def _profile_cipher(path: Path, *, create: bool):
    from cryptography.fernet import Fernet

    key_path = path.with_name("storage.key")
    try:
        if create and not key_path.exists():
            # Publish a complete key without replacing a key created by another writer.
            with tempfile.NamedTemporaryFile(dir=key_path.parent) as temporary:
                temporary.write(Fernet.generate_key())
                temporary.flush()
                os.fsync(temporary.fileno())
                try:
                    os.link(temporary.name, key_path)
                except FileExistsError:
                    pass
        fd = os.open(key_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_mode & 0o077
            ):
                raise SecretError("storage.key must be a private file owned by the current user")
            key = stream.read(45)
            if len(key) != 44:
                raise SecretError("storage.key is damaged")
            return Fernet(key)
    except (OSError, ValueError) as error:
        raise SecretError("the profile encryption key cannot be read or created") from error


def protect(data: bytes, path: Path) -> bytes:
    if sys.platform == "linux":
        return _profile_cipher(path, create=True).encrypt(data)
    return _crypt("CryptProtectData", data)


def unprotect(data: bytes, path: Path) -> bytes:
    if sys.platform == "linux":
        from cryptography.fernet import InvalidToken

        try:
            return _profile_cipher(path, create=False).decrypt(data)
        except InvalidToken as error:
            raise SecretError("the stored data cannot be decrypted with this profile") from error
    return _crypt("CryptUnprotectData", data)


@dataclass(frozen=True, slots=True)
class Secrets:
    api_id: int
    api_hash: str = field(repr=False)
    proxy: str = field(default="", repr=False)


def load(path: Path) -> Secrets | None:
    """Stored secrets, or None if there are none yet."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    try:
        return Secrets(**json.loads(unprotect(raw, path)))
    except (ValueError, TypeError) as error:
        raise SecretError("the stored API keys are damaged") from error


def save(path: Path, secrets: Secrets) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    sealed = protect(json.dumps(asdict(secrets)).encode(), path)
    fd, name = tempfile.mkstemp(dir=path.parent)
    pending = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(sealed)
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def delete(path: Path) -> None:
    path.unlink(missing_ok=True)
