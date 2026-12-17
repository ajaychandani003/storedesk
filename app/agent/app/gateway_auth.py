from contextvars import ContextVar

_authorization = ContextVar("gateway_authorization", default=None)

def set_authorization(value):
    return _authorization.set(value)

def reset_authorization(token):
    _authorization.reset(token)

def gateway_headers():
    value = _authorization.get()
    if not value:
        raise RuntimeError("Authenticated customer token is missing.")
    return {"Authorization": value}