"""Source-managed password hash for the browser login gate."""

import bcrypt

LOGIN_GATE_PASSWORD_HASH = "$2b$12$XTLIUUBNzAi2mswLdZFFmu9HJzBNV9XVrsKjG5RAA.VxnJoaJslLm"


def verify_login_gate_password(password: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), LOGIN_GATE_PASSWORD_HASH.encode("utf-8"))
    except (ValueError, TypeError):
        return False
