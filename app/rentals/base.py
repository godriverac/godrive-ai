"""Contrato da integração com o software de gestão Rentals.

O resto da aplicação só conhece esta interface. Quando a documentação real do Rentals
chegar, implementa-se `RentalsHttpClient` com os mesmos métodos — nada mais muda.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime


class RentalsError(Exception):
    """Erro de comunicação ou de negócio vindo do Rentals."""


class RentalsUnavailable(RentalsError):
    """O Rentals não responde ou ainda não está configurado."""


class RentalsConflict(RentalsError):
    """Pedido recusado (sem disponibilidade, preço mudou, dados inválidos...)."""


@dataclass
class Station:
    code: str
    name: str
    address: str
    opening_hours: str
    latitude: float | None = None
    longitude: float | None = None
    shuttle_info: str | None = None


@dataclass
class Category:
    code: str
    name: str
    example_models: str
    seats: int
    transmission: str
    luggage: str
    photo_url: str | None = None


@dataclass
class Extra:
    code: str
    name: str
    price_per_day: float
    max_price: float | None = None


@dataclass
class PriceLine:
    description: str
    amount: float


@dataclass
class Offer:
    category: Category
    available: bool
    total_price: float
    currency: str
    lines: list[PriceLine]
    deposit: float
    excess: float
    mileage: str
    rentals_quote_ref: str | None = None


@dataclass
class CustomerData:
    first_name: str
    last_name: str
    email: str
    phone: str
    country: str | None = None
    flight_number: str | None = None
    notes: str | None = None


@dataclass
class ReservationResult:
    reference: str
    status: str
    total_price: float
    currency: str
    raw: dict = field(default_factory=dict)


@dataclass
class ReservationInfo:
    reference: str
    status: str
    pickup_station: str
    return_station: str
    pickup_at: datetime
    return_at: datetime
    category_code: str
    total_price: float
    currency: str
    customer_last_name: str
    customer_email: str


class RentalsClient(ABC):
    name = "base"

    @abstractmethod
    def health(self) -> bool: ...

    @abstractmethod
    def list_stations(self) -> list[Station]: ...

    @abstractmethod
    def list_categories(self) -> list[Category]: ...

    @abstractmethod
    def list_extras(self) -> list[Extra]: ...

    @abstractmethod
    def get_offers(
        self,
        pickup_station: str,
        return_station: str,
        pickup_at: datetime,
        return_at: datetime,
        extras: list[str] | None = None,
        category_code: str | None = None,
    ) -> list[Offer]:
        """Preços e disponibilidade reais. Nunca calculados pela IA."""

    @abstractmethod
    def get_rental_conditions(self) -> dict: ...

    @abstractmethod
    def create_reservation(
        self,
        pickup_station: str,
        return_station: str,
        pickup_at: datetime,
        return_at: datetime,
        category_code: str,
        extras: list[str],
        customer: CustomerData,
        expected_total: float,
        idempotency_key: str,
        channel: str | None = None,
    ) -> ReservationResult:
        """Cria a reserva. Tem de ser idempotente para a mesma `idempotency_key`."""

    @abstractmethod
    def get_reservation(self, reference: str) -> ReservationInfo | None: ...

    # Pagamentos (opcional por fornecedor)
    def register_payment(self, reference: str, amount: float, payment_reference: str) -> None:
        raise RentalsUnavailable("Este sistema não permite registar pagamentos.")

    def cancel_reservation(self, reference: str) -> None:
        raise RentalsUnavailable("Este sistema não permite anular reservas.")
