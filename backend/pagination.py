from typing import Annotated, Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel

PageLimit = Annotated[int, Query(ge=1, le=100)]
PageOffset = Annotated[int, Query(ge=0, le=2147483647)]
Item = TypeVar("Item")


class Page(BaseModel, Generic[Item]):
    items: list[Item]
    total: int
