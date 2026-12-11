from __future__ import annotations

from app.config import get_settings
from app.rentals.base import RentalsClient

_client: RentalsClient | None = None


def get_rentals() -> RentalsClient:
    global _client
    if _client is None:
        s = get_settings()
        if s.rentals_mode == "off":
            from app.rentals.off import NoRentalsClient

            _client = NoRentalsClient()
        elif s.rentals_mode in ("way2rentals", "http"):
            from app.rentals.way2rentals import Way2RentalsClient

            _client = Way2RentalsClient(s.w2r_base_url, s.w2r_username, s.w2r_password, s.w2r_secret,
                                        s.w2r_rent_id, agency_id=s.w2r_agency_id,
                                        pay_on_arrival=s.w2r_pay_on_arrival, body_format=s.w2r_body_format,
                                        sources={"whatsapp": s.w2r_source_whatsapp, "voice": s.w2r_source_voice,
                                                 "webchat": s.w2r_source_webchat},
                                        payment_type=s.w2r_payment_type, payment_mode=s.w2r_payment_mode)
        else:
            from app.rentals.mock import MockRentalsClient

            _client = MockRentalsClient()
    return _client


def set_rentals(client: RentalsClient | None) -> None:
    """Permite trocar o cliente (testes)."""
    global _client
    _client = client
