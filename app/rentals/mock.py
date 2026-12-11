"""Rentals SIMULADO — dados fictícios para desenvolvimento e testes.

Nada aqui representa preços, viaturas ou estações reais da GoDrive. Tudo o que é
devolvido leva a marca "SIMULAÇÃO" para não ser confundido com dados reais.
"""
from __future__ import annotations

import math
import secrets
import threading
from datetime import datetime

from app.rentals.base import (
    Category,
    CustomerData,
    Extra,
    Offer,
    PriceLine,
    RentalsClient,
    RentalsConflict,
    ReservationInfo,
    ReservationResult,
    Station,
)

STATIONS = [
    Station("LIS", "Lisboa Aeroporto (SIMULAÇÃO)", "Morada fictícia — Lisboa", "07:00-23:00",
            38.7742, -9.1342, "Shuttle gratuito: ponto de encontro fictício na saída das Chegadas."),
    Station("OPO", "Porto Aeroporto (SIMULAÇÃO)", "Morada fictícia — Maia", "07:00-23:00",
            41.2421, -8.6788, "Shuttle gratuito: ponto de encontro fictício no piso 0."),
    Station("FAO", "Faro Aeroporto (SIMULAÇÃO)", "Morada fictícia — Faro", "08:00-22:00",
            37.0144, -7.9659, "Shuttle gratuito: ponto de encontro fictício junto ao parque P2."),
]

CATEGORIES = [
    Category("A", "Mini", "Fiat 500 ou similar", 4, "manual", "1 mala pequena"),
    Category("B", "Económico", "Renault Clio ou similar", 5, "manual", "1 mala grande + 1 pequena"),
    Category("C", "Compacto", "VW Golf ou similar", 5, "manual", "2 malas grandes"),
    Category("D", "Compacto Automático", "Peugeot 308 Auto ou similar", 5, "automático", "2 malas grandes"),
    Category("F", "SUV Familiar", "Nissan Qashqai ou similar", 5, "automático", "3 malas grandes"),
    Category("M", "Carrinha 9 lugares", "Renault Trafic ou similar", 9, "manual", "4 malas grandes"),
]

DAILY_RATE = {"A": 25.0, "B": 30.0, "C": 38.0, "D": 45.0, "F": 60.0, "M": 95.0}
FLEET = {"LIS": {"A": 6, "B": 8, "C": 6, "D": 4, "F": 3, "M": 2},
         "OPO": {"A": 4, "B": 6, "C": 4, "D": 3, "F": 2, "M": 1},
         "FAO": {"A": 5, "B": 6, "C": 5, "D": 3, "F": 3, "M": 2}}
DEPOSIT = {"A": 800.0, "B": 900.0, "C": 1000.0, "D": 1100.0, "F": 1400.0, "M": 1800.0}
EXCESS = {"A": 1200.0, "B": 1300.0, "C": 1500.0, "D": 1600.0, "F": 2000.0, "M": 2500.0}

EXTRAS = [
    Extra("GPS", "GPS", 6.0, 60.0),
    Extra("CHILD_SEAT", "Cadeira de criança", 7.0, 70.0),
    Extra("BOOSTER", "Assento elevatório", 5.0, 50.0),
    Extra("ADD_DRIVER", "Condutor adicional", 8.0, 80.0),
    Extra("SCDW", "Seguro sem franquia (SCDW)", 18.0, None),
]
ONE_WAY_FEE = 75.0
SUMMER_MONTHS = {6, 7, 8, 9}


def _rental_days(pickup_at: datetime, return_at: datetime) -> int:
    hours = (return_at - pickup_at).total_seconds() / 3600
    # 24 h por dia, com 59 minutos de tolerância
    return max(1, math.ceil((hours - 59 / 60) / 24))


class MockRentalsClient(RentalsClient):
    name = "mock"

    def __init__(self):
        self._lock = threading.Lock()
        self._reservations: dict[str, dict] = {}
        self._by_idempotency: dict[str, str] = {}
        self.fail_next_create = False  # usado em testes de erro
        self.price_drift = 0.0  # usado em testes: simula alteração de preço

    def health(self) -> bool:
        return True

    def list_stations(self):
        return list(STATIONS)

    def list_categories(self):
        return list(CATEGORIES)

    def list_extras(self):
        return list(EXTRAS)

    def get_rental_conditions(self) -> dict:
        return {
            "aviso": "SIMULAÇÃO — condições fictícias, substituir pelas reais do Rentals.",
            "idade_minima": "21 anos, carta há pelo menos 2 anos",
            "quilometragem": "ilimitada",
            "combustivel": "levantar e devolver com o mesmo nível",
            "caucao": "bloqueada em cartão de crédito do condutor principal no levantamento",
            "documentos": "carta de condução, documento de identificação, cartão de crédito",
            "cancelamento": "gratuito até 48 h antes do levantamento",
        }

    def _station(self, code: str) -> Station:
        for s in STATIONS:
            if s.code == code:
                return s
        raise RentalsConflict(f"Estação desconhecida: {code}")

    def _booked(self, station: str, category: str, pickup_at: datetime, return_at: datetime) -> int:
        n = 0
        for r in self._reservations.values():
            if r["status"] != "confirmed" or r["pickup_station"] != station or r["category_code"] != category:
                continue
            if r["pickup_at"] < return_at and pickup_at < r["return_at"]:
                n += 1
        return n

    def _price(self, category: str, pickup_station: str, return_station: str,
               pickup_at: datetime, return_at: datetime, extras: list[str]) -> tuple[float, list[PriceLine]]:
        days = _rental_days(pickup_at, return_at)
        rate = DAILY_RATE[category] * (1.4 if pickup_at.month in SUMMER_MONTHS else 1.0) + self.price_drift
        lines = [PriceLine(f"Aluguer {days} dia(s) x {rate:.2f} EUR", round(rate * days, 2))]
        if pickup_station != return_station:
            lines.append(PriceLine("Taxa de devolução noutra estação", ONE_WAY_FEE))
        for code in extras:
            extra = next((e for e in EXTRAS if e.code == code), None)
            if extra is None:
                raise RentalsConflict(f"Serviço adicional desconhecido: {code}")
            amount = extra.price_per_day * days
            if extra.max_price is not None:
                amount = min(amount, extra.max_price)
            lines.append(PriceLine(f"{extra.name} ({days} dia(s))", round(amount, 2)))
        return round(sum(line.amount for line in lines), 2), lines

    def get_offers(self, pickup_station, return_station, pickup_at, return_at, extras=None, category_code=None):
        self._station(pickup_station)
        self._station(return_station)
        if return_at <= pickup_at:
            raise RentalsConflict("A data de devolução tem de ser posterior ao levantamento.")
        extras = extras or []
        offers = []
        for cat in CATEGORIES:
            if category_code and cat.code != category_code:
                continue
            fleet = FLEET[pickup_station].get(cat.code, 0)
            available = self._booked(pickup_station, cat.code, pickup_at, return_at) < fleet
            total, lines = self._price(cat.code, pickup_station, return_station, pickup_at, return_at, extras)
            offers.append(Offer(cat, available, total, "EUR", lines, DEPOSIT[cat.code],
                                0.0 if "SCDW" in extras else EXCESS[cat.code], "ilimitada"))
        return offers

    def create_reservation(self, pickup_station, return_station, pickup_at, return_at, category_code,
                           extras, customer: CustomerData, expected_total, idempotency_key, channel=None):
        with self._lock:
            if idempotency_key in self._by_idempotency:
                ref = self._by_idempotency[idempotency_key]
                r = self._reservations[ref]
                return ReservationResult(ref, r["status"], r["total_price"], "EUR", {"idempotent_replay": True})
            if self.fail_next_create:
                self.fail_next_create = False
                raise RentalsConflict("Erro simulado do Rentals.")
            fleet = FLEET[pickup_station].get(category_code, 0)
            if self._booked(pickup_station, category_code, pickup_at, return_at) >= fleet:
                raise RentalsConflict("Sem disponibilidade para a categoria pedida.")
            total, _ = self._price(category_code, pickup_station, return_station, pickup_at, return_at, extras)
            if abs(total - expected_total) > 0.009:
                raise RentalsConflict(f"Preço alterado: esperado {expected_total}, atual {total}.")
            ref = "SIM-" + secrets.token_hex(3).upper()
            self._reservations[ref] = {
                "status": "confirmed", "pickup_station": pickup_station, "return_station": return_station,
                "pickup_at": pickup_at, "return_at": return_at, "category_code": category_code,
                "extras": list(extras), "total_price": total, "customer": customer,
            }
            self._by_idempotency[idempotency_key] = ref
            return ReservationResult(ref, "confirmed", total, "EUR")

    def get_reservation(self, reference):
        r = self._reservations.get(reference)
        if not r:
            return None
        return ReservationInfo(reference, r["status"], r["pickup_station"], r["return_station"], r["pickup_at"],
                               r["return_at"], r["category_code"], r["total_price"], "EUR",
                               r["customer"].last_name, r["customer"].email)

    def register_payment(self, reference, amount, payment_reference):
        r = self._reservations.get(reference)
        if r is None:
            raise RentalsConflict("Reserva inexistente.")
        r["paid"] = {"amount": amount, "reference": payment_reference}

    def cancel_reservation(self, reference):
        r = self._reservations.get(reference)
        if r is None:
            raise RentalsConflict("Reserva inexistente.")
        r["status"] = "cancelled"
