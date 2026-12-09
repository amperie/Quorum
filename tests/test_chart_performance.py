"""Bounded synthetic stress fixtures; no provider calls or production mutations."""
import json
from collections import OrderedDict
from threading import RLock
from time import perf_counter
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect

from quorum.services.inspection import InspectionService
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_selected_series_cache_copy():
    data = {f"metric-{i}": {"points": [{"time_us": t, "value": t} for t in range(1000)]}
            for i in range(100)}
    inspector = InspectionService(SimpleNamespace(
        storage=SimpleNamespace(get_view_runs=lambda view: None),
        context={"limits": {"max_event_range": 100000, "projection_cache_bytes": 10000000}},
        metric_cache=OrderedDict(), metric_cache_lock=RLock()))
    inspector._round_series = lambda run, view: data
    view = SimpleNamespace(model_dump=lambda **kwargs: {})
    inspector.round_series("run", view, metric_key="missing")
    timings = {}
    for label, kwargs in [("all", {}), ("selected", {"metric_key": "metric-0"})]:
        start = perf_counter()
        for _ in range(10):
            result = inspector.round_series("run", view, **kwargs)
        timings[label] = round((perf_counter() - start) * 1000, 2)
    result["metric-0"]["points"][0]["value"] = -1
    assert data["metric-0"]["points"][0]["value"] == 0
    assert inspector.round_series("run", view, metric_key="missing") == {}
    assert list(result) == ["metric-0"]
    print("Cache copy, 10 requests (ms):", timings)


def test_many_agent_chart_filtering(browser_app):
    page, manifest, errors = browser_app
    login(page)
    requests = []
    descriptors = [{"key": f"stress:{i}", "label": f"Agent {i}", "participant": str(i),
                    "comparison_group": "stress", "comparison_label": "Synthetic stress",
                    "units": "count", "metric_version": "1"} for i in range(10)]

    def views(route):
        response = route.fetch()
        body = response.json()
        body["data"]["series"].extend(descriptors)
        route.fulfill(response=response, json=body)

    def series(route):
        key = parse_qs(urlparse(route.request.url).query)["metric_key"][0]
        if not key.startswith("stress:"):
            route.continue_()
            return
        requests.append(key)
        route.fulfill(json={"data": {
            "availability": "available", "definition": {"units": "count", "metric_version": "1"},
            "points": [{"time_us": i, "value": (i + int(key.split(':')[1])) % 100} for i in range(500)],
            "returned_count": 500, "original_count": 500, "method": "none"}})

    page.route("**/views?*", views)
    page.route("**/metric-series?*", series)
    page.evaluate("id=>window.quorum.openRun(id)", manifest["runs"][0]["run_id"])
    page.get_by_role("button", name="Charts", exact=True).click()
    page.get_by_role("button", name="Show recorded charts", exact=True).click()
    start = perf_counter()
    page.get_by_label("Chart series", exact=True).select_option("agents:stress")
    chart = page.locator('svg[aria-label^="agents:stress"]')
    expect(chart.locator("circle")).to_have_count(5000)
    initial_ms = (perf_counter() - start) * 1000
    timings = []
    for _ in range(3):
        start = perf_counter()
        page.get_by_label("Show agent 0", exact=True).uncheck()
        expect(chart.locator("circle")).to_have_count(4500)
        page.get_by_label("Show agent 0", exact=True).check()
        expect(chart.locator("circle")).to_have_count(5000)
        timings.append(round((perf_counter() - start) * 1000, 2))
    assert len(requests) == 10  # Filtering must reuse fetched series.
    chart.locator("circle").first.focus()
    expect(page.locator('.chart-tooltip:visible')).to_contain_text("Recorded time")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors
    print(json.dumps({"synthetic_points": 5000, "initial_ms": round(initial_ms, 2),
                      "hide_show_ms": timings, "series_requests": len(requests)}))
