from slowapi import Limiter
from slowapi.util import get_remote_address

# Shared rate limiter instance. Kept in its own module so endpoint modules
# (e.g. auth routes) can use the same limiter without circular imports.
limiter = Limiter(key_func=get_remote_address)
