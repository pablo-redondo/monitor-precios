"""Productos reales que se vigilan en la cuenta de prueba, y algunas sugerencias más."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Suggestion:
    name: str
    url: str
    target_cents: int | None = None  # None: solo se sugiere, la cuenta de prueba no lo vigila


_IKEA = "https://www.ikea.com/es/es/p/"
_STEAM = "https://store.steampowered.com/app/"
_HAWKERS = "https://www.hawkersco.com/gafas-de-sol/"
_LIBROS = "https://www.casadellibro.com/"

CATALOG = [
    Suggestion("Cama MALM", f"{_IKEA}malm-estructura-cama-con-2-cajones-blanco-s59175955/", 17000),
    Suggestion("ELDEN RING", f"{_STEAM}1245620/", 3500),
    Suggestion(
        "Cómoda STORKLINTA", f"{_IKEA}storklinta-comoda-3-cajones-efecto-roble-70627531/", 7000
    ),
    Suggestion("Baldur's Gate 3", f"{_STEAM}1086940/", 4000),
    Suggestion(
        "Proyecto Hail Mary",
        f"{_LIBROS}libro-proyecto-hail-mary-edicion-deluxe/9788410466876/18581197",
        2700,
    ),
    Suggestion(
        "Silla MILLBERGET", f"{_IKEA}millberget-silla-giratoria-murum-negro-70489394/", 7000
    ),
    Suggestion(
        "Hawkers One Raw", f"{_HAWKERS}one-raw---polarized-black-dark-HONR21BBTP.html", 1500
    ),
    Suggestion("Stardew Valley", f"{_STEAM}413150/", 900),
    Suggestion(
        "Chaqueta Pompeii", "https://pompeiibrand.com/products/navy-seersucker-chore-jacket", 9500
    ),
    Suggestion("Estantería KALLAX", f"{_IKEA}kallax-estanteria-blanco-30275861/", 12000),
    Suggestion(
        "Nude Project x Sebago",
        "https://nude-project.com/products/ranger-sebago-pink-x-nude-project",
        19900,
    ),
    Suggestion("Red Dead Redemption 2", f"{_STEAM}1174180/", 1500),
    Suggestion("Hades", f"{_STEAM}1145360/"),
    Suggestion("Silla MARKUS", f"{_IKEA}markus-silla-trabajo-vissle-gris-oscuro-70261150/"),
    Suggestion("Librería BILLY", f"{_IKEA}billy-libreria-blanco-20522046/"),
    Suggestion("Hawkers Bel Air", f"{_HAWKERS}bel-air---polarized-khaki-dark-HBEL26EBTP.html"),
]
