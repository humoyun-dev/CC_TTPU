"""Ro'yxat endpointlari uchun limit/offset — chegarasiz ro'yxatlarni oldini olish."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query


@dataclass
class Page:
    limit: int
    offset: int


def _page(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page:
    return Page(limit=limit, offset=offset)


Paginate = Annotated[Page, Depends(_page)]
