from __future__ import annotations


class MamfError(Exception):
    pass


class InputError(MamfError):
    pass


class ConfigError(MamfError):
    pass


class AuditError(MamfError):
    pass
