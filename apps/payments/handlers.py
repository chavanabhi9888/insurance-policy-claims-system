"""Fulfilment registry: domain apps plug in here, so payments never imports them."""

from collections.abc import Callable


class FulfilmentError(Exception):
    """Money arrived but the thing it paid for can no longer be delivered; it will be refunded."""


_handlers: dict[str, Callable] = {}


def register(purpose: str, handler: Callable) -> None:
    _handlers[purpose] = handler


def fulfil(payment) -> None:
    _handlers[payment.purpose](payment)
