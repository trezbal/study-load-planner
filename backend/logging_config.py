"""A backend közös konzolos naplózási beállítása."""

import logging


def configure_logging() -> None:
    """INFO szinttől naplózz a terminálra, időponttal és modulnévvel.

    A basicConfig csak konfigurálatlan root loggerhez ad handlert,
    ezért az ismételt hívás nem duplázza az üzeneteket, és egy külső
    naplókonfigurációt (például a pytest beállításait) sem ír felül.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
