"""Helyi konfiguráció készítése a meglévő beállítások felülírása nélkül."""

from pathlib import Path
import secrets


def main() -> None:
    """Készíts egy Gitből kizárt .env fájlt egyedi fejlesztői jelszóval."""
    root = Path(__file__).resolve().parents[1]
    target = root / ".env"
    if target.exists():
        print("A .env már létezik, a beállításokat megőriztem.")
        return
    password = secrets.token_hex(24)
    content = (root / ".env.example").read_text(encoding="utf-8")
    content = content.replace("replace-with-local-password", password)
    with target.open("x", encoding="utf-8") as output:
        target.chmod(0o600)
        output.write(content)
    print("Helyi .env elkészült; a jelszó nem kerül a Gitbe.")


if __name__ == "__main__":
    main()
