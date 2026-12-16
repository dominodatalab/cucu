"""
various cucu utilities can be placed here and then exposed publicly through
the src/cucu/__init__.py
"""

import hashlib
import json
import logging
import math
import os
import pkgutil
import re
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

import humanize
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By
from tabulate import DataRow, TableFormat, tabulate
from tenacity import (
    after_log,
    before_log,
    before_sleep_log,
    retry_if_not_exception_type,
    stop_after_delay,
    wait_fixed,
)
from tenacity import retry as retrying

from cucu import logger
from cucu.ansi_parser import ansi_to_html
from cucu.browser.core import Browser
from cucu.config import CONFIG

GHERKIN_TABLEFORMAT = TableFormat(
    lineabove=None,
    linebelowheader=None,
    linebetweenrows=None,
    linebelow=None,
    headerrow=DataRow("|", "|", "|"),
    datarow=DataRow("|", "|", "|"),
    padding=1,
    with_header_hide=["lineabove"],
)


class StopRetryException(Exception):
    pass


def generate_short_id(seed=None, length=12):
    """
    Generate a short character ID based on seed (defaults to current performance counter).
    """
    if seed is None:
        seed = time.perf_counter()

    return hashlib.sha256(str(seed).encode("utf-8")).hexdigest()[:length]


def format_gherkin_table(table, headings=[], prefix=""):
    formatted = tabulate(table, headings, tablefmt=GHERKIN_TABLEFORMAT)
    if prefix == "":
        return formatted

    return prefix + formatted.replace("\n", f"\n{prefix}")


#
# code below adapted from:
# https://github.com/behave/behave/blob/994dbfe30e2a372182ea613333e06f069ab97d4b/behave/runner.py#L385
# so we can have the sub steps printed in the console logs
#
def run_steps(ctx, steps_text):
    """
    run sub steps within an existing step definition but also log their output
    so that its easy to see what is happening.
    """

    # -- PREPARE: Save original ctx data for current step.
    # Needed if step definition that called this method uses .table/.text
    original_table = getattr(ctx, "table", None)
    original_text = getattr(ctx, "text", None)

    # first time a given step calls substeps we want to move the step_index
    # so it starts the followings steps the right point.
    if not ctx.current_step.has_substeps:
        ctx.step_index += 1

    ctx.current_step.has_substeps = True

    # push this step as an "honorary" section for the duration of its
    # substeps, so they (and any real heading among them) nest correctly
    # under it instead of whatever section was open outside it
    section_stack_mark = len(ctx.section_step_stack)
    enclosing_level = (
        ctx.section_step_stack[-1].section_level
        if ctx.section_step_stack
        else 1  # implicit scenario/feature title level
    )
    ctx.current_step.section_level = enclosing_level + 1
    ctx.current_step.is_honorary_section = True
    ctx.section_step_stack.append(ctx.current_step)

    ctx.feature.parser.variant = "steps"
    steps = ctx.feature.parser.parse_steps(steps_text)

    current_step = ctx.current_step
    current_step_start_at = current_step.start_at

    # XXX: I want to get back to this and find a slightly better way to handle
    #      these substeps without mucking around with so much state in behave
    #      but for now this works correctly and existing tests work as expected.
    try:
        with ctx._use_with_behave_mode():
            for step in steps:
                for formatter in ctx._runner.formatters:
                    step.is_substep = True
                    formatter.insert_step(step, index=ctx.step_index)

                passed = step.run(ctx._runner, quiet=False, capture=False)

                if not passed:
                    if "StopRetryException" in step.error_message:
                        raise StopRetryException(step.error_message)
                    else:
                        raise AssertionError(step.error_message)

            # -- FINALLY: Restore original ctx data for current step.
            ctx.table = original_table
            ctx.text = original_text
    finally:
        ctx.current_step = current_step
        ctx.current_step.start_at = current_step_start_at
        # discard the honorary section and anything (e.g. a real heading)
        # pushed during the nested run, so scope doesn't leak past this call
        del ctx.section_step_stack[section_stack_mark:]

    return True


def retry(func, wait_up_to_s=None, retry_after_s=None):
    """
    utility retry function that can retry the provided `func` for the maximum
    amount of seconds specified by `wait_up_to_s` and wait the number of seconds
    specified in `retry_after_s`
    """
    if wait_up_to_s is None:
        wait_up_to_s = float(CONFIG["CUCU_STEP_WAIT_TIMEOUT_S"])

    if retry_after_s is None:
        retry_after_s = float(CONFIG["CUCU_STEP_RETRY_AFTER_S"])

    @retrying(
        stop=stop_after_delay(wait_up_to_s),
        wait=wait_fixed(retry_after_s),
        retry=retry_if_not_exception_type(StopRetryException),
        before=before_log(logger, logging.DEBUG),
        after=after_log(logger, logging.DEBUG),
        before_sleep=before_sleep_log(logger, logging.DEBUG),
        reraise=True,
    )
    def new_decorator(*args, **kwargs):
        ctx = CONFIG["__CUCU_CTX"]

        for hook in CONFIG["__CUCU_BEFORE_RETRY_HOOKS"]:
            hook(ctx)

        return func(*args, **kwargs)

    return new_decorator


def load_jquery_lib():
    """
    load jquery library
    """
    jquery_lib = pkgutil.get_data(
        "cucu", "external/jquery/jquery-3.5.1.min.js"
    )
    return jquery_lib.decode("utf8")


def text_in_current_frame(browser: Browser) -> str:
    """
    Utility to get all the visible text of the current frame.

    Args:
        browser (Browser): the browser session switched to the desired frame
    """
    script = "return window.jqCucu && jqCucu.fn.jquery;"
    jquery_version = browser.execute(script)
    if not jquery_version:
        browser.execute(load_jquery_lib())
        browser.execute("window.jqCucu = jQuery.noConflict(true);")
    text = browser.execute(
        'return jqCucu("body").children(":visible").text();'
    )
    return text


def ellipsize_filename(raw_filename):
    max_filename = 100
    new_raw_filename = normalize_filename(raw_filename)
    if len(new_raw_filename) < max_filename:
        return new_raw_filename

    ellipsis = "..."
    # save the last chars, as the ending is often important
    end_count = 40
    front_count = max_filename - (len(ellipsis) + end_count)
    ellipsized_filename = (
        new_raw_filename[:front_count]
        + ellipsis
        + new_raw_filename[-1 * end_count :]
    )
    return ellipsized_filename


def normalize_filename(raw_filename):
    normalized_filename = (
        raw_filename.replace('"', "")
        .replace("{", "")
        .replace("}", "")
        .replace("#", "")
        .replace("&", "")
    )
    return normalized_filename


def get_step_image_dir(step_index, step_name):
    """
    generate .png image file name that meets these criteria:
     - hides secrets
     - escaped
     - filename does not exceed 255 chars (OS limitation)
     - uniqueness comes from step number
    """
    escaped_step_name = CONFIG.hide_secrets(step_name).replace("/", "_")
    unabridged_dirname = f"{step_index:0>4} - {escaped_step_name}"
    dirname = ellipsize_filename(unabridged_dirname)

    return dirname


def take_saw_element_screenshot(ctx, thing, name, index, element=None):
    observed = "saw" if element else "did not see"
    prefix = "" if index == 0 else f"{humanize.ordinal(index + 1)} "

    take_screenshot(
        ctx,
        ctx.current_step.name,
        label=f'{observed} {prefix}{thing} "{name}"',
        element=element,
    )


VIEWPORT_SIZE_SCRIPT = (
    "return { width: window.innerWidth, height: window.innerHeight };"
)


def get_top_level_rect_and_size(browser, element):
    """
    return the element's bounding rect (x, y, width, height) relative to the
    top-level document and the top-level viewport size (width, height), not
    those of whatever iframe the browser is currently switched into.

    The offsets are summed by switching up through browser.frame_stack with
    WebDriver instead of walking window.parent/frameElement in JavaScript,
    since that script hangs chromedriver inside nested VSCode/code-server
    webviews (QE-19984). The browser is switched back into the same frame
    before returning.
    """
    rect_script = """
        const rect = arguments[0].getBoundingClientRect();
        return {x: rect.left, y: rect.top, width: rect.width, height: rect.height};
    """
    rect = browser.execute(rect_script, element)
    frames = list(browser.frame_stack)
    for frame in reversed(frames):
        browser.switch_to_parent_frame()
        frame_rect = browser.execute(rect_script, frame)
        rect["x"] += frame_rect["x"]
        rect["y"] += frame_rect["y"]

    size = browser.execute(VIEWPORT_SIZE_SCRIPT)

    for frame in frames:
        browser.switch_to_frame(frame)

    return rect, size


def take_screenshot(ctx, step_name, label="", element=None):
    step = ctx.current_step
    if not hasattr(step, "screenshots"):
        step.screenshots = []

    screenshot_dir = os.path.join(
        ctx.scenario_dir, get_step_image_dir(ctx.step_index, step_name)
    )
    if not os.path.exists(screenshot_dir):
        os.mkdir(screenshot_dir)

    if len(label) > 0:
        label = CONFIG.hide_secrets(label).replace("/", "_")

    filename = f"{CONFIG['__STEP_SCREENSHOT_COUNT']:0>4} - {label}.png"
    filename = ellipsize_filename(filename)
    filepath = os.path.join(screenshot_dir, filename)

    ctx.browser.screenshot(filepath)

    # driver.get_window_size returns the size of the window the OS draws for
    # the browser, not the window the browser uses to display the DOM. If we
    # go through JavaScript, we ignore the height of the address bar and
    # such. When highlighting an element the browser may be switched into an
    # iframe, so the top-level size and rect are computed together.
    location = {
        "x": None,
        "y": None,
        "height": None,
        "width": None,
    }
    highlight = {}
    if element:
        top_level_rect, size = get_top_level_rect_and_size(
            ctx.browser, element
        )
        location.update(top_level_rect)
        # Clip the element's rect to the screenshot so the highlight never
        # extends past the image (tall elements, or ones partly scrolled out).
        left = min(max(location["x"], 0), size["width"])
        top = min(max(location["y"], 0), size["height"])
        right = min(location["x"] + location["width"], size["width"])
        bottom = min(location["y"] + location["height"], size["height"])
        if right > left and bottom > top:
            highlight = {
                "height_ratio": (bottom - top) / size["height"],
                "width_ratio": (right - left) / size["width"],
                "top_ratio": top / size["height"],
                "left_ratio": left / size["width"],
            }
    else:
        size = ctx.browser.execute(VIEWPORT_SIZE_SCRIPT)

    filename = os.path.split(filepath)[-1]
    if not getattr(step, "step_image_dir", None):
        step.step_image_dir = get_step_image_dir(ctx.step_index, step_name)

    screenshot_index = len(step.screenshots) + 1
    id = f"step-img-{step.step_run_id}-{screenshot_index:0>4}"

    src = Path(step.step_image_dir) / filename
    screenshot = {
        "step_name": step_name,
        "label": label or step_name,
        "location": location,
        "filepath": filepath,
        "size": size,
        "highlight": highlight,
        "index": screenshot_index,
        "html_src": str(src),
        "html_id": id,
    }
    step.screenshots.append(screenshot)

    if CONFIG["CUCU_MONITOR_PNG"]:
        shutil.copyfile(filepath, CONFIG["CUCU_MONITOR_PNG"])

    CONFIG["__STEP_SCREENSHOT_COUNT"] += 1


def find_n_click_input_parent_label(ctx, input_element):
    """
    Clicks the nearest parent <label> of an input elemnt (if input is visually hidden or size is zero).
    """
    try:
        # Find the closest ancestor <label> element
        label = input_element.find_element(By.XPATH, "ancestor::label[1]")

        if label and label.is_displayed():
            ctx.browser.click(label)
            logger.debug("Successfully clicked the parent label.")
        else:
            logger.warning("Parent label is not displayed or not found.")

    except Exception as e:
        logger.error(
            f"Click on parent label failed (possibly missing label ancestor): {e}"
        )


def is_element_size_zero(element):
    size = element.size
    return size["width"] == 0 and size["height"] == 0


class TeeStream:
    """
    A stream that writes to both a file stream and captures content in an internal buffer.
    Provides file-like accessors to read the captured content.
    """

    def __init__(self, file_stream):
        self.file_stream = file_stream
        self.string_buffer = []

    def write(self, data):
        self.file_stream.write(data)
        self.string_buffer.append(data)

    def flush(self):
        self.file_stream.flush()

    def getvalue(self):
        return "".join(self.string_buffer)

    def read(self):
        return self.getvalue()

    def clear(self):
        """Clear the internal buffer."""
        self.string_buffer = []

    @property
    def encoding(self):
        return self.file_stream.encoding


def get_iso_timestamp_with_ms():
    """
    Get the current time as an ISO 8601 formatted string with milliseconds precision.
    """
    return datetime.now().isoformat()[:-3]


def parse_iso_timestamp(iso_timestamp: (str | None)) -> datetime | None:
    """
    Parse an ISO 8601 formatted string with milliseconds precision into a datetime object.
    Returns None if the input is None.
    """
    if iso_timestamp is None:
        return None

    return datetime.fromisoformat(iso_timestamp)


def get_feature_name(filename):
    filepath = Path(filename)
    if ":" in filepath.name:
        filepath = filepath.parent / filepath.name.split(":")[0]

    text = filepath.read_text(encoding="utf8")
    lines = text.split("\n")
    for line in lines:
        if "Feature:" in line:
            feature_name = line.replace("Feature:", "").strip()
            return feature_name


def behave_filepath_to_cucu_logpath(filepath: Path, results: Path) -> Path:
    if ":" in filepath.name:
        filepath = filepath.parent / filepath.name.split(":")[0]

    if filepath.is_dir():
        log_filepath = results / "run.console.log"
    else:
        log_filepath = results / f"{get_feature_name(filepath)}.console.log"

    return log_filepath


def build_debug_output(raw: str) -> list[str]:
    ANSI_CURSOR_RE = re.compile(r"\x1b\[[0-9;]*[ABCD]")
    MULTI_NL_RE = re.compile(r"\n{3,}")

    # normalize newlines
    text = raw.replace("\r\n", "\n").replace("\r", "\n")

    # remove cursor movement junk
    text = ANSI_CURSOR_RE.sub("", text)

    # collapse insane blank lines
    text = MULTI_NL_RE.sub("\n\n", text)

    lines = []
    for line in text.split("\n"):
        # keep empty lines (spacing matters)
        if not line:
            lines.append("<br>")
            continue

        html = ansi_to_html(line)
        lines.append(html + "<br>")

    return lines


class SeleniumKeepAlive:
    """
    Manages keep-alive for Selenium sessions during long-running hooks.

    This prevents the Selenium session from timing out while API calls
    are being made in after_scenario hooks by periodically pinging the
    browser with lightweight commands.

    Example usage:
        # Start keep-alive
        keep_alive = SeleniumKeepAlive(browser, interval=30)
        keep_alive.start()

        # Do long-running operations...

        # Stop keep-alive
        keep_alive.stop()
    """

    def __init__(self, browser, interval):
        """
        Initialize the keep-alive manager.

        Args:
            browser: The selenium browser/driver instance
            interval: How often to ping the session (in seconds). Default is 30.
        """
        self.browser = browser
        self.interval = interval
        self.active = False
        self.thread = None

    def start(self):
        """
        Start the keep-alive background thread.
        This creates and starts a daemon thread that will periodically
        ping the Selenium session to prevent timeouts.
        """

        if not self.active and self.browser:
            self.active = True
            self.start_time = time.time()
            self.max_duration = int(
                CONFIG["CUCU_SELENIUM_KEEP_ALIVE_MAX_DURATION_S"]
            )
            self.thread = threading.Thread(
                target=self._keep_alive_loop, daemon=True
            )
            self.thread.start()
            logger.debug(
                f"Selenium keep-alive started (ping interval: {self.interval}s)"
            )

    def stop(self):
        """
        Stop the keep-alive background thread.
        This signals the thread to stop and waits up to 5 seconds for it to terminate.
        """
        if self.active:
            self.active = False
            if self.thread:
                self.thread.join(timeout=5)
            logger.debug("Selenium keep-alive stopped")

    def _keep_alive_loop(self):
        """
        Background thread that periodically pings Selenium to keep the session alive.

        This runs a lightweight command to prevent timeouts.
        The thread will automatically stop if the session is closed or an error occurs.
        """

        while self.active:
            if time.time() - self.start_time > self.max_duration:
                logger.warning("Keep-alive max duration reached, stopping")
                self.active = False
                break
            try:
                if self.browser:
                    # Execute a lightweight command to keep session alive
                    _ = self.browser.execute("return 1")
                    logger.debug("Keep-alive ping sent to Selenium session")
            except WebDriverException as e:
                # Session is already closed, stop the thread
                logger.warning(
                    f"Selenium session closed, stopping keep-alive: {e}"
                )
                self.active = False
                break
            except Exception as e:
                # Log but continue - don't let errors stop the keep-alive
                logger.warning(f"Keep-alive ping failed (continuing): {e}")

            # Wait before next ping
            time.sleep(self.interval)


def extract_5xx_responses(performance_log, written=None):
    """
    extract the HTTP responses with status >= 500 from the entries returned by
    selenium's "performance" log

    Network.responseReceived carries the url, status and headers.
    Network.responseReceivedExtraInfo (matched by requestId) carries the raw
    headers as received on the wire and replaces the former's headers, which
    can be incomplete.

    The two events of one request can be read in different calls, since the
    performance log is cleared by every read. Pass the same `written` dict to
    every call of a scenario so a request is written once, and an event that
    arrives later only produces a short {"requestId", "status", "update"} record
    with what the first record was missing (the "url" or the raw "headers").

    Returns:
        a list of {"url", "status", "headers", "requestId"} dicts, followed by
        any update records
    """
    written = {} if written is None else written
    batch = {}
    for entry in performance_log:
        # most entries are not responses, skip them before parsing the JSON
        if "Network.responseReceived" not in entry["message"]:
            continue

        event = json.loads(entry["message"])["message"]
        method = event["method"]
        params = event["params"]
        request_id = params["requestId"]

        if method == "Network.responseReceived":
            response = params["response"]
            status = response["status"]
            url = response["url"]
            headers = response["headers"]
        elif method == "Network.responseReceivedExtraInfo":
            status = params.get("statusCode", 0)
            url = None
            headers = params["headers"]
        else:
            # e.g. Network.responseReceivedEarlyHints
            continue

        if status < 500:
            continue

        known = batch.setdefault(
            request_id,
            {"url": url, "status": status, "headers": headers, "raw": False},
        )
        known["url"] = known["url"] or url
        if method == "Network.responseReceivedExtraInfo":
            known["headers"] = headers
            known["raw"] = True

    records = []
    for request_id, response in batch.items():
        previous = written.get(request_id)
        if previous is None:
            written[request_id] = {
                "url": response["url"],
                "raw": response["raw"],
            }
            records.append(
                {
                    "url": response["url"],
                    "status": response["status"],
                    "headers": response["headers"],
                    "requestId": request_id,
                }
            )
            continue

        update = {}
        if response["url"] and not previous["url"]:
            update["url"] = previous["url"] = response["url"]
        if response["raw"] and not previous["raw"]:
            update["headers"] = response["headers"]
            previous["raw"] = True
        if update:
            records.append(
                {
                    "requestId": request_id,
                    "status": response["status"],
                    "update": True,
                    **update,
                }
            )

    return records


CGROUP_ROOT = Path("/sys/fs/cgroup")


def _cgroup_cpu_limit():
    """CPU limit from the container's cgroup quota, or None when unlimited."""
    cpu_max = CGROUP_ROOT / "cpu.max"  # cgroup v2: "<quota|max> <period>"
    if cpu_max.exists():
        quota, period = cpu_max.read_text().split()
        if quota == "max":
            return None
        return int(quota) / int(period)

    quota_file = CGROUP_ROOT / "cpu" / "cpu.cfs_quota_us"  # cgroup v1
    if quota_file.exists():
        quota = int(quota_file.read_text())
        if quota <= 0:
            return None
        period = int((CGROUP_ROOT / "cpu" / "cpu.cfs_period_us").read_text())
        return quota / period

    return None


def available_cpus():
    """CPUs this process can actually use: the host's cores narrowed by CPU
    affinity and by a container's cgroup CPU quota, which os.cpu_count()
    ignores (it reports every host core inside a CI container)."""
    if hasattr(os, "sched_getaffinity"):
        cpus = len(os.sched_getaffinity(0))
    else:
        cpus = os.cpu_count() or 1

    limit = _cgroup_cpu_limit()
    if limit:
        cpus = min(cpus, math.floor(limit))

    return max(1, cpus)
