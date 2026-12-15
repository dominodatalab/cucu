import json
import sys
import traceback
from contextlib import contextmanager
from functools import partial
from pathlib import Path

import yaml
from behave.model import Status
from mpire.exception import InterruptWorker

from cucu import config, init_scenario_hook_variables, logger
from cucu.config import CONFIG
from cucu.page_checks import init_page_checks
from cucu.utils import (
    SeleniumKeepAlive,
    StopRetryException,
    TeeStream,
    build_debug_output,
    ellipsize_filename,
    extract_5xx_responses,
    get_iso_timestamp_with_ms,
    parse_iso_timestamp,
    take_screenshot,
)

CONFIG.define(
    "SCENARIO_RESULTS_DIR",
    "the results directory for the currently executing scenario",
    default=None,
)
CONFIG.define(
    "SCENARIO_DOWNLOADS_DIR",
    "the browser downloads directory for the currently executing scenario",
    default=None,
)


init_page_checks()


def check_browser_initialized(ctx):
    """
    check browser session initialized otherwise throw an exception indicating
    such to be used consistently by all steps in this module.
    """

    if ctx.browser is None:
        raise RuntimeError("browser not currently open")


def before_all(ctx):
    CONFIG["__CUCU_CTX"] = ctx
    ctx.check_browser_initialized = partial(check_browser_initialized, ctx)
    ctx.worker_custom_data = {}

    CONFIG.snapshot("before_all")

    for hook in CONFIG["__CUCU_BEFORE_ALL_HOOKS"]:
        hook(ctx)


def after_all(ctx):
    # run the after all hooks; wrap each so a raising hook never skips cleanup
    hook_errored = False
    for hook in CONFIG["__CUCU_AFTER_ALL_HOOKS"]:
        result = _run_hook(ctx, hook)
        if result["status"] in ("error", "terminated"):
            hook_errored = True

    # signal the run as aborted (same mechanism as runtime timeout) so a hook
    # error at the run tier surfaces as a failure rather than being swallowed
    if hook_errored:
        ctx._runner.aborted = True

    CONFIG.restore(with_pop=True)


def before_feature(ctx, feature):
    if config.CONFIG["CUCU_RESULTS_DIR"] is not None:
        results_dir = Path(config.CONFIG["CUCU_RESULTS_DIR"])
        ctx.feature_dir = results_dir / ellipsize_filename(feature.name)


def after_feature(ctx, feature):
    pass


def before_scenario(ctx, scenario):
    # we want every scenario to start with the exact same reinitialized config
    # values and not bleed values between scenario runs
    CONFIG.restore()

    # save values from rundb.py formatter
    CONFIG["FEATURE_RUN_ID"] = scenario.feature.feature_run_id
    CONFIG["SCENARIO_RUN_ID"] = scenario.scenario_run_id

    # we should load any cucurc.yml files in the path to the feature file
    # we are about to run so that the config values set for this feature are
    # correctly loaded.
    CONFIG.load_cucurc_files(ctx.feature.filename)

    init_scenario_hook_variables()

    ctx.scenario = scenario
    ctx.scenario.terminated = False
    ctx.step_index = 0
    ctx.browsers = []
    ctx.browser = None
    ctx.section_step_stack = []

    # reset the step timer dictionary
    ctx.step_timers = {}
    scenario.start_at = get_iso_timestamp_with_ms()

    if config.CONFIG["CUCU_RESULTS_DIR"] is not None:
        ctx.scenario_dir = ctx.feature_dir / ellipsize_filename(scenario.name)
        CONFIG["SCENARIO_RESULTS_DIR"] = ctx.scenario_dir
        ctx.scenario_dir.mkdir(parents=True, exist_ok=True)

        ctx.scenario_downloads_dir = ctx.scenario_dir / "downloads"
        CONFIG["SCENARIO_DOWNLOADS_DIR"] = ctx.scenario_downloads_dir
        ctx.scenario_downloads_dir.mkdir(parents=True, exist_ok=True)

        ctx.scenario_logs_dir = ctx.scenario_dir / "logs"
        CONFIG["SCENARIO_LOGS_DIR"] = ctx.scenario_logs_dir
        ctx.scenario_logs_dir.mkdir(parents=True, exist_ok=True)

        cucu_debug_log_path = ctx.scenario_logs_dir / "cucu.debug.console.log"
        ctx.scenario_debug_log_file = open(
            cucu_debug_log_path, "w", encoding=sys.stdout.encoding
        )
        ctx.scenario_debug_log_tee = TeeStream(ctx.scenario_debug_log_file)

        # redirect stdout, stderr and setup a logger at debug level to fill
        # the scenario cucu.debug.log file which makes it possible to have
        # debug logging for every single scenario run without polluting the
        # console logs at runtime.
        sys.stdout.set_other_stream(ctx.scenario_debug_log_tee)
        sys.stderr.set_other_stream(ctx.scenario_debug_log_tee)
        logger.init_debug_logger(ctx.scenario_debug_log_tee)

        # capture browser logs using TeeStream since each call clears the log
        ctx.browser_log_file = open(
            ctx.scenario_logs_dir / "browser_console.log.txt",
            "w",
            encoding="utf-8",
        )
        ctx.browser_log_tee = TeeStream(ctx.browser_log_file)

        # 5xx responses seen by the browser, see CUCU_BROWSER_5XX_CAPTURE
        ctx.browser_5xx_log_file = None
        ctx.browser_5xx_written = {}
        if CONFIG.true("CUCU_BROWSER_5XX_CAPTURE"):
            if CONFIG["CUCU_BROWSER"].startswith("chrome"):
                ctx.browser_5xx_log_file = open(
                    ctx.scenario_logs_dir / "browser_5xx_responses.log.txt",
                    "w",
                    encoding="utf-8",
                )
            else:
                # no file, so a missing log is not mistaken for "no 5xx seen"
                logger.warning(
                    "CUCU_BROWSER_5XX_CAPTURE is only supported on chrome, "
                    f"ignoring it for {CONFIG['CUCU_BROWSER']}"
                )

    # run before all scenario hooks
    scenario.before_hook_results = []
    for hook in CONFIG["__CUCU_BEFORE_SCENARIO_HOOKS"]:
        hook_result = _run_hook(ctx, hook)
        if hook_result["status"] == "error":
            ctx.scenario.mark_skipped()
            # Set 'hook_failed' status to 'True' so that the test gets marked
            # as 'error', even though no steps ran
            ctx.scenario.hook_failed = True
        elif hook_result["status"] == "terminated":
            ctx.scenario.mark_skipped()
            ctx.scenario.terminated = True
            scenario.before_hook_results.append(hook_result)
            # Break here: setup failed catastrophically via timeout.
            # Contrast to after_scenario: cleanup must complete despite
            # termination to release resources (browser quit, etc).
            break
        scenario.before_hook_results.append(hook_result)


def _run_hook(ctx, hook):
    sys.stdout.captured()
    sys.stderr.captured()
    hook_result = {
        "name": hook.__name__,
        "status": "passed",
        "stdout": [],
        "stderr": [],
        "error_message": [],
        "start_at": get_iso_timestamp_with_ms(),
        "end_at": None,
    }
    try:
        hook(ctx)
        logger.debug(f"HOOK {hook.__name__}: passed ✅")
    except InterruptWorker:
        hook_result["status"] = "terminated"
    except Exception as e:
        error_message = (
            f"HOOK-ERROR in {hook.__name__}: {e.__class__.__name__}: {e}\n"
        )
        error_message += traceback.format_exc()
        logger.error(error_message)
        hook_result["status"] = "error"
        hook_result["error_message"] = error_message.splitlines()
    finally:
        hook_result["stdout"] = sys.stdout.captured()
        hook_result["stderr"] = sys.stderr.captured()
        hook_result["end_at"] = get_iso_timestamp_with_ms()
    return hook_result


def _run_and_append_hook_result(ctx, scenario, hook):
    """Run a hook and handle status propagation to scenario flags.

    Sets scenario.hook_failed on error and scenario.terminated on timeout,
    then appends the result for auditing. Used by system hooks (browser mgmt,
    logging) in after_scenario that must handle both error and timeout cases.
    """
    hook_result = _run_hook(ctx, hook)
    if hook_result["status"] == "error":
        scenario.hook_failed = True
    elif hook_result["status"] == "terminated":
        scenario.terminated = True
    scenario.after_hook_results.append(hook_result)


def after_scenario(ctx, scenario):
    scenario.after_hook_results = []

    # Start Selenium keep-alive to prevent browser timeout during long after-scenario hooks
    _run_and_append_hook_result(ctx, scenario, start_selenium_keep_alive)

    for timer_name in ctx.step_timers:
        logger.warning(f'timer "{timer_name}" was never stopped/recorded')

    browser_info = {"has_browser": False}

    if len(ctx.browsers) != 0:
        try:
            tab_info = ctx.browser.get_tab_info()
            all_tabs = ctx.browser.get_all_tabs_info()
            browser_info = {
                "has_browser": True,
                "current_tab_index": tab_info["index"],
                "all_tabs": all_tabs,
                "browser_type": ctx.browser.driver.name,
                "session_id": ctx.browser.get_session_id(),
            }
        except Exception as e:
            logger.error(f"Error getting browser info: {e}")
    scenario.browser_info = browser_info

    _run_and_append_hook_result(ctx, scenario, download_mht_data)

    # run after all scenario hooks in 'lifo' order.
    for hook in CONFIG["__CUCU_AFTER_SCENARIO_HOOKS"][::-1]:
        _run_and_append_hook_result(ctx, scenario, hook)

    # run after this scenario hooks in 'lifo' order.
    for hook in CONFIG["__CUCU_AFTER_THIS_SCENARIO_HOOKS"][::-1]:
        _run_and_append_hook_result(ctx, scenario, hook)

    CONFIG["__CUCU_AFTER_THIS_SCENARIO_HOOKS"] = []

    # Stop keep-alive before cleaning up browsers
    _run_and_append_hook_result(ctx, scenario, stop_selenium_keep_alive)

    if CONFIG.true("CUCU_KEEP_BROWSER_ALIVE"):
        logger.debug("keeping browser alive between sessions")
    elif len(ctx.browsers) != 0:
        logger.debug("quitting browser between sessions")
        _run_and_append_hook_result(ctx, scenario, cleanup_browsers)

    cucu_config_path = ctx.scenario_logs_dir / "cucu.config.yaml.txt"
    with open(cucu_config_path, "w") as config_file:
        config_file.write(CONFIG.to_yaml_without_secrets())

    scenario.cucu_config_json = yaml.safe_load(
        CONFIG.to_yaml_without_secrets()
    )

    scenario.end_at = get_iso_timestamp_with_ms()

    # step-failure wins over a hook error or termination: if a step actually
    # failed, the scenario already has its own failure signal, so don't let an
    # after-hook error or termination reclassify it.
    if any(
        step.status.is_failure() or step.status.is_error()
        for step in scenario.all_steps
    ):
        if scenario.hook_failed:
            scenario.hook_failed = False
        if scenario.terminated:
            scenario.terminated = False


def download_mht_data(ctx):
    if not ctx.browsers:
        logger.debug("No browsers - skipping MHT webpage snapshot")
    elif config.CONFIG["CUCU_BROWSER"].lower() != "chrome":
        logger.debug("Browser not Chrome - skipping MHT webpage snapshot")
    else:
        for index, browser in enumerate(ctx.browsers):
            mht_filename = (
                f"browser{index if len(ctx.browsers) > 1 else ''}_snapshot.mht"
            )
            mht_pathname = CONFIG["SCENARIO_LOGS_DIR"] / mht_filename
            logger.debug(f"Saving MHT webpage snapshot: {mht_filename}")
            browser.download_mht(mht_pathname)


def write_5xx_responses(ctx, browser, step_name):
    """
    append the 5xx responses the browser saw since the last read to the
    scenario's browser_5xx_responses.log.txt, see CUCU_BROWSER_5XX_CAPTURE
    """
    if not ctx.browser_5xx_log_file:
        return

    try:
        responses = extract_5xx_responses(
            browser.get_log("performance"), ctx.browser_5xx_written
        )
    except Exception as exception:
        # a diagnostic must not fail the scenario: a reused browser started
        # without the performance log, a closed session, a bad remote answer
        logger.debug(f"unable to read 5xx responses: {exception}")
        return

    for response in responses:
        ctx.browser_5xx_log_file.write(
            json.dumps({"step": step_name, **response}) + "\n"
        )
    ctx.browser_5xx_log_file.flush()


def cleanup_browsers(ctx):
    # close the browser unless someone has set the keep browser alive
    # environment variable which allows tests to reuse the same browser
    # session

    for browser in ctx.browsers:
        # network events after the last step's read, e.g. from hooks or
        # requests still in flight, would otherwise be lost
        write_5xx_responses(ctx, browser, "(after the last step)")
        browser.quit()

    ctx.browser_log_file.close()
    if ctx.browser_5xx_log_file:
        ctx.browser_5xx_log_file.close()

    ctx.browsers = []


def before_step(ctx, step):
    step.start_at = get_iso_timestamp_with_ms()

    sys.stdout.captured()
    sys.stderr.captured()

    # Reset the debug log buffer for this step
    if hasattr(ctx, "scenario_debug_log_tee"):
        ctx.scenario_debug_log_tee.clear()

    ctx.current_step = step
    step.is_substep = getattr(step, "is_substep", False)
    step.has_substeps = getattr(step, "has_substeps", False)
    ctx.section_level = None
    step.seq = ctx.step_index + 1
    step.parent_seq = (
        ctx.section_step_stack[-1].seq if ctx.section_step_stack else 0
    )

    CONFIG["__STEP_SCREENSHOT_COUNT"] = 0

    # run before all step hooks
    for hook in CONFIG["__CUCU_BEFORE_STEP_HOOKS"]:
        hook(ctx)


def after_step(ctx, step):
    # consider undefined as test author's failure, not a framework issue.
    if step.status == Status.undefined:
        step.status = Status.failed

    # adjust status for StopRetryException wrapped in Tenacity RetryError
    if step.status == Status.error and isinstance(
        step.exception, StopRetryException
    ):
        step.status = Status.failed

    # adjust status for AssertionError wrapped in Tenacity RetryError
    if (
        step.status == Status.error
        and hasattr(step.exception, "last_attempt")
        and isinstance(step.exception.last_attempt._exception, AssertionError)
    ):
        step.status = Status.failed
        step.exception = step.exception.last_attempt._exception

    step.stdout = sys.stdout.captured()
    step.stderr = sys.stderr.captured()

    # Capture debug output from the TeeStream for this step
    if hasattr(ctx, "scenario_debug_log_tee"):
        raw_lines = ctx.scenario_debug_log_tee.getvalue()
        step.debug_output = build_debug_output(raw_lines)
    else:
        step.debug_output = []

    step.end_at = get_iso_timestamp_with_ms()

    # calculate duration from ISO timestamps
    ctx.scenario.previous_step_duration = (
        parse_iso_timestamp(step.end_at) - parse_iso_timestamp(step.start_at)
    ).total_seconds()

    # when set this means we're running in parallel mode using --workers and
    # we want to see progress reported using simply dots
    if CONFIG["__CUCU_PARENT_STDOUT"]:
        CONFIG["__CUCU_PARENT_STDOUT"].write(".")
        CONFIG["__CUCU_PARENT_STDOUT"].flush()

    # Wrap screenshot, hook execution, and browser-log capture in try/except
    # InterruptWorker so timeout signals during after_step don't trigger hook_failed
    try:
        # we only take screenshots of steps where there's a browser currently open
        # and this step has no substeps as in the reporting the substeps that
        # may actually do something on the browser take their own screenshots
        if ctx.browser is not None and ctx.current_step.has_substeps is False:
            take_screenshot(ctx, step.name, label=f"After {step.name}")

            tab_info = ctx.browser.get_tab_info()
            total_tabs = tab_info["tab_count"]
            current_tab = tab_info["index"] + 1
            title = tab_info["title"]
            url = tab_info["url"]
            log_message = (
                f"\ntab({current_tab} of {total_tabs}): {title}\nurl: {url}\n"
            )
            logger.debug(log_message)

            # Add tab info to step.stdout so it shows up in the HTML report
            step.stdout.extend(
                [f"tab({current_tab} of {total_tabs}): {title}", f"url: {url}"]
            )

        # if the step has substeps from using `run_steps` then we already moved
        # the step index in the run_steps method and shouldn't do it here
        if not step.has_substeps:
            ctx.step_index += 1
            CONFIG["__STEP_SCREENSHOT_COUNT"] = 0

        if CONFIG.bool("CUCU_DEBUG_ON_FAILURE") and step.status == "failed":
            ctx._runner.stop_capture()
            import pdb

            pdb.post_mortem(step.exc_traceback)

        CONFIG["__CUCU_BEFORE_THIS_SCENARIO_HOOKS"] = []

        # run after all step hooks; wrap each so a raising hook neither skips the
        # browser-log capture below nor lets behave reclassify the step's status.
        # An errored hook escalates the scenario to 'error' via hook_failed unless a
        # step actually failed (resolved at the end of after_scenario).
        # A terminated hook (from InterruptWorker timeout) sets the terminated flag.
        for hook in CONFIG["__CUCU_AFTER_STEP_HOOKS"]:
            hook_result = _run_hook(ctx, hook)
            if hook_result["status"] == "error":
                ctx.scenario.hook_failed = True
            elif hook_result["status"] == "terminated":
                ctx.scenario.terminated = True
                break

        # Capture browser logs and info for this step
        step.browser_logs = []
        browser_info = {"has_browser": False}
        if ctx.browser:
            for log in ctx.browser.get_log():
                log_entry = json.dumps(log)
                step.browser_logs.append(log)
                ctx.browser_log_tee.write(f"{log_entry}\n")

            write_5xx_responses(ctx, ctx.browser, step.name)

            tab_info = ctx.browser.get_tab_info()

            browser_info = {
                "tab_count": tab_info["tab_count"],
                "tab_number": tab_info["index"] + 1,
                "tab_title": tab_info["title"],
                "tab_url": tab_info["url"],
                "browser_type": ctx.browser.driver.name,
            }

        step.browser_info = browser_info

    except InterruptWorker:
        ctx.scenario.terminated = True


def start_selenium_keep_alive(ctx):
    """
    Start the Selenium keep-alive mechanism before scenario execution.
    This should run AFTER the browser is initialized by cucu.
    """

    # Only start keep-alive if we have a browser
    if not CONFIG["CUCU_SELENIUM_KEEPALIVE_ENABLED"]:
        return

    if not (len(ctx.browsers) > 0 and hasattr(ctx, "browser") and ctx.browser):
        logger.debug("No browser found, skipping keep-alive")
        return

    interval = int(CONFIG["CUCU_SELENIUM_KEEPALIVE_INTERVAL_S"])
    # Create and start the keep-alive
    ctx.selenium_keep_alive = SeleniumKeepAlive(ctx.browser, interval=interval)
    ctx.selenium_keep_alive.start()
    logger.debug("Selenium keep-alive enabled for this scenario")


def stop_selenium_keep_alive(ctx):
    """
    Stop the Selenium keep-alive mechanism.
    This should run at the very end, after all hooks complete.
    """

    keep_alive = getattr(ctx, "selenium_keep_alive", None)
    if keep_alive:
        keep_alive.stop()
        ctx.selenium_keep_alive = None


@contextmanager
def keep_selenium_alive(ctx):
    keep_alive = getattr(ctx, "selenium_keep_alive", None)
    if keep_alive and keep_alive.active:
        # already running (e.g. inside after_scenario): leave it to its owner
        yield keep_alive
        return

    try:
        start_selenium_keep_alive(ctx)
        yield getattr(ctx, "selenium_keep_alive", None)
    finally:
        stop_selenium_keep_alive(ctx)
