"""Turns KpiResults into the ``output_slides`` consumed by ``graph_create_ppt``.

Template contract (VW_Template_Overview.pptx):
  slide 1 (index 0): overview  -> ``Chart 1`` = reference period, ``Chart 2`` = current
  slide 2 (index 1): detail    -> ``Chart 3`` .. ``Chart 9`` = one commodity each

When a brand has more commodities than detail slots, the detail slide is repeated
and the title gets a ``(n/m)`` suffix. Template objects are discovered from the
presentation so that renaming/adding chart slots in the template does not require
code changes, as long as the overview slide keeps exactly two charts.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from pptx import Presentation

from pptcreator.kpi import i18n
from pptcreator.kpi.base import KpiResult, KpiSnapshot, ReportPeriod, Rows
from pptcreator.models.enum import ChartObjects, ChartType

if TYPE_CHECKING:
    from pptcreator.kpi.brand_policy import BrandPolicy

OVERVIEW_SLIDE = 0
DETAIL_SLIDE = 1

# Fallback for {laufkennung} when the KPI source does not know the snapshot's run
LAUFKENNUNG = "V11"


def _natural_key(name: str):
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)]


def discover_chart_slots(prs: Presentation) -> dict[int, list[str]]:
    """Template slide index -> chart object names on it, in natural name order."""
    slots: dict[int, list[str]] = {}
    for slide_index, slide in enumerate(prs.slides):
        names = [
            shape.name.removesuffix(ChartObjects.CHART.value).rstrip()
            for shape in slide.shapes
            if shape.has_chart and shape.name.endswith(ChartObjects.CHART.value)
        ]
        slots[slide_index] = sorted(set(names), key=_natural_key)
    return slots


def validate_template_slots(slots: dict[int, list[str]]) -> None:
    if len(slots.get(OVERVIEW_SLIDE, [])) != 2:
        raise ValueError(
            f"Template slide {OVERVIEW_SLIDE + 1} must contain exactly two charts "
            f"(reference, current); found {slots.get(OVERVIEW_SLIDE)}."
        )
    if not slots.get(DETAIL_SLIDE):
        raise ValueError(
            f"Template slide {DETAIL_SLIDE + 1} must contain at least one chart."
        )


def build_output_slides(
    results: list[KpiResult],
    *,
    template_slots: dict[int, list[str]],
    charts_per_detail_slide: int | None = None,
    show_data_labels: bool | None = None,
    brand_policy: "BrandPolicy | None" = None,
    language: str = "DE",
) -> list[dict]:
    """``language``: deck language of the texts written by this module (week label 'KW'/'CW',
    thousands separator, default data source wording)."""
    validate_template_slots(template_slots)
    overview_slots = template_slots[OVERVIEW_SLIDE]
    detail_slots = template_slots[DETAIL_SLIDE]
    per_slide = min(charts_per_detail_slide or len(detail_slots), len(detail_slots))
    if per_slide < 1:
        raise ValueError("charts_per_detail_slide must be at least 1.")

    output_slides: list[dict] = []
    for result in results:
        result.validate()
        text_values = _text_values(result, brand_policy, language)
        slides = [_overview_slide(result, overview_slots, show_data_labels, language)]
        slides.extend(
            _detail_slides(result, detail_slots, per_slide, show_data_labels, language)
        )
        for slide in slides:
            slide["text_values"] = {
                **text_values,
                "kpi_explanation": _explanation(result),
                "kpi_explanation2": _explanation2(result),
            }
        output_slides.extend(slides)

    logging.info(f"Built {len(output_slides)} output slides for {len(results)} KPI(s).")
    return output_slides


# ------------------------------------------------------------------------------ #


def _chart(
    result: KpiResult,
    rows: Rows,
    headline_lines: list[list[tuple[str, str]]],
    filters: dict,
    show_data_labels,
) -> dict:
    """``headline_lines``: per line a list of (text, part); part 'first' / 'rest' selects
    the template run style (e.g. bold week, regular brand)."""
    headline_lines = [line for line in headline_lines if any(text for text, _ in line)]
    chart = {
        "chart_type": ChartType.DOUGHNUT,
        "filters": filters,
        "fillColor": result.definition.palette,
        "rows": _ordered_rows(rows, result.definition.categories),
        "headline": "\n".join(
            "".join(text for text, _ in line) for line in headline_lines
        ),
        "headline_lines": headline_lines,
    }
    if show_data_labels is not None:
        chart["has_data_labels"] = show_data_labels
    return chart


def _week(period: ReportPeriod, *, short: bool = False, language: str = "DE") -> str:
    """'KW47/2025' (or the label as is); short: 'KW47'. English: 'CW47/2025'."""
    label = period.display if hasattr(period, "display") else str(period)
    if short:
        match = re.search(r"KW\d{2}", label)
        label = match.group(0) if match else label
    return i18n.week_label(label, language)


def _text_values(
    result: KpiResult, brand_policy: "BrandPolicy | None" = None, language: str = "DE"
) -> dict[str, str]:
    """Placeholders of the template's 'Targets' box, data source line and footnote.

    ``footnote`` is always present: an empty string blanks the token, so brands without a
    footnote row never show a literal ``{footnote}`` on the slide. ``kpi_explanation`` and
    ``kpi_explanation2`` are added per slide by the caller (overview and COM slides).
    ``datenquelle_run`` is the current snapshot's run, 'V01-B (46/2025)'; the week label when
    the source does not know it.
    """
    run_label = result.current.run_label
    metric = result.definition.metric
    return {
        "brand": result.brand,
        "week": _week(result.current.period, language=language),
        "laufkennung": run_label.split(" (")[0] if run_label else LAUFKENNUNG,
        "datenquelle_run": run_label or _week(result.current.period, language=language),
        "showed_Bkas": (metric.showed_bkas if metric else "")
        or i18n.text("all_bkas", language),
        "footnote": brand_policy.footnote_text if brand_policy else "",
        "target_label1": "",
        "target_text1": "",
        "target_label2": "",
        "target_text2": "",
    }


def _total_text(rows: Rows, language: str = "DE") -> str:
    return i18n.format_number(sum(r["value"] for r in rows), language)


def _ordered_rows(rows: Rows, categories: list[str]) -> Rows:
    """Rows in palette order so that colours and legends line up across charts."""
    by_category = {}
    for row in rows:
        category, value = list(row.values())[:2]
        by_category[category] = by_category.get(category, 0.0) + float(value)
    return [
        {"category": c, "value": by_category[c]} for c in categories if c in by_category
    ]


def _avg_text(result: KpiResult, text: str | None) -> str:
    label = result.definition.average_label
    if label is None or not text:
        return ""
    return f"{label} {text}"


def _uses_metric(result: KpiResult, snapshot: KpiSnapshot) -> bool:
    """The KPI has a configured metric and the source computed it (Leitstand only)."""
    return result.definition.metric is not None and snapshot.metric_text is not None


EXPLANATION_MARK = "*"
"""Links a value ('45 %*') to its explanation ('* Anteil rote BKAs') on the same slide."""


def _explanation_text(result: KpiResult) -> str:
    metric = result.definition.metric
    return metric.explanation_text if metric is not None else ""


def _explanation(result: KpiResult) -> str:
    text = _explanation_text(result)
    return f"{EXPLANATION_MARK} {text}" if text else ""


def _explanation2(result: KpiResult) -> str:
    """Longer per-KPI note of the ``{kpi_explanation2}`` token; plain text, no marker.

    ``{kpi_explanation}`` keeps explaining the value ('* Anteil rote BKAs'), this text is an
    additional sentence (e.g. what a red BKA is). Empty -> the shape is removed.
    """
    metric = result.definition.metric
    return metric.additional_explanation_text if metric is not None else ""


def _mark(result: KpiResult, value: str) -> str:
    # Only mark a value whose explanation is actually on the slide
    return (
        f"{value}{EXPLANATION_MARK}" if value and _explanation_text(result) else value
    )


def _overview_value(result: KpiResult, snapshot: KpiSnapshot) -> str:
    if _uses_metric(result, snapshot):
        value = result.definition.metric.render(snapshot.metric_text)
    else:
        value = _avg_text(result, snapshot.average_text)
    return _mark(result, value)


def _commodity_metric_value(
    result: KpiResult, snapshot: KpiSnapshot, commodity: str, language: str = "DE"
) -> str:
    """Metric value of a COM; a COM without value gets the metric's empty text ('0 %'),
    avg_age without value falls back to the number of BKAs as before (without a mark).
    """
    metric = result.definition.metric
    text = snapshot.commodity_metric_text.get(commodity) or metric.empty_text
    if text is None:
        return _total_text(snapshot.commodity_rows[commodity], language)
    return _mark(result, metric.render(text))


def _overview_lines(
    result: KpiResult, snapshot: KpiSnapshot, language: str = "DE"
) -> list[list[tuple[str, str]]]:
    """Template: '{week} – {brand}' (week bold) / '{kpi}'."""
    return [
        [
            (_week(snapshot.period, language=language), "first"),
            (f" – {result.brand}", "rest"),
        ],
        [(_overview_value(result, snapshot), "first")],
    ]


def _overview_slide(
    result: KpiResult, slots: list[str], show_data_labels, language: str = "DE"
) -> dict:
    ref, cur = result.reference, result.current
    brand = result.brand
    charts = {
        slots[0]: _chart(
            result,
            ref.total_rows,
            _overview_lines(result, ref, language),
            {"period": str(ref.period), "brand": brand, "role": "reference"},
            show_data_labels,
        ),
        slots[1]: _chart(
            result,
            cur.total_rows,
            _overview_lines(result, cur, language),
            {"period": str(cur.period), "brand": brand, "role": "current"},
            show_data_labels,
        ),
    }
    return {
        "kpi": result.definition.id,
        "template_slide": OVERVIEW_SLIDE,
        "title": result.definition.title,
        "subtitle": result.definition.subtitle,
        "charts": charts,
    }


def _detail_slides(
    result: KpiResult,
    slots: list[str],
    per_slide: int,
    show_data_labels,
    language: str = "DE",
) -> list[dict]:
    cur: KpiSnapshot = result.current
    ref: KpiSnapshot = result.reference
    commodities = list(cur.commodity_rows)
    if not commodities:
        logging.warning(
            f"{result.definition.id}/{result.brand}: no commodities, detail slide skipped."
        )
        return []

    # Balanced pages: 8 commodities with 7 slots -> 4 + 4 instead of 7 + 1
    page_count = -(-len(commodities) // per_slide)
    page_size = -(-len(commodities) // page_count)
    pages = [
        commodities[i : i + page_size] for i in range(0, len(commodities), page_size)
    ]
    slides = []
    for page_number, page in enumerate(pages, start=1):
        charts = {}
        for slot, commodity in zip(slots, page):
            headline = _commodity_headline(result, commodity, cur, ref, language)
            charts[slot] = _chart(
                result,
                cur.commodity_rows[commodity],
                headline,
                {
                    "period": str(cur.period),
                    "reference_period": str(ref.period),
                    "brand": result.brand,
                    "commodity": commodity,
                },
                show_data_labels,
            )
        title = result.definition.title
        if len(pages) > 1:
            title = f"{title} ({page_number}/{len(pages)})"
        slides.append(
            {
                "kpi": result.definition.id,
                "template_slide": DETAIL_SLIDE,
                "title": title,
                "subtitle": result.definition.subtitle,
                "charts": charts,
            }
        )
    return slides


def _commodity_headline(
    result: KpiResult,
    commodity: str,
    cur: KpiSnapshot,
    ref: KpiSnapshot,
    language: str = "DE",
) -> list[list[tuple[str, str]]]:
    """Template: '{COM} {kpi}' / '{different KW}: {kpi}'.

    {kpi} is the configured metric (e.g. '45 %'), else the average (KPI with
    ``average_label``) or the number of BKAs/errors. '-' when the reference week has no
    data for the COM.
    """
    ref_week = _week(ref.period, language=language)
    if _uses_metric(result, cur):
        current_value = _commodity_metric_value(result, cur, commodity, language)
        if commodity in ref.commodity_rows:
            reference_value = (
                _commodity_metric_value(result, ref, commodity, language)
                if _uses_metric(result, ref)
                else _total_text(ref.commodity_rows[commodity], language)
            )
        else:
            reference_value = "-"
        return [
            [(f"{commodity} {current_value}", "first")],
            [(f"{ref_week}: {reference_value}", "first")],
        ]

    label = result.definition.average_label
    cur_avg = cur.commodity_average_text.get(commodity)
    if label is not None and cur_avg:
        ref_avg = ref.commodity_average_text.get(commodity)
        current_value = _mark(result, f"{label} {cur_avg}")
        reference_value = _mark(result, f"{label} {ref_avg}") if ref_avg else "-"
    else:
        current_value = _total_text(cur.commodity_rows[commodity], language)
        ref_rows = ref.commodity_rows.get(commodity)
        reference_value = _total_text(ref_rows, language) if ref_rows else "-"
    return [
        [(f"{commodity} {current_value}", "first")],
        [(f"{ref_week}: {reference_value}", "first")],
    ]
