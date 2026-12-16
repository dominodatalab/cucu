import io
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from cucu import init_global_hook_variables

# environment.py registers page checks at import time
init_global_hook_variables()

from cucu.environment import write_5xx_responses  # noqa: E402


def _response_received(request_id, status):
    message = {
        "message": {
            "method": "Network.responseReceived",
            "params": {
                "requestId": request_id,
                "response": {
                    "url": "https://d.test/x",
                    "status": status,
                    "headers": {"Server": "awselb/2.0"},
                },
            },
        }
    }
    return {"level": "INFO", "message": json.dumps(message)}


@pytest.mark.parametrize(
    "capture_enabled, get_log, expected_lines",
    [
        pytest.param(False, MagicMock(), [], id="capture-disabled"),
        pytest.param(
            True,
            MagicMock(return_value=[_response_received("1", 502)]),
            [
                {
                    "step": "I do a thing",
                    "url": "https://d.test/x",
                    "status": 502,
                    "headers": {"Server": "awselb/2.0"},
                    "requestId": "1",
                }
            ],
            id="writes-5xx-with-the-step-name",
        ),
        pytest.param(
            True,
            MagicMock(return_value=[_response_received("1", 200)]),
            [],
            id="nothing-written-without-5xx",
        ),
        pytest.param(
            True,
            MagicMock(side_effect=KeyError("value")),
            [],
            id="read-errors-never-fail-the-scenario",
        ),
    ],
)
def test_write_5xx_responses(capture_enabled, get_log, expected_lines):
    log_file = io.StringIO()
    ctx = SimpleNamespace(
        browser_5xx_log_file=log_file if capture_enabled else None,
        browser_5xx_written={},
    )
    browser = SimpleNamespace(get_log=get_log)

    write_5xx_responses(ctx, browser, "I do a thing")

    lines = [json.loads(line) for line in log_file.getvalue().splitlines()]
    assert lines == expected_lines
    if capture_enabled:
        get_log.assert_called_once_with("performance")
    else:
        get_log.assert_not_called()
