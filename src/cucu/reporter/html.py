import re
import shutil
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape as escape_

import jinja2
from playhouse import shortcuts

import cucu.db as db
from cucu import format_gherkin_table, logger
from cucu.ansi_parser import parse_log_to_html
from cucu.config import CONFIG
from cucu.reporter import encoder as video_encoder
from cucu.utils import (
    available_cpus,
    ellipsize_filename,
    parse_iso_timestamp,
)


def escape(data):
    if data is None:
        return None

    return escape_(data, {'"': "&quot;"}).rstrip()


def _ignore_screenshots(src, names):
    ignored = set()
    for name in names:
        path = Path(src) / name
        if name.endswith(".png"):
            ignored.add(name)
        elif path.is_dir():
            contents = list(path.iterdir())
            if contents and all(f.suffix == ".png" for f in contents):
                ignored.add(name)
    return ignored


def process_tags(element):
    """
    process tags in the element provided (scenario or feature) and basically
    convert the tags to a simple @xxx representation.
    """
    prepared_tags = []

    if "tags" not in element:
        return

    for tag in element["tags"]:
        tag = f"@{tag}"

        # process custom tag handlers
        tag_handlers = CONFIG["__CUCU_HTML_REPORT_TAG_HANDLERS"].items()
        for regex, handler in tag_handlers:
            if regex.match(tag):
                tag = handler(tag)

        prepared_tags.append(tag)

    element["tags"] = " ".join(prepared_tags)


def urlencode(string):
    """
    handles encoding specific characters in the names of features/scenarios
    so they can be used in a URL. NOTICE: we're not handling spaces since
    the browser handles those already.

    """
    return string.replace('"', "%22").replace("'", "%27").replace("#", "%23")


def left_pad_zeroes(elapsed_time):
    """left pad duration with '0' for better alphabetical sorting in html reports"""
    int_decimal = str(round(elapsed_time, 3)).split(".")
    int_decimal[0] = int_decimal[0].zfill(3)
    padded_duration = ".".join(int_decimal)
    return padded_duration


GANTT_MIN_WIDTH_PCT = 0.4
GANTT_STATUSES = ["passed", "failed", "error", "skipped", "terminated"]


def format_gantt_duration(seconds):
    seconds = float(seconds or 0)
    if 0 < seconds < 1:
        return f"{max(1, round(seconds * 1000))}ms"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if secs or not parts:
        parts.append(f"{secs}s")
    return " ".join(parts)


def _gantt_place(offset_s, elapsed_s, span_s):
    left_pct = min(
        max(0.0, offset_s / span_s * 100), 100 - GANTT_MIN_WIDTH_PCT
    )
    width_pct = max(GANTT_MIN_WIDTH_PCT, elapsed_s / span_s * 100)
    return left_pct, min(width_pct, 100 - left_pct)


def _gantt_time(value):
    return parse_iso_timestamp(value) if isinstance(value, str) else value


def build_gantt_chart(features):
    rows = []
    untimed_count = 0
    runs = {}
    worker_starts = {}
    for feature in features:
        worker = feature["worker"]
        run = worker["cucu_run"]
        worker_key = (run["cucu_run_id"], worker["worker_run_id"])
        for scenario in feature["scenarios"]:
            start_at = scenario["start_at"]
            end_at = scenario["end_at"]
            if not start_at or not end_at:
                untimed_count += 1
                continue
            segments = [
                {
                    "start_at": _gantt_time(step["start_at"]),
                    "end_at": _gantt_time(step["end_at"]),
                    "status": step["status"],
                    "title": f"{step['keyword']} {step['name']} — {step['status']}",
                    "cleanup": False,
                }
                for step in scenario["steps"]
                if not step["is_substep"]
                and step["start_at"]
                and step["end_at"]
            ] + [
                {
                    "start_at": _gantt_time(hook["start_at"]),
                    "end_at": _gantt_time(hook["end_at"]),
                    "status": hook["status"],
                    "title": f"cleanup: {hook['name']} — {hook['status']}",
                    "cleanup": True,
                }
                for hook in scenario["after_hooks"] or []
                if hook["start_at"] and hook["end_at"]
            ]
            cleanup = [seg for seg in segments if seg["cleanup"]]
            bar_end_at = max([end_at] + [seg["end_at"] for seg in cleanup])
            run_entry = runs.setdefault(
                run["cucu_run_id"],
                {"run": run, "start_at": start_at, "end_at": bar_end_at},
            )
            run_entry["start_at"] = min(run_entry["start_at"], start_at)
            run_entry["end_at"] = max(run_entry["end_at"], bar_end_at)
            worker_starts[worker_key] = min(
                worker_starts.get(worker_key, worker["start_at"]),
                worker["start_at"],
            )
            rows.append(
                {
                    "id": scenario["scenario_run_id"],
                    "name": scenario["name"],
                    "feature_name": feature["name"],
                    "href": f"{urlencode(escape(feature['folder_name']))}/{urlencode(escape(scenario['folder_name']))}/index.html",
                    "status": scenario["status"],
                    "start_at": start_at,
                    "end_at": end_at,
                    "core_end_at": min(
                        [end_at] + [seg["start_at"] for seg in cleanup]
                    ),
                    "bar_end_at": bar_end_at,
                    "segments": segments,
                    "run_id": run["cucu_run_id"],
                    "worker_key": worker_key,
                }
            )

    empty = {
        "rows": [],
        "run_start": None,
        "run_end": None,
        "run_start_clock_s": 0,
        "span_s": 0,
        "aligned_span_s": 0,
        "span_label": "",
        "status_counts": {},
        "runs": [],
        "workers": [],
        "multi_run": False,
        "untimed_count": untimed_count,
    }
    if not rows:
        return empty

    run_ids = sorted(
        runs, key=lambda run_id: (runs[run_id]["start_at"], run_id)
    )
    run_list = []
    for number, run_id in enumerate(run_ids, start=1):
        run = runs[run_id]["run"]
        run_list.append(
            {
                "number": number,
                "label": Path(run["filepath"]).name,
                "title": " ".join(run["full_arguments"]),
                "start_label": runs[run_id]["start_at"].strftime("%H:%M:%S"),
            }
        )
    labels = [run_info["label"] for run_info in run_list]
    for run_info in run_list:
        if labels.count(run_info["label"]) > 1:
            run_info["label"] += f" @ {run_info['start_label']}"
    run_numbers = {run_id: index + 1 for index, run_id in enumerate(run_ids)}

    worker_info = {}
    workers_per_run = {}
    for color, worker_key in enumerate(
        sorted(
            worker_starts,
            key=lambda key: (run_numbers[key[0]], worker_starts[key], key[1]),
        )
    ):
        run_number = run_numbers[worker_key[0]]
        number = workers_per_run[run_number] = (
            workers_per_run.get(run_number, 0) + 1
        )
        worker_info[worker_key] = {
            "key": f"{run_number}.{number}",
            "run": run_number,
            "number": number,
            "label": f"R{run_number}-W{number}",
            "color": color % 10,
            "title": f"{run_list[run_number - 1]['label']}: {run_list[run_number - 1]['title']}",
        }

    run_start = min(row["start_at"] for row in rows)
    run_end = max(row["bar_end_at"] for row in rows)
    span = (run_end - run_start).total_seconds() or 1.0
    aligned_span = (
        max(
            (entry["end_at"] - entry["start_at"]).total_seconds()
            for entry in runs.values()
        )
        or 1.0
    )
    multi_run = len(run_list) > 1

    status_counts = {status: 0 for status in GANTT_STATUSES}
    for row in rows:
        core_s = (row.pop("core_end_at") - row["start_at"]).total_seconds()
        total_s = (row.pop("bar_end_at") - row["start_at"]).total_seconds()
        run_entry = runs[row["run_id"]]
        worker = worker_info[row.pop("worker_key")]
        run_info = run_list[run_numbers[row.pop("run_id")] - 1]
        row["left_pct"], row["width_pct"] = _gantt_place(
            (row["start_at"] - run_start).total_seconds(), total_s, span
        )
        row["aligned_left_pct"], row["aligned_width_pct"] = _gantt_place(
            (row["start_at"] - run_entry["start_at"]).total_seconds(),
            total_s,
            aligned_span,
        )
        row["cleanup_ratio"] = total_s / core_s if core_s > 0 else 1.0
        for seg in row["segments"]:
            seg["left_pct"] = (
                (seg["start_at"] - row["start_at"]).total_seconds()
                / (total_s or 1.0)
                * 100
            )
            seg["width_pct"] = max(
                (seg["end_at"] - seg["start_at"]).total_seconds()
                / (total_s or 1.0)
                * 100,
                0.5,
            )
        status_counts[row["status"]] = status_counts.get(row["status"], 0) + 1
        row["run"] = run_info["number"]
        row["worker"] = worker["number"]
        row["worker_key"] = worker["key"]
        row["worker_badge"] = worker["label"]
        row["worker_color"] = worker["color"]
        row["worker_title"] = (
            f"{run_info['label']} — " if multi_run else ""
        ) + f"worker {worker['number']}"
        row["duration_label"] = format_gantt_duration(total_s)
        row["bar_title"] = (
            f"{row['status']} — {row['start_at']:%Y-%m-%d %H:%M:%S} – "
            f"{row['end_at']:%Y-%m-%d %H:%M:%S} — {row['duration_label']} — "
            f"{worker['label']}{' — ' + run_info['label'] if multi_run else ''}"
        )

    rows.sort(key=lambda row: (row["start_at"], row["run"], row["worker"]))

    return {
        **empty,
        "rows": rows,
        "run_start": run_start,
        "run_end": run_end,
        "run_start_clock_s": (
            run_start
            - run_start.replace(hour=0, minute=0, second=0, microsecond=0)
        ).total_seconds(),
        "span_s": span,
        "aligned_span_s": aligned_span,
        "span_label": format_gantt_duration(span),
        "status_counts": status_counts,
        "runs": run_list,
        "workers": list(worker_info.values()),
        "multi_run": multi_run,
    }


def browser_timestamp_to_datetime(value):
    """Convert a browser timestamp (in milliseconds since epoch) to a datetime object"""
    try:
        timestamp_sec = int(value) / 1000.0
        return datetime.fromtimestamp(timestamp_sec).strftime(
            "%Y-%m-%d %H:%M:%S,%f"
        )[:-3]
    except (ValueError, TypeError):
        return None


def step_text_list_to_html(text):
    """Convert a list of step text lines to an indented HTML heredoc format"""
    text_indent = " " * 8
    heredoc_quote = '"""'
    return "\n".join(
        [text_indent + heredoc_quote]
        + [f"{text_indent}{x}" for x in text]
        + [text_indent + heredoc_quote]
    )


def browser_log_level(raw_level):
    if raw_level in ("SEVERE", "ERROR", "CRITICAL"):
        return "error"
    return "warning" if raw_level == "WARNING" else "info"


_LOG_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d+)")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def log_line_offset(line, scenario_start_at):
    """Return seconds offset from scenario start for a log line that starts with a Python
    logging timestamp (``YYYY-MM-DD HH:MM:SS,mmm``), or None if no timestamp is found."""
    if not scenario_start_at or not line:
        return None
    text = _HTML_TAG_RE.sub("", line).strip()
    m = _LOG_TS_RE.match(text)
    if not m:
        return None
    try:
        ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S,%f")
        return (ts - scenario_start_at).total_seconds()
    except Exception:
        return None


def step_table_to_html(table_data):
    """Convert a step table data structure to an indented HTML table format"""
    text_indent = " " * 8
    return format_gherkin_table(
        table_data["rows"],
        table_data["headings"],
        text_indent,
    )


def _render_scenario(
    scenario_dict,
    feature_dict,
    scenario_filepath,
    log_files,
    screenshots_video,
    screenshots_video_steps,
    scenario_template,
    scenario_replay_template,
    results,
):
    """Render one scenario's console log, index.html, and replay.html."""
    # generate html version of console log
    for log_file in [x for x in log_files if ".console." in x["name"]]:
        input_file = scenario_filepath / "logs" / log_file["name"]
        output_file = scenario_filepath / log_file["filepath"]
        output_file.write_text(
            parse_log_to_html(input_file.read_text(encoding="utf-8")),
            encoding="utf-8",
        )

    scenario_filepath.mkdir(parents=True, exist_ok=True)
    rendered_scenario_html = scenario_template.render(
        basepath=results,
        feature=feature_dict,
        path_exists=lambda path: Path(path).exists(),
        scenario=scenario_dict,
        steps=scenario_dict["steps"],
        title=scenario_dict["name"],
        dir_depth="../../",
        screenshots_video=screenshots_video,
        screenshots_video_steps=screenshots_video_steps,
    )
    (scenario_filepath / "index.html").write_text(rendered_scenario_html)

    rendered_replay_html = scenario_replay_template.render(
        basepath=results,
        feature=feature_dict,
        path_exists=lambda path: Path(path).exists(),
        scenario=scenario_dict,
        steps=scenario_dict["steps"],
        title=scenario_dict["name"],
        dir_depth="../../",
        screenshots_video=screenshots_video,
        screenshots_video_steps=screenshots_video_steps,
    )
    (scenario_filepath / "replay.html").write_text(rendered_replay_html)


def build_cleanup_steps(after_hooks, scenario_start_at):
    """Synthesize step-like dicts from a scenario's after_hooks results (selenium
    keep-alive, MHT download, user after_scenario/after_this_scenario hooks, browser
    cleanup) so the replay view can place them on the timeline. Mirrors the offset/duration
    computation used for real steps in generate()."""
    cleanup_steps = []
    for hook_result in after_hooks or []:
        cleanup_step = {
            "name": hook_result.get("name", ""),
            "status": hook_result.get("status", "passed"),
            "stderr": hook_result.get("stderr") or [],
            "error_message": hook_result.get("error_message") or [],
            "timestamp": "",
            "time_offset": "",
            "duration": 0.0,
        }
        hook_start_at = parse_iso_timestamp(hook_result.get("start_at"))
        hook_end_at = parse_iso_timestamp(hook_result.get("end_at"))
        if hook_start_at and hook_end_at:
            cleanup_step["timestamp"] = hook_start_at
            cleanup_step["duration"] = (
                hook_end_at - hook_start_at
            ).total_seconds()
            if scenario_start_at:
                hook_offset_seconds = max(
                    0.0,
                    (hook_start_at - scenario_start_at).total_seconds(),
                )
                cleanup_step["time_offset"] = datetime.fromtimestamp(
                    hook_offset_seconds, timezone.utc
                )
        cleanup_steps.append(cleanup_step)
    return cleanup_steps


def generate(results: Path, basepath: Path, workers: int | None = None):
    if workers is None:
        # rendering is mostly GIL-bound and plateaus around 2 threads
        workers = min(4, available_cpus())

    ## Jinja2 templates setup
    package_loader = jinja2.PackageLoader("cucu.reporter", "templates")
    templates = jinja2.Environment(loader=package_loader)  # nosec
    templates.globals.update(
        escape=escape,
        urlencode=urlencode,
        browser_timestamp_to_datetime=browser_timestamp_to_datetime,
        browser_log_level=browser_log_level,
        log_line_offset=log_line_offset,
        step_text_list_to_html=step_text_list_to_html,
        step_table_to_html=step_table_to_html,
    )
    feature_template = templates.get_template("feature.html")
    scenario_template = templates.get_template("scenario.html")
    scenario_replay_template = templates.get_template("scenario_replay.html")

    ## prepare report directory
    cucu_dir = Path(sys.modules["cucu"].__file__).parent
    external_dir = cucu_dir / "reporter/external"
    shutil.copytree(external_dir, basepath / "external")
    shutil.copyfile(
        cucu_dir / "reporter/favicon.png",
        basepath / "favicon.png",
    )

    CONFIG.snapshot()

    db_path = results / "run.db"
    try:
        db.init_html_report_db(db_path)

        feature_count = db.feature.select().count()
        scenario_count = db.scenario.select().count()
        step_count = db.step.select().count()
        logger.info(
            f"Starting to process {feature_count} features, {scenario_count} scenarios, and {step_count} steps for report using {workers} render workers and {video_encoder.encode_workers()} video encode workers"
        )

        db_features = db.feature.select().order_by(db.feature.start_at)

        features = []
        video_count = 0
        video_scenario_count = 0
        pending_videos = []

        for db_feature in db_features:
            if db_feature.status == "untested":
                logger.debug(f"Skipping untested feature: {db_feature.name}")
                continue

            feature_dict = shortcuts.model_to_dict(db_feature, backrefs=True)
            features.append(feature_dict)

            feature_results_dir = results
            if db_path := db_feature.worker.cucu_run.db_path:
                logger.debug(
                    f"Combining cucu_runs, using db_path from worker: {db_path}"
                )
                # db_path is relative to the results dir; older run.db files
                # store it relative to the original run's cwd, so drop
                # leading parts until it resolves under this results dir
                db_dir_parts = Path(db_path).parent.parts
                feature_results_dir = next(
                    (
                        results.joinpath(*db_dir_parts[i:])
                        for i in range(len(db_dir_parts))
                        if results.joinpath(*db_dir_parts[i:]).is_dir()
                    ),
                    results,
                )

            feature_dict["results_dir"] = feature_results_dir
            feature_dict["folder_name"] = ellipsize_filename(db_feature.name)
            feature_dict["duration"] = (
                (
                    feature_dict["end_at"] - feature_dict["start_at"]
                ).total_seconds()
                if feature_dict["end_at"]
                else 0.0
            )

            process_tags(feature_dict)

            feature_path = basepath / feature_dict["folder_name"]

            if feature_dict["status"] not in ["skipped", "untested"]:
                # copy each feature directories contents over to the report directory
                src_feature_filepath = (
                    Path(feature_dict["results_dir"])
                    / feature_dict["folder_name"]
                )

                if src_feature_filepath.exists():
                    ignore = (
                        _ignore_screenshots
                        if CONFIG.true("CUCU_SCREENSHOT_VIDEO")
                        else None
                    )
                    shutil.copytree(
                        src_feature_filepath,
                        feature_path,
                        dirs_exist_ok=True,
                        ignore=ignore,
                    )
                else:
                    logger.warning(
                        f"Feature directory not found, skipping copy: {src_feature_filepath}"
                    )

            db_scenarios = db_feature.scenarios.select().order_by(
                db.scenario.seq
            )

            if len(db_scenarios) == 0:
                logger.debug(f"Feature {db_feature.name} has no scenarios")
                continue

            scenario_tasks = []

            for scenario_dict in sorted(
                feature_dict["scenarios"], key=lambda x: x["seq"]
            ):
                CONFIG.restore()

                scenario_dict["folder_name"] = ellipsize_filename(
                    scenario_dict["name"]
                )
                scenario_filepath = feature_path / scenario_dict["folder_name"]
                scenario_configpath = (
                    scenario_filepath / "logs/cucu.config.yaml.txt"
                )
                scenario_dict["total_steps"] = len(scenario_dict["steps"])
                if scenario_dict["start_at"]:
                    offset_seconds = (
                        scenario_dict["start_at"] - feature_dict["start_at"]
                    ).total_seconds()
                    scenario_dict["time_offset"] = datetime.fromtimestamp(
                        offset_seconds, timezone.utc
                    )

                if not scenario_configpath.exists():
                    logger.info(f"No config to reload: {scenario_configpath}")
                else:
                    try:
                        CONFIG.load(scenario_configpath)
                    except Exception as e:
                        logger.warning(
                            f"Could not reload config: {scenario_configpath}: {e}"
                        )

                process_tags(scenario_dict)

                sub_headers = []
                for handler in CONFIG[
                    "__CUCU_HTML_REPORT_SCENARIO_SUBHEADER_HANDLER"
                ]:
                    try:
                        sub_header = handler(scenario_dict, feature_dict)
                        if sub_header:
                            sub_headers.append(sub_header)
                    except Exception:
                        logger.warning(
                            f'Exception while trying to run sub_headers hook for scenario: "{scenario_dict["name"]}"\n{traceback.format_exc()}'
                        )
                scenario_dict["sub_headers"] = "<br/>".join(sub_headers)
                scenario_dict["steps"] = sorted(
                    scenario_dict["steps"], key=lambda x: x["seq"]
                )

                for step_dict in scenario_dict["steps"]:
                    # section_level (root/scenario = 1, everything else is
                    # enclosing + 1) is computed at runtime in section_steps.py
                    # and utils.py's run_steps(); has_substeps distinguishes a
                    # parent step's honorary heading from a real "#" heading
                    if step_dict["section_level"] is not None:
                        level = min(step_dict["section_level"], 6)
                        heading_tag = f"h{level}"
                        if step_dict["has_substeps"]:
                            step_dict["honorary_heading_level"] = heading_tag
                        else:
                            step_dict["heading_level"] = heading_tag
                            if step_dict["is_substep"]:
                                # nested under a parent step: show the number
                                # of #'s that matches the demoted level
                                # directly, so what's on screen always
                                # matches the rendered tag
                                step_dict["heading_display_text"] = (
                                    "#" * level + step_dict["name"].lstrip("#")
                                )

                    # process timestamps and time offsets
                    if not step_dict["end_at"]:
                        continue

                    if (
                        not step_dict["start_at"]
                        or not scenario_dict["start_at"]
                    ):
                        step_dict["timestamp"] = ""
                        step_dict["time_offset"] = ""
                        continue

                    timestamp = step_dict["start_at"]
                    step_dict["timestamp"] = timestamp

                    # Clamp to >= 0: the first step can start a hair before scenario.start_at
                    # due to timing, but a negative epoch in datetime.fromtimestamp wraps to
                    # 23:59:59.999 which would push the step bar off the timeline.
                    offset_seconds = max(
                        0.0,
                        (
                            timestamp - scenario_dict["start_at"]
                        ).total_seconds(),
                    )
                    time_offset = datetime.fromtimestamp(
                        offset_seconds, timezone.utc
                    )
                    step_dict["time_offset"] = time_offset

                # after-scenario hooks (selenium keep-alive, MHT download, user
                # after_scenario/after_this_scenario hooks, browser cleanup) run after
                # scenario.end_at is captured, so they're not part of the "steps" list;
                # synthesize step-like entries so the replay view can place them on the
                # timeline instead of leaving that trailing time unaccounted for.
                scenario_dict["cleanup_steps"] = build_cleanup_steps(
                    scenario_dict.get("after_hooks"),
                    scenario_dict["start_at"],
                )

                logs_path = scenario_filepath / "logs"

                # copy run level console log
                # cucu run names this log after the feature when given a
                # feature file and run.console.log when given a directory;
                # don't re-read the feature file since it may not exist here
                cucu_log_path = results / f"{db_feature.name}.console.log"
                if not cucu_log_path.exists():
                    cucu_log_path = results / "run.console.log"
                if cucu_log_path.exists():
                    dest_log_path = logs_path / cucu_log_path.name.lower()
                    dest_log_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(cucu_log_path, dest_log_path)

                log_files = []
                for log_file in logs_path.glob("*.*"):
                    log_filepath = log_file.relative_to(scenario_filepath)

                    if (
                        scenario_dict["start_at"]
                        and ".console." in log_filepath.name
                    ):
                        log_filepath = Path(f"logs/{log_filepath.name}.html")

                    log_files.append(
                        {
                            "filepath": log_filepath,
                            "name": log_file.name,
                        }
                    )

                scenario_dict["logs"] = log_files

                # Gather video frames and compute frame indices in the main
                # thread (DB access, scenario config for secret redaction).
                screenshots_video = None
                screenshots_video_steps = None

                if CONFIG.true("CUCU_SCREENSHOT_VIDEO"):
                    video_scenario_count += 1
                    src_scenario_dir = (
                        Path(feature_dict["results_dir"])
                        / feature_dict["folder_name"]
                        / scenario_dict["folder_name"]
                    )
                    mp4_src = src_scenario_dir / "screenshots.mp4"

                    if mp4_src.exists() and mp4_src.stat().st_size > 0:
                        # Already encoded (e.g. by a previous report run)
                        shutil.copy2(
                            mp4_src, scenario_filepath / "screenshots.mp4"
                        )
                        video_count += 1
                    else:
                        # Gather frame specs now, while this scenario's
                        # config (secrets redaction) is loaded and the DB is
                        # available; the actual encoding runs on a thread
                        # pool after all scenarios are processed.
                        scen_obj = db.scenario.get_by_id(
                            scenario_dict["scenario_run_id"]
                        )
                        try:
                            gathered = video_encoder.gather_scenario_frames(
                                list(scen_obj.steps.order_by(db.step.seq)),
                                src_scenario_dir,
                            )
                            if gathered:
                                frame_specs, vid_width, vid_height = gathered
                                pending_videos.append(
                                    (
                                        frame_specs,
                                        vid_width,
                                        vid_height,
                                        mp4_src,
                                        scenario_filepath / "screenshots.mp4",
                                    )
                                )
                        except Exception as ex:
                            logger.error(
                                f"Failed to gather frames for {src_scenario_dir}: {ex}"
                            )

                    screenshots_video = "screenshots.mp4"
                    # Assign cumulative frame indices to each screenshot.
                    # The encoder writes one frame per screenshot per step
                    # (or one text-card frame for steps with no screenshots),
                    # so the absolute frame index is the running count of
                    # screenshots seen across all preceding steps.
                    frame_idx = 0
                    for step_d in scenario_dict["steps"]:
                        shots = step_d.get("screenshots") or []
                        if shots:
                            for shot in shots:
                                shot["frame_index"] = frame_idx
                                frame_idx += 1
                        else:
                            frame_idx += 1  # text-card frame
                    screenshots_video_steps = frame_idx

                scenario_tasks.append(
                    (
                        scenario_dict,
                        feature_dict,
                        scenario_filepath,
                        log_files,
                        screenshots_video,
                        screenshots_video_steps,
                    )
                )

            # Fan out per-scenario render work.
            use_threads = workers > 1
            if use_threads:
                executor = ThreadPoolExecutor(max_workers=workers)
                futures = [
                    executor.submit(
                        _render_scenario,
                        *task,
                        scenario_template,
                        scenario_replay_template,
                        results,
                    )
                    for task in scenario_tasks
                ]
                executor.shutdown(wait=True)
                for f in futures:
                    f.result()
            else:
                for task in scenario_tasks:
                    _render_scenario(
                        *task,
                        scenario_template,
                        scenario_replay_template,
                        results,
                    )

            # render feature html
            rendered_feature_html = feature_template.render(
                feature=feature_dict,
                scenarios=feature_dict["scenarios"],
                dir_depth="",
                title=feature_dict["name"],
            )
            feature_output_filepath = basepath / f"{feature_dict['name']}.html"
            feature_output_filepath.write_text(rendered_feature_html)

            feature_dict["total_steps"] = sum(
                [x["total_steps"] for x in feature_dict["scenarios"]]
            )
            feature_dict["duration"] = left_pad_zeroes(
                sum(
                    [
                        float(x["duration"])
                        for x in feature_dict["scenarios"]
                        if x["duration"]
                    ]
                )
            )

        if pending_videos:
            encode_workers = video_encoder.encode_workers()
            logger.info(
                f"Encoding {len(pending_videos)} scenario videos with {encode_workers} workers"
            )
            video_count += video_encoder.encode_videos_parallel(
                pending_videos, encode_workers
            )

        logger.info(
            f"Processed scenarios with video: {video_scenario_count} == videos: {video_count}"
        )
        if video_count != video_scenario_count:
            logger.warning(
                "❌ Failed to generated same number of videos to scenarios"
            )

        # query the database for stats
        grand_totals_db = db.db.execute_sql("SELECT * FROM flat_all")
        keys = tuple([x[0] for x in grand_totals_db.description])
        grand_totals = dict(zip(keys, grand_totals_db.fetchone()))

        ## Generate index.html

        index_template = templates.get_template("index.html")
        rendered_index_html = index_template.render(
            features=features,
            grand_totals=grand_totals,
            title="Cucu HTML Test Report",
            basepath=basepath,
            dir_depth="",
        )
        html_index_path = basepath / "index.html"
        html_index_path.write_text(rendered_index_html)

        gantt = build_gantt_chart(features)
        gantt_template = templates.get_template("gantt.html")
        rendered_gantt_html = gantt_template.render(
            gantt=gantt,
            grand_totals=grand_totals,
            title="Cucu HTML Test Report - Gantt",
            basepath=basepath,
            dir_depth="",
        )
        (basepath / "gantt.html").write_text(rendered_gantt_html)

    finally:
        db.close_html_report_db()

    return html_index_path
