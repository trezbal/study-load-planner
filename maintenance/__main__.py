"""A karbantartó program helyi konfigurációjának ellenőrzése."""

import sys

from pydantic import ValidationError

from maintenance.config import MaintenanceSettings


def main() -> int:
    """Ellenőrizd a beállításokat hálózati hívás és titkok kiírása nélkül."""
    try:
        # A beállításokat a környezet és a .env.render adja, kézi felülírás nélkül.
        MaintenanceSettings.model_validate({})
    except ValidationError as error:
        for issue in error.errors(include_input=False):
            name = issue["loc"][0].upper()
            print(f"Hiányzó vagy hibás beállítás: {name}", file=sys.stderr)
        return 1

    print("A karbantartó beállításai betöltődtek. A Render-kapcsolatot még nem ellenőriztük.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
