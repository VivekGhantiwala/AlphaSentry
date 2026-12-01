# 0006 · Keep both HTTP client distributions

Provider code and its mock transports import `httpx`. Starlette 1.10.0 prefers the renamed `httpx2` distribution for `TestClient`. They expose separate client and exception classes: an `httpx2.ReadTimeout` is not an `httpx.ReadTimeout`.

Keep `httpx` and `httpx2` explicit in the development extra. Mock provider I/O at the `httpx` boundary and exercise ASGI through Starlette's own client. Removing either dependency, or aliasing one import to the other, changes what the tests exercise. Revisit if Starlette and the provider libraries converge on one distribution.

[Declared dependencies](../../backend/pyproject.toml) · [Mock transport and ASGI tests](../../backend/tests/test_upstox.py)
