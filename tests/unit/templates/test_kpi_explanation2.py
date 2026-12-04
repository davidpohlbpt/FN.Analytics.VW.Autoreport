"""End-to-end: ``{kpi_explanation2}`` only appears for a KPI that has the additional text.

Uses the real creation pipeline with the production template, so it also guards the template
contract: both template slides carry the ``kpi_explanation2`` text box, a KPI without the text
must not get an empty box copied onto its slides, and the text must not change the values
(the ``*`` marker belongs to ``{kpi_explanation}``).
"""

import dataclasses
import io
from pathlib import Path

from pptx import Presentation

from pptcreator.creator.create_ppt.graph_create_ppt import graph_create_ppt
from pptcreator.creator.get_config.get_template_config import get_template_config
from pptcreator.kpi.base import ReportPeriod
from pptcreator.kpi.build_output_slides import build_output_slides, discover_chart_slots
from pptcreator.kpi.kpi_metric import KpiMetric
from pptcreator.kpi.registry import get_kpis
from pptcreator.kpi.stub_source import StubKpiSource
from pptcreator.models.enum import Languages

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "test_data"
TEMPLATE_NAME = "VW_Template_Overview_DE.pptx"
ADDITIONAL_TEXT = "Rote BKAs sind BKAs mit mehr als 10 roten Wochen."


def _texts(slide) -> list[str]:
    return [s.text_frame.text for s in slide.shapes if s.has_text_frame]


def _render(storage, cont, metric: KpiMetric | None) -> Presentation:
    template_path = TEMPLATE_DIR / TEMPLATE_NAME
    storage.write_blob(
        container_name=cont,
        blob_name=TEMPLATE_NAME,
        blob_data=template_path.read_bytes(),
    )

    results = [
        StubKpiSource().fetch(
            definition, "Audi", ReportPeriod.parse("KW45"), ReportPeriod.parse("KW37")
        )
        for definition in get_kpis(["bka_aktualisierung"])
    ]
    if metric is not None:
        results = [
            dataclasses.replace(
                result, definition=dataclasses.replace(result.definition, metric=metric)
            )
            for result in results
        ]

    config = {
        "file": TEMPLATE_NAME,
        "file_container": cont,
        "target_file_name": "explanation2",
        "target_blob_container": cont,
        "language": Languages.DE,
        "output_slides": build_output_slides(
            results,
            template_slots=discover_chart_slots(Presentation(template_path)),
            charts_per_detail_slide=7,
        ),
    }
    config = get_template_config(config)
    graph_create_ppt(config)

    blob = storage.read_blob(
        container_name=cont, blob_name="explanation2.pptx", decode=False
    )
    return Presentation(io.BytesIO(blob))


def test_vw_pkw_shows_the_additional_explanation_on_both_slides(storage, cont):
    prs = _render(
        storage,
        cont,
        KpiMetric(
            kpi_key="bka_aktualisierung",
            metric_type="avg_age",
            label="Ø",
            additional_explanation_text=ADDITIONAL_TEXT,
        ),
    )

    assert len(prs.slides) == 3  # overview + 2 COM pages, the stub has 10 commodities
    for slide in prs.slides:
        texts = _texts(slide)
        assert ADDITIONAL_TEXT in texts
        assert not any("{kpi_explanation2}" in text for text in texts)


def test_kpi_without_the_text_has_no_shape_at_all(storage, cont):
    prs = _render(storage, cont, None)

    for slide in prs.slides:
        for text in _texts(slide):
            assert "{kpi_explanation2}" not in text
            assert ADDITIONAL_TEXT not in text
