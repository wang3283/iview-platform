from passlib.context import CryptContext


_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(plain: str) -> str:
    """Generate a bcrypt hash of a plaintext password

    Args:
        plain: plaintext password

    Returns:
        bcrypt hash string
    """
    return _pwd.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """Check whether a plaintext password matches a hash

    Args:
        plain: plaintext password
        hashed: stored hash

    Returns:
        whether they match
    """
    try:
        return _pwd.verify(plain, hashed)
    except Exception:
        return False


if __name__ == "__main__":
    # Run directly from the command line: python utils/password_util.py <password>
    import sys
    if len(sys.argv) >= 2:
        print(hash_password(sys.argv[1]))
    else:
        print("Usage: python utils/password_util.py <password>")
