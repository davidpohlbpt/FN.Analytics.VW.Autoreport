"""The value shown under each donut, e.g. 'Ø 2 Jahre, 5 Monate', '45 %' or '120 / 30'.

One row per KPI in ``T_Control_Autoreport_KpiMetrics`` describes the value in structured
form (never as SQL): which columns of ``T_RESULT_Leitstand_Overview`` are summed for the
numerator and the denominator, how the result is formatted, its label and the
explanation shown on overview and COM slides (``{kpi_explanation}``), plus an optional
longer note (``{kpi_explanation2}``) for KPIs that need more room.

A KPI without an (active, valid) row, or a stage without the table, keeps the previous
behaviour driven by ``T_Control_Autoreport_Mappings.average_label``.
"""

from __future__ import annotations

import dataclasses
import logging
import re
from decimal import ROUND_HALF_UP, Decimal

import pandas as pd

from pptcreator.kpi import i18n
from pptcreator.models.models import AutoreportKpiMetrics
from pptcreator.utils.read_data import read_data

METRIC_AVG_AGE = "avg_age"
METRIC_PERCENT = "percent"
METRIC_RATIO = "ratio"
METRIC_COUNT = "count"
METRIC_TYPES = (METRIC_AVG_AGE, METRIC_PERCENT, METRIC_RATIO, METRIC_COUNT)

# Same rule as leitstand_source._SAFE_COLUMN; kept here so the table can be validated on load
_SAFE_COLUMN = re.compile(r"^[A-Za-z0-9_\u00C0-\u017F]+$")


@dataclasses.dataclass(frozen=True)
class KpiMetric:
    kpi_key: str
    metric_type: str
    numerator_columns: tuple[str, ...] = ()
    """Summed per row; empty -> the donut total (sum of the chart's slices)."""

    numerator_not_null_column: str | None = None
    """Only rows where this column IS NOT NULL count towards the numerator."""

    denominator_columns: tuple[str, ...] = ()
    """Summed per row; empty -> the donut total."""

    label: str = ""
    """Prefix in front of the value, e.g. 'Ø'; may be empty."""

    explanation_text: str = ""

    additional_explanation_text: str = ""
    """Longer per-KPI note for the template's ``{kpi_explanation2}`` token; '' -> no shape."""

    showed_bkas: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "numerator_columns", tuple(self.numerator_columns))
        object.__setattr__(self, "denominator_columns", tuple(self.denominator_columns))
        if self.metric_type not in METRIC_TYPES:
            raise ValueError(
                f"{self.kpi_key}: unknown metric_type {self.metric_type!r}; expected {METRIC_TYPES}."
            )
        columns = [*self.numerator_columns, *self.denominator_columns]
        if self.numerator_not_null_column:
            columns.append(self.numerator_not_null_column)
        unsafe = [c for c in columns if not _SAFE_COLUMN.match(c)]
        if unsafe:
            raise ValueError(f"{self.kpi_key}: invalid column name(s) {unsafe}.")

    @property
    def empty_text(self) -> str | None:
        """Value text when there is no data / the denominator is 0.

        ``None`` for avg_age: the headline falls back to the previous behaviour.
        """
        return {
            METRIC_PERCENT: format_percent(0, 0),
            METRIC_RATIO: format_ratio(0, 0),
            METRIC_COUNT: format_count(0),
        }.get(self.metric_type)

    def format(self, numerator: float | None, denominator: float | None, *, language: str = "DE") -> str:
        """Format a ratio/percent/count value (avg_age is formatted by the source)."""
        if self.metric_type == METRIC_PERCENT:
            return format_percent(numerator, denominator)
        if self.metric_type == METRIC_RATIO:
            return format_ratio(numerator, denominator, language=language)
        if self.metric_type == METRIC_COUNT:
            return format_count(numerator, language=language)
        raise ValueError(f"{self.kpi_key}: {self.metric_type} values are formatted by the source.")

    def render(self, text: str) -> str:
        return f"{self.label} {text}".strip() if self.label else text


def format_percent(numerator: float | None, denominator: float | None) -> str:
    """Whole percent, half up: '45 %'. A denominator of 0 / no data gives '0 %'."""
    if not denominator:
        return "0 %"
    percent = Decimal(str(float(numerator or 0) * 100 / float(denominator)))
    return f"{int(percent.quantize(Decimal('1'), rounding=ROUND_HALF_UP))} %"


def format_ratio(numerator: float | None, denominator: float | None, *, language: str = "DE") -> str:
    """'120 / 30' (absolute numbers, not a percentage)."""
    return f"{format_count(numerator, language=language)} / {format_count(denominator, language=language)}"


def format_count(value: float | None, *, language: str = "DE") -> str:
    return i18n.format_number(value, language)


# ------------------------------------------------------------------------------ #
# Loading
# ------------------------------------------------------------------------------ #


def load_kpi_metrics(language: str = "DE") -> dict[str, KpiMetric]:
    """kpi_key -> metric of all active, valid rows. A missing table means "none".

    ``explanation_text`` / ``showed_bkas`` come from the ``_de`` or ``_en`` column of the deck
    language; an empty English text falls back to the German one (logged).
    ``additional_explanation_text`` has no fallback: an English deck shows nothing rather than
    a German sentence. A stage whose table lacks that column yet is read without it (logged),
    so the code can ship before the migration.
    """
    suffix = i18n.as_language(language).value.lower()
    try:
        rows = read_data(AutoreportKpiMetrics, ["is_active"], [True])
    except Exception as exc:  # stage without the KpiMetrics table (or not yet migrated by 003)
        rows = _read_without_additional_explanation(exc)
        if rows is None:
            return {}
    if rows is None or rows.empty:
        return {}

    metrics: dict[str, KpiMetric] = {}
    for row in rows.to_dict("records"):
        key = _text(row.get("kpi_key"))
        if not key:
            continue
        try:
            metric = KpiMetric(
                kpi_key=key,
                metric_type=(_text(row.get("metric_type")) or "").lower(),
                numerator_columns=_columns(row.get("numerator_columns")),
                numerator_not_null_column=_text(row.get("numerator_not_null_column")),
                denominator_columns=_columns(row.get("denominator_columns")),
                label=_text(row.get("label")) or "",
                explanation_text=_localized(row, "explanation_text", suffix),
                additional_explanation_text=_text(
                    row.get(f"additional_explanation_text_{suffix}")
                )
                or "",
                showed_bkas=_localized(row, "showed_bkas", suffix),
            )
        except ValueError as exc:
            logging.warning(f"Ignoring KPI metric row {row.get('id')}: {exc}")
            continue
        if key in metrics:
            logging.warning(f"Duplicate active KPI metric rows for {key!r}; using the first one.")
            continue
        metrics[key] = metric
    logging.info(f"KPI metrics configured for {sorted(metrics)}")
    return metrics


def _additional_explanation_columns() -> tuple[str, ...]:
    return ("additional_explanation_text_de", "additional_explanation_text_en")


def _read_without_additional_explanation(exc: Exception) -> pd.DataFrame | None:
    """Re-read the table without the ``additional_explanation_text_*`` columns.

    ``read_data`` selects every column the model knows, so on a stage where the migration has
    not run yet the whole read fails and every metric would silently fall back to
    ``average_label``. Retry explicitly so only the new token stays empty. ``None`` when the
    retry fails as well (then the table itself is unavailable, reported as before).
    """
    keep = [
        column
        for column in AutoreportKpiMetrics.__table__.columns.keys()
        if column not in _additional_explanation_columns()
    ]
    try:
        rows = read_data(AutoreportKpiMetrics, ["is_active"], [True], select_columns=keep)
    except Exception:
        logging.warning(f"Could not read T_Control_Autoreport_KpiMetrics: {exc}")
        return None
    logging.warning(
        "Read T_Control_Autoreport_KpiMetrics without the additional_explanation_text columns "
        f"({type(exc).__name__}); {{kpi_explanation2}} stays empty until "
        "005_autoreport_kpi_explanation2.sql has run."
    )
    return rows


def attach_metrics(kpis: list, metrics: dict[str, KpiMetric]) -> list:
    """Return the KpiDefinitions with their metric set (unchanged when not configured)."""
    return [
        dataclasses.replace(kpi, metric=metrics[kpi.id]) if kpi.id in metrics else kpi
        for kpi in kpis
    ]


def _localized(row: dict, column: str, suffix: str) -> str:
    """``<column>_<suffix>``; an empty English text falls back to ``<column>_de``."""
    text = _text(row.get(f"{column}_{suffix}"))
    if text is None and suffix != "de":
        text = _text(row.get(f"{column}_de"))
        if text:
            logging.warning(f"{row.get('kpi_key')}: no {column}_{suffix}; using the German text.")
    return text or ""


def _columns(value) -> tuple[str, ...]:
    text = _text(value)
    if not text:
        return ()
    return tuple(part.strip() for part in text.split(",") if part.strip())


def _text(value) -> str | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    return text or None
