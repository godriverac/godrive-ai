"""Sem ligação ao Rentals: modo "pedidos de orçamento".

O assistente não dá preços nem cria reservas; recolhe o pedido para um colaborador responder.
"""
from __future__ import annotations

from app.rentals.base import RentalsClient, RentalsUnavailable


class NoRentalsClient(RentalsClient):
    name = "off"

    def health(self) -> bool:
        return False

    def _off(self, *args, **kwargs):
        raise RentalsUnavailable("Sem ligação ao Rentals (modo pedidos de orçamento).")

    list_stations = list_categories = list_extras = get_offers = _off
    get_rental_conditions = create_reservation = get_reservation = _off
