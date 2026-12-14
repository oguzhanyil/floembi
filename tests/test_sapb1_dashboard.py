"""Check the navigable, data-bound pages against the delivered desktop document."""
import os
from pathlib import Path

import pytest

from floem_bi.document.document import Document
from floem_bi.report import VisualQuery


@pytest.fixture
def demo(tmp_path):
    release = os.environ.get("FLOEM_TEST_SAPB1_RELEASE")
    if not release:
        pytest.skip("Set FLOEM_TEST_SAPB1_RELEASE to the generated demo")
    document = Document.open(tmp_path, Path(release))
    try:
        yield document
    finally:
        document.close()


def test_live_visuals_and_composite_card_hit_targets(demo):
    pages = {p["id"]: p for p in demo.content.report["pages"]}
    assert len(pages) == 35                     # 17 temel sayfa + 6 modülün üçer sayfası
    links, queries = {}, 0
    for page_id, page in pages.items():
        visuals = page["visuals"]
        links[page_id] = set()
        for index, v in enumerate(visuals):
            kind = v["type"]
            if kind == "button":
                target = v["format"]["action"]["pageId"]
                assert v["format"]["text"] == pages[target]["name"]
                links[page_id].add(target)
                for x_fraction, y_fraction in ((.04,.04), (.5,.5), (.96,.96)):
                    x, y = v["x"] + v["w"] * x_fraction, v["y"] + v["h"] * y_fraction
                    assert not any(other["x"] <= x < other["x"] + other["w"] and
                                   other["y"] <= y < other["y"] + other["h"] for other in visuals[index+1:]), (page_id, v["id"])
            elif kind not in ("shape", "text", "image"):
                groups, values = v["group"] + v.get("legend", []), v["values"] + v.get("target", [])
                if kind == "slicer" and v["format"]["slicerStyle"] == "range":
                    values = [dict(groups[0], agg=agg) for agg in ("min", "max")]
                    groups = []
                result = demo.query(VisualQuery(group=groups, values=values, filters=v["filters"], limit=3))
                assert result["columns"], (page_id, v["id"])
                assert "templatePreview" not in v["format"]
                if page_id == "Mizan" and v["id"] == "kpi0Deger":
                    assert result["rows"] == [[0]]
                queries += 1
    assert queries == 464
    reached = {"AnaMenu"}
    while True:
        connected = reached.union(*(links[n] for n in reached))
        if connected == reached:
            break
        reached = connected
    assert reached == pages.keys()
    assert {"SatisAnalizi", "SatinalmaAnalizi"} <= links["SatisMenu"]
    assert len(next(v for v in pages["Mizan"]["visuals"] if v["id"] == "mtxMizan")["group"]) == 7
