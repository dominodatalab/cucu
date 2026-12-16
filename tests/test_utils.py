import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import pytest_check as check

from cucu import utils
from cucu.utils import get_top_level_rect_and_size


class FakeElement:
    def __init__(self, rect=None):
        self.rect = rect


class FakeBrowser:
    """
    models a driver switched into nested iframes: frame_stack holds the
    iframes entered (outermost first), and execute returns the rect of the
    element/iframe in the frame the browser is currently switched into
    """

    def __init__(self, frame_stack, viewport):
        self.frame_stack = list(frame_stack)
        self.viewport = viewport
        self.switch_calls = []
        self.scripts = []

    def execute(self, javascript, *args):
        self.scripts.append(javascript)
        if args:
            return dict(args[0].rect)
        return self.viewport

    def switch_to_parent_frame(self):
        self.frame_stack.pop()
        self.switch_calls.append("parent")

    def switch_to_frame(self, frame):
        self.frame_stack.append(frame)
        self.switch_calls.append(frame)


@pytest.mark.parametrize(
    "frame_rects, expected_x, expected_y",
    [
        pytest.param([], 10, 20, id="top-level-element"),
        pytest.param([(100, 200)], 110, 220, id="one-iframe"),
        pytest.param(
            [(100, 200), (5, 7)], 115, 227, id="nested-iframes-accumulate"
        ),
    ],
)
def test_get_top_level_rect_and_size_sums_iframe_offsets(
    frame_rects, expected_x, expected_y
):
    frames = [
        FakeElement({"x": x, "y": y, "width": 0, "height": 0})
        for x, y in frame_rects
    ]
    element = FakeElement({"x": 10, "y": 20, "width": 126, "height": 36})
    viewport = {"width": 1280, "height": 800}
    browser = FakeBrowser(frames, viewport)

    rect, size = get_top_level_rect_and_size(browser, element)

    check.equal(rect["x"], expected_x)
    check.equal(rect["y"], expected_y)
    check.equal((rect["width"], rect["height"]), (126, 36))
    check.equal(size, viewport)
    check.equal(
        browser.frame_stack, frames, msg="browser is back in the same frame"
    )
    check.is_false(
        any("frameElement" in script for script in browser.scripts),
        msg="no cross-frame JS (hangs chromedriver in VSCode webviews)",
    )


@pytest.mark.parametrize(
    "element, expects_frame_walk",
    [
        pytest.param(None, False, id="no-element-reads-current-frame-size"),
        pytest.param(
            FakeElement(), True, id="element-uses-top-level-geometry"
        ),
    ],
)
def test_take_screenshot_only_walks_frames_for_element(
    tmp_path, element, expects_frame_walk
):
    ctx = MagicMock()
    ctx.scenario_dir = str(tmp_path)
    ctx.step_index = 0
    ctx.current_step = SimpleNamespace(step_run_id="id")
    ctx.browser = MagicMock()
    ctx.browser.execute.return_value = {"width": 100, "height": 200}
    config = MagicMock()
    config.__getitem__.side_effect = {
        "__STEP_SCREENSHOT_COUNT": 0,
        "CUCU_MONITOR_PNG": None,
    }.__getitem__
    config.hide_secrets.side_effect = lambda text: text

    with (
        patch.object(utils, "CONFIG", config),
        patch.object(
            utils,
            "get_top_level_rect_and_size",
            return_value=(
                {"x": 1, "y": 2, "width": 10, "height": 20},
                {"width": 100, "height": 200},
            ),
        ) as walk,
    ):
        utils.take_screenshot(ctx, "step", element=element)

    assert walk.called is expects_frame_walk


@pytest.mark.parametrize(
    "rect, expected_ratios",
    [
        pytest.param(
            {"x": 100, "y": 50, "width": 200, "height": 100},
            {"top": 0.25, "left": 0.1, "height": 0.5, "width": 0.2},
            id="inside-viewport-unchanged",
        ),
        pytest.param(
            {"x": 100, "y": 150, "width": 200, "height": 500},
            {"top": 0.75, "left": 0.1, "height": 0.25, "width": 0.2},
            id="taller-than-viewport-clipped-at-bottom",
        ),
        pytest.param(
            {"x": 900, "y": 50, "width": 400, "height": 100},
            {"top": 0.25, "left": 0.9, "height": 0.5, "width": 0.1},
            id="wider-than-viewport-clipped-at-right",
        ),
        pytest.param(
            {"x": 100, "y": -100, "width": 200, "height": 300},
            {"top": 0.0, "left": 0.1, "height": 1.0, "width": 0.2},
            id="starts-above-viewport-clipped-at-top",
        ),
        pytest.param(
            {"x": -50, "y": 50, "width": 150, "height": 100},
            {"top": 0.25, "left": 0.0, "height": 0.5, "width": 0.1},
            id="starts-left-of-viewport-clipped-at-left",
        ),
        pytest.param(
            {"x": 100, "y": 300, "width": 200, "height": 100},
            None,
            id="fully-below-viewport-is-empty",
        ),
        pytest.param(
            {"x": 1100, "y": 50, "width": 200, "height": 100},
            None,
            id="fully-right-of-viewport-is-empty",
        ),
    ],
)
def test_take_screenshot_clips_highlight_to_viewport(
    tmp_path, rect, expected_ratios
):
    ctx = MagicMock()
    ctx.scenario_dir = str(tmp_path)
    ctx.step_index = 0
    ctx.current_step = SimpleNamespace(step_run_id="id")
    config = MagicMock()
    config.__getitem__.side_effect = {
        "__STEP_SCREENSHOT_COUNT": 0,
        "CUCU_MONITOR_PNG": None,
    }.__getitem__
    config.hide_secrets.side_effect = lambda text: text

    with (
        patch.object(utils, "CONFIG", config),
        patch.object(
            utils,
            "get_top_level_rect_and_size",
            return_value=(rect, {"width": 1000, "height": 200}),
        ),
    ):
        utils.take_screenshot(ctx, "step", element=FakeElement())

    highlight = ctx.current_step.screenshots[0]["highlight"]
    if expected_ratios is None:
        assert highlight == {}
        return
    check.almost_equal(highlight["top_ratio"], expected_ratios["top"])
    check.almost_equal(highlight["left_ratio"], expected_ratios["left"])
    check.almost_equal(highlight["height_ratio"], expected_ratios["height"])
    check.almost_equal(highlight["width_ratio"], expected_ratios["width"])


def _perf_entry(method, **params):
    message = {"message": {"method": method, "params": params}}
    return {"level": "INFO", "message": json.dumps(message)}


def _response_received(request_id, status, url="https://d.test/x", **headers):
    return _perf_entry(
        "Network.responseReceived",
        requestId=request_id,
        response={"url": url, "status": status, "headers": headers},
    )


def _extra_info(request_id, status, **headers):
    return _perf_entry(
        "Network.responseReceivedExtraInfo",
        requestId=request_id,
        statusCode=status,
        headers=headers,
    )


@pytest.mark.parametrize(
    "performance_logs, expected",
    [
        pytest.param([[]], [], id="empty"),
        pytest.param(
            [
                [
                    _response_received("1", 200),
                    _response_received("2", 404),
                    _perf_entry("Network.requestWillBeSent", requestId="3"),
                    _perf_entry("Page.frameNavigated"),
                ]
            ],
            [],
            id="only-non-5xx-and-other-events",
        ),
        pytest.param(
            [[_response_received("1", 502, Server="awselb/2.0")]],
            [
                {
                    "url": "https://d.test/x",
                    "status": 502,
                    "headers": {"Server": "awselb/2.0"},
                    "requestId": "1",
                }
            ],
            id="502-response-received",
        ),
        pytest.param(
            [
                [
                    _response_received("1", 502, Server="awselb/2.0"),
                    _extra_info(
                        "1", 502, server="nginx", **{"domino-server": "x"}
                    ),
                ]
            ],
            [
                {
                    "url": "https://d.test/x",
                    "status": 502,
                    "headers": {"server": "nginx", "domino-server": "x"},
                    "requestId": "1",
                }
            ],
            id="extra-info-headers-replace-response-headers-in-one-read",
        ),
        pytest.param(
            [[_extra_info("1", 503, server="nginx")]],
            [
                {
                    "url": None,
                    "status": 503,
                    "headers": {"server": "nginx"},
                    "requestId": "1",
                }
            ],
            id="extra-info-only",
        ),
        pytest.param(
            [
                [
                    _perf_entry(
                        "Network.responseReceivedEarlyHints",
                        requestId="1",
                        headers={"Link": "</a.css>; rel=preload"},
                    ),
                    _perf_entry(
                        "Network.responseReceivedExtraInfo",
                        requestId="2",
                        headers={},
                    ),
                ]
            ],
            [],
            id="early-hints-and-extra-info-without-status-are-ignored",
        ),
        pytest.param(
            [
                [
                    _response_received("1", 500, url="https://d.test/a"),
                    _response_received("2", 504, url="https://d.test/b"),
                ]
            ],
            [
                {
                    "url": "https://d.test/a",
                    "status": 500,
                    "headers": {},
                    "requestId": "1",
                },
                {
                    "url": "https://d.test/b",
                    "status": 504,
                    "headers": {},
                    "requestId": "2",
                },
            ],
            id="multiple-5xx",
        ),
        pytest.param(
            [
                [_response_received("1", 502, Server="awselb/2.0")],
                [_extra_info("1", 502, server="nginx")],
            ],
            [
                {
                    "url": "https://d.test/x",
                    "status": 502,
                    "headers": {"Server": "awselb/2.0"},
                    "requestId": "1",
                },
                {
                    "requestId": "1",
                    "status": 502,
                    "update": True,
                    "headers": {"server": "nginx"},
                },
            ],
            id="extra-info-in-a-later-read-adds-an-update-record",
        ),
        pytest.param(
            [
                [_extra_info("1", 502, server="nginx")],
                [_response_received("1", 502, Server="awselb/2.0")],
            ],
            [
                {
                    "url": None,
                    "status": 502,
                    "headers": {"server": "nginx"},
                    "requestId": "1",
                },
                {
                    "requestId": "1",
                    "status": 502,
                    "update": True,
                    "url": "https://d.test/x",
                },
            ],
            id="response-received-in-a-later-read-adds-the-url-only",
        ),
        pytest.param(
            [
                [
                    _response_received("1", 502, Server="awselb/2.0"),
                    _extra_info("1", 502, server="nginx"),
                ],
                [_extra_info("1", 502, server="nginx")],
            ],
            [
                {
                    "url": "https://d.test/x",
                    "status": 502,
                    "headers": {"server": "nginx"},
                    "requestId": "1",
                }
            ],
            id="repeated-event-for-a-written-request-writes-nothing",
        ),
    ],
)
def test_extract_5xx_responses(performance_logs, expected):
    written = {}
    records = []
    for performance_log in performance_logs:
        records += utils.extract_5xx_responses(performance_log, written)

    assert records == expected


@pytest.mark.parametrize(
    "files, expected",
    [
        ({"cpu.max": "200000 100000\n"}, 2.0),
        ({"cpu.max": "150000 100000\n"}, 1.5),
        ({"cpu.max": "max 100000\n"}, None),
        (
            {
                "cpu/cpu.cfs_quota_us": "400000\n",
                "cpu/cpu.cfs_period_us": "100000\n",
            },
            4.0,
        ),
        ({"cpu/cpu.cfs_quota_us": "-1\n"}, None),
        ({}, None),
    ],
)
def test_cgroup_cpu_limit(tmp_path, monkeypatch, files, expected):
    for name, content in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(content)
    monkeypatch.setattr(utils, "CGROUP_ROOT", tmp_path)

    check.equal(utils._cgroup_cpu_limit(), expected)


@pytest.mark.parametrize(
    "limit, expected", [(None, 16), (4.0, 4), (2.5, 2), (0.5, 1), (32.0, 16)]
)
def test_available_cpus_respects_cgroup_limit(monkeypatch, limit, expected):
    monkeypatch.setattr(
        utils.os, "sched_getaffinity", lambda pid: range(16), raising=False
    )
    monkeypatch.setattr(utils, "_cgroup_cpu_limit", lambda: limit)

    check.equal(utils.available_cpus(), expected)
