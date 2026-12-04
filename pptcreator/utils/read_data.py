import pandas as pd
from pycore.easy import data_repo
from pycore.schemas import Filter, FilterOperator
from sqlalchemy.orm import DeclarativeBase


def read_data(
    table: type[DeclarativeBase],
    columns: list,
    values: list,
    select_columns: list[str] | None = None,
) -> pd.DataFrame:
    """``columns``/``values`` are equal filters; ``select_columns`` limits the read columns
    (default: all), so a model may know columns the deployed table does not have yet."""

    filters = [
        Filter(type=FilterOperator.equal, name=col, value=val)
        for col, val in zip(columns, values)
    ]
    data = data_repo.read_table_with_filters(
        table=table, columns=select_columns, filters=filters
    )
    return data
