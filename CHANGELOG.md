# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project closely adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

# 1.4.51

- Add - `CUCU_BROWSER_5XX_CAPTURE` (chrome only, default off) writes every 5xx response the browser gets, with its url, status and headers such as `Server`, to the scenario's `logs/browser_5xx_responses.log.txt`

# 1.4.50

- Change - speed up `cucu report` video encoding: encode scenario videos in parallel with the ultrafast x264 preset, let ffmpeg decode screenshots directly, and merge identical consecutive frames (`CUCU_VIDEO_ENCODE_WORKERS`)
- Fix - `cucu report` on a results folder moved or downloaded from another machine finds its feature folders, scenario configs, and videos instead of resolving them against the current directory
- Fix - `cucu report` compares the video count against scenarios recorded with `CUCU_SCREENSHOT_VIDEO` on instead of warning on every run without video
- Change - `cucu report` sizes its render (`min(4, CPUs)`) and video encode (`min(6, CPUs)`) pools from the CPUs actually available, honoring CPU affinity and container cgroup quotas; `-w/--workers` (and `cucu run --workers` with `--generate-report`) still overrides the render pool
- Fix - report videos encode from a relative results folder (the default `results`), and a frame that fails to decode fails the video instead of leaving a truncated one

# 1.4.49

- Fix - fuzzy find no longer picks a sibling's radio button or checkbox when the shared container also contains the name; an element inside a `<label>` whose text exactly matches the name now ranks first
- Fix - a `<label for=...>` only boosts its target element, so a label wrapping an input and a select does not change which one is found

# 1.4.48

- Fix - flaky feature tests that shared results or report folders with features running in parallel

# 1.4.47

- Fix - screenshot highlights in HTML reports are clipped to the screenshot, so a tall or partly off-screen element no longer draws a box past the image edge
- Change - the replay view highlight uses the same magenta border as the classic view
- Fix - elements fully outside the screenshot get no highlight instead of a thin line on the image edge

# 1.4.46

- Add - `keep_selenium_alive(ctx)` context manager (`from cucu.environment import keep_selenium_alive`) that pairs `start_selenium_keep_alive` and `stop_selenium_keep_alive` for long-running steps
- Fix - flaky JUnit table test that shared its results folder with a parallel feature

# 1.4.45

- Add - HTML report Gantt view showing every scenario's timespan on a wall-clock axis, with step and cleanup segments, run-worker and status filters, zoom and scroll-tracking pan, combined-run alignment, a shareable URL view, and links from every scenario listing and page

# 1.4.44
- Fix - parallel workers started with `fork` (Linux) record their own worker in the run database instead of reusing the parent's

# 1.4.43

- Fix - screenshots no longer hang chromedriver (ReadTimeoutError in the step or after-step hook) when the driver is inside nested VSCode/code-server webviews; the top-level viewport size and element offset are now computed by switching frames with WebDriver instead of walking `window.parent`/`frameElement` in JavaScript

# 1.4.42

- Fix - Edge ignore-SSL now uses the W3C acceptInsecureCerts capability so remote Selenium Grid 4 accepts the session

# 1.4.41

- Chore - bump Python to 3.14.10 with patch for CVE-2026-115557

# 1.4.40
- Fix - screenshot highlight position in HTML reports now accounts for the element's offset within nested iframes relative to the top-level document

# 1.4.39
- Add - `--workers`/`-w` option to `cucu report` and `cucu run --generate-report` for parallel per-scenario HTML and video rendering via `ThreadPoolExecutor`

# 1.4.38
- Fix - replay view timeline no longer overflows for parent steps with nested substeps
- Change - replay view timeline and Steps panel now show after-scenario cleanup hooks as trailing entries instead of leaving that time unaccounted for
- Fix - dragging the replay view timeline playhead no longer strands it far from the cursor
- Fix - replay view Errors/Stderr panels now also surface a failing after-scenario cleanup hook, not just failing steps
- Fix - the per-feature HTML report page's duration no longer always shows 0.0s
- Fix - clicking a specific timeline bar/row for a cleanup hook now reliably selects that entry, even when several hooks share the exact same recorded timestamp; also fixes the step/cleanup bar "active" highlight, which was silently broken for all bars due to an Alpine `:class` array-with-object binding that doesn't resolve the way it does in other templating libraries

# 1.4.37
- Add - emit `scenario_run_id` as an attribute on each `<testcase>` element in the JUnit XML output

# 1.4.36
- Fix - `fuzzy_find` caches `:vis` answers for the duration of a single call instead of re-deriving them per rule, cutting element lookups on large pages by roughly an order of magnitude (a button lookup on a 15k-element table drops from ~7.4s to ~0.6s); pages big enough to previously exceed the WebDriver script timeout are now found well within it

# 1.4.35
- Fix - dynamic dropdown steps type the full option string once and wait for the option list once, instead of searching after every character

# 1.4.34
- Change - upgrade CI and local dev tooling from Python 3.12/3.13 to Python 3.14.7 (`.python-version`, CircleCI, and GitHub Actions); `requires-python` remains `>=3.12` so existing consumers are unaffected

# 1.4.33
- Fix - `fuzzy_find` no longer resolves an Nth-indexed lookup (e.g. "the 2nd button") to an ancestor `role="button"`-style wrapper that merely contains an already independently-valid nested candidate (e.g. a real `<button>`); the lookup now correctly fails/retries when only one real match exists instead of returning the wrapping container
- Fix - the "keep up to requested index" trim override no longer rescues a candidate scoring at or below the `emptyText` floor, preventing an unrelated element swept in by a sibling-scanning rule (`leftToRight`, `leftToRightGrandpa`, etc.) from being returned as a false match
- Fix - `fuzzy_find` dedup keeps the highest-scoring occurrence of a given element instead of the first one discovered, so a weak, incidental match found by a broad rule can no longer permanently shadow a later, correct, higher-scoring match (e.g. via `labelForName`) for the same element

# 1.4.32
Bundle and compress screenshots in video format
  - enable with `CUCU_SCREENSHOT_VIDEO=True`
  - report now encodes screenshots into mp4 video file per scenario with placeholders for non-browser steps
  - change classic and replay view to use either screenshots or video
  - add deps pillow and imageio[ffmpeg] to produce browser-compatible H.264 (libx264/yuv420p) on macOS, Linux, Windows, and Docker without system dependencies

Replay view UX
  - Rework the steps timeline bar layout to guarantee minimum bar widths and gaps while keeping drag-to-seek accurate
  - Make log panel lines clickable to seek the playhead to that line's timestamp, with active-line highlight and auto-scroll
  - Add a per-panel timeline tick bar to all log panels, including stderr which had none
  - Replace the steps breadcrumb with the current step's keyword and name tracked to the playhead
  - Fix log panel scroll to re-scroll when the active line leaves the viewport after a seek

# 1.4.31
- Change - HTML report's Index view now renders the per-scenario flat table (previously only at `flat.html`, which is removed); the old per-feature aggregated table is gone
- Add - every scenario row on the Index view has an icon-only 🔁 replay link straight to that scenario's replay timeline view
- Remove - `flat.html` report page and the "Flat" nav links on the scenario/replay/index pages

# 1.4.30
- Add - a `#`/`##` section heading nested inside a step's sub-flow (e.g. via `run_steps`) now renders one heading level deeper than it would at the top level, prefixed with `⤷` and aligned to match its sibling sub-step rows in the HTML report
- Add - the parent step of a nested sub-flow gets an honorary heading style (bold, slightly larger, scaled one level above the current section) in the HTML report
- Fix - `section_level`/`parent_seq` are now computed correctly at the source for a step that calls `run_steps(...)`: it becomes an "honorary" section for its own sub-flow, so its sub-steps and any nested heading correctly nest under it.

# 1.4.29
- Fix - scenarios killed by an mpire worker timeout now record and report a distinct `terminated` status (not `error`) across DB, JUnit XML, and JSON; step-failure takes precedence over termination so the real failure is never masked
- Fix - `step.start_at` accessed via `getattr` in `cucu.py` and `json.py` formatters to prevent `AttributeError` when `InterruptWorker` fires before `before_step` runs
- Add - `terminated` status shown in orange in HTML reports with a Terminated count column on the index page

# 1.4.28
- Fix - after-hook errors are no longer swallowed or allowed to corrupt status: a failing `after_step` hook keeps the step's own status (and still captures browser logs) instead of being reclassified by behave; `after_step` and `after_scenario` hook errors escalate the scenario to `error` only when no step actually failed (step-failure wins); `after_all` hooks always run cleanup (`CONFIG.restore`) and a hook error now aborts the run rather than being silently dropped

# 1.4.27
- Fix - JUnit formatter emits an `<error>` child element for errored scenarios (e.g. hook failures), so standard JUnit consumers (CircleCI, TestRail) classify them as errors instead of silently reporting them as passed

# 1.4.26
- Fix - populate scenario `start_at` in DB at row creation time to prevent `None` on worker crash; prevents reporter `TypeError` when computing step time offsets
- Fix - report generator guards against scenario `start_at` being `None` (defensive against incomplete DB records)

# 1.4.25
- Add - replay timeline view for scenario reports with stage, step navigation, and synced log panels
- Add - capture before/after scenario hook results (stdout, stderr, status, errors) and persist them on the scenario record

# 1.4.24
- Chore - upgrade click to 8.4.0 for ParamType typing improvements and bug fixes (readline on non-Windows, Fish shell completion, CLI error messaging)
- Chore - update GitHub Actions checkout and cimg/python:3.13 Docker image digests

# 1.4.23
- Change - `search_in_all_frames` walks nested iframes by default (BFS by index path, `max_depth=15`); pass `include_nested_frames=False` to restore the previous top-level-only walk
- Add - `CUCU_SHADOW_DOM_SEARCH=enabled` opts `Selenium.css_find_elements` and `fuzzy.find` into open-shadow-DOM traversal; `fuzzy.find` runs the full ranker (label-for/id, sibling, nested-child, attribute weights) across combined light + open-shadow-DOM candidates
- Fix - `Selenium.css_find_elements` returns `[]` instead of `None` when no element is found
- Fix - close unbalanced `img[alt="..."` selector in image step

# 1.4.22
- Fix - dropdown steps wait for page load before locating the dropdown to avoid races on freshly-loaded pages

# 1.4.21
- Add - opt-in case-aware fuzzy matching via `CUCU_FUZZY_CASE_AWARE` (default: `False`)
  - when enabled, case-different text enters the candidate pool: query `"project"` finds `Project`/`PrOjEcT`
  - within the same area, exact-case match still outranks caseless match
  - default `False` keeps fuzzy find case-sensitive as before; flip to `True` to opt in

# 1.4.20
- Change - fuzzy find matching is now case-aware, not case-sensitive
  - case-different text enters the candidate pool: query `"project"` now finds `Project`/`PrOjEcT`
  - exact-case match still outranks caseless match for the same element area

# 1.4.19
- Add - replay timeline view for scenario reports with stage, step navigation, and synced log panels
- Add - capture before/after scenario hook results (stdout, stderr, status, errors) and persist them on the scenario record
- Add - `cucu run` accepts multiple feature paths as separate arguments (e.g. `cucu run a.feature b.feature`); multiple paths must share a common `features` ancestor directory

# 1.4.18
- Add - cucu lint `exclude_tags` rule attribute to skip rules on tagged scenarios or features

# 1.4.17
- Change - more id uniquness to use 12 digits
- Change - remove lazy load report images

# 1.4.16
- Change - step decorator to preserve all errors as test fails for behave 1.3.x
  - auto-convert exceptions to AssertionError by default, and log it
  - add workarounds with CucuPassThroughError and @step(..., exception_passthru=Err)
  - for RetryError auto-unwrap source exception
  - replaces missing_ok
- Chore - update agent rules to (merge-from-latest, bump version)

# 1.4.15
- Add - cucu run `--chrome-profile-dir` arg to specify local chrome profile

# 1.4.14
- Add - Replace current tags command with new logic

# 1.4.13
- Chore - revert accidental push of 1.4.12 to main

# 1.4.12
Add --chrome-profile-dir for Chrome profile
- Add CLI option --chrome-profile-dir and CUCU_CHROME_PROFILE_DIR config/env
- Set Chrome --user-data-dir from path and --profile-directory e2e-tests in selenium
- Document option in README and help with example path
- Bump version to 1.4.12

# 1.4.11
- Chore - upgrade behave from 1.2.6 to 1.3.3
  - reorder core.py imports for BEHAVE_STRIP_STEPS_WITH_TRAILING_COLON
  - from RuntimeError to AssertionError for step failure
  - some ordering between environment.py and rundb.py
  - expect first output `USING RUNNER: behave.runner:Runner`
  - don't expect `, # undefined` steps when 0
  - behave renamed "AssertionError" to "ASSERT FAILED"
  - behave renamed Status `errored` to `error`
  - consider undefined as failure of test
  - fix load order so custom nth parser is registered before steps when running with multiple workers
- Change - Selenium css_find_elements raises AssertionError when no elements found (optional missing_ok param)
- Refactor - use consistent error classes (AssertionError for test failures)
- Chore - bump peewee and use new SqliteDatabase class
- Chore - make fix now runs unit tests (pytest) after lint/fix steps

## Upgrade behave from 1.2.6 to 1.3.3
There was a long gap between 1.2.6 and 1.3.0 (was 1.2.7) which introduced a few major changes under the hood.
The most significant change for cucu is how behave imports python modules when cucu is running with multiple workers. This caused an out-of-order loading where cucu's custom parse `nth` wasn't being loaded before the steps.

# 1.4.10
- Fix - Reraise exceptions for cucu retry (QE-18975)
- Chore - Add direnv configuration and update copilot rules
- Chore - Fix whitespace-lint test setup
- Chore - Update dependency tabulate to ~=0.10.0
- Chore - Update astral-sh/setup-uv and other dependency maintenance

# 1.4.9
- Add - Match table rows with columns of interest instead of complete table match in table steps
- Chore - add agent directives

# 1.4.8
- Fix - convert html tables with rowspan and colspan to uniform rectangular logical tables
        for reliable comparison in table steps

# 1.4.7
- Change - fuzzy find matching with relevance score
- Add - config to disable feature CUCU_SKIP_FUZZY_RELEVANCE: true

### Relevance scoring (ordering)

Case-sensitive matching. Higher scores rank first. After scoring, we
deduplicate and sort by score desc, then by original discovery order
(`pass`) asc as a tiebreaker. The `index` returned by fuzzy_find is
the Nth best-ranked element after this sort.

Area priority (highest → lowest):
  1) Immediate text content (direct TEXT_NODE children only)
  2) Attribute content with sub-weights (aria-label > id > class; others default)
  3) Full text content (includes children)

Within each area, exact match outranks substring match.

Empty text fallback: if nothing matches and the element has empty
full text, a small default score is applied so empty-but-possibly
relevant nodes are not entirely discarded.

# 1.4.6
- Add - keep selenium session alive to prevent browser timeout during long after-scenario hooks

# 1.4.5
- Change - lazy load report images (except Firefox)
- Chore - skip image check for default tests
- Chore - improve some logging
- Chore - improve some tests

# 1.4.4
- Fix - colorize debug output in html report

# 1.4.3
- Change table row count equality from 'equals' to 'exactly'

# 1.4.2
- Fix - browser logs report

# 1.4.1
- Change - always all report step logs sections
- Change - add more logging to fuzzy find
- Change - preserve newlines in browser log report

# 1.4.0
- Add - proxy options exposed to end user
CUCU_PROXY_HOST and CUCU_PROXY_PORT are added as environment varibales that will
direct the underlying browser to attach to a proxy service. This allows for
monitoring of traffic between the client and the server during tests.

For example:
Create HAR files based on captured network traffic.
Profile network activity from the website under test.
Compare requested endpoints across .feature files to forecast network traffic.
Use the exposed variables like so:
CUCU_PROXY_HOST=localhost CUCU_PROXY_PORT=9009 cucu run features/proxy_test.feature

# 1.3.33
- Add - enhance fuzzy debug logging
- Chore - refactor fuzzy.js in prep for enhanced filtering

# 1.3.32
- Fix - ensure table row matches have same number of cols
- Add - logging to successful find table

# 1.3.31
- Add - override cucu_secrets redaction using a config option

# 1.3.30
- Add - steps to validate tables' row count against an operator

## 1.3.29
- Fix - option from nth dynamic dropdown
- Fix - report correct nth number in screenshots
- Fix - dedup fuzzy find
- Fix - step for blank nth input
- Add - screenshot when saw option for dropdown
- Test - Add - test for nth dynamic dropdown

## 1.3.28
- Add - lint rule to enforce single space after Feature and Scenario keywords

## 1.3.27
- Add - step to open a new tab

## 1.3.26
- Change - Turn on "nth" steps for checking dropdown disablement

## 1.3.25
- Add - feature log to html report when available
- Add - behave_filepath to feature db

## 1.3.24
- Change - Remove logging useful only for development

## 1.3.23
- Change - scroll before click for chrome and edge
- Change - browser dimensions test to use actual window size not viewport size
- Chore - upgrade selenium py to 4.38.0
- CI - Chore - upgrade selenium standalone images to 142.0

## 1.3.22
- Chore - lib upgrades, includes pytest to 9.0.0
- Chore - fix build to include LICENSE and CHANGELOG.md
- CI - update renovate to ignore behave

## 1.3.21
- Chore - upgrade pygls to 2.0.0

## 1.3.20
- Add - emit selinium session id to cucu debug logs
- Add - step for pattern matching in file contents

## 1.3.19
- Fix - html step ordering with substeps

## 1.3.18
- Change - add browser steps to assert url matches regex
- Fix - html highlighting with html_id

## 1.3.17
- Change - refactor html generation code to rely on db only
- Fix - some db col types and add changes to support refactor
- Change - remove feature --report-only-failures and --only-failures args
- Change - rename col from scenario["line"] => to scenario["line_number"]
- Fix - doc CONTRIBUTING.md with -d option
- Add - more db views
- Chore - move highlight data to recording phase

## 1.3.16
- Fix - fix a typo inverting a condition in assert_url_is

## 1.3.15
- Change - refactor HTML report highlighting to use CSS and db

## 1.3.14
- Add --combine option to report command
- CI - change - to auto-trigger publish production

## 1.3.13
- Change - UX for combined reports - add column totals
- Change - UX scenario report - make step-logs collapsible
- Change - demote fuzzy logging level to debug
- Change - db cucu_run cols
- Fix - db worker parent id for
- Chore - db cleanup access names for orm
- Chore - use db namespace
- Chore - refactor to use pathlib.Path more

## 1.3.12
- Chore - bump versions (renovate)
- Fix - url information display in the report

## 1.3.11
- Fix - custom report subheaders
- Fix - de-dup custom sub-headers in report cmd

## 1.3.10
- Add - logging to provide more insight into what Fuzzy is doing

## 1.3.9
- Fix - re-add CONFIG["SCNEARIO_RUN_ID"]
- Fix - render skipped steps as untested
- Fix - db for untested steps
- Change - ansi_parser scrub move cursor up

## 1.3.8
- Add - step level logs to html report

## 1.3.7
- Change - use db to generate html report
- Change - rewrite db recording from hooks to formatter api
- Change - --dry-run now creates feature folder
- Change - move some data out of context since formatters don't get context
- Fix - some tests
- Fix - formatters to not overwrite is_substep
- Add - missing db fields
- Chore - update pyproject.toml format change

## 1.3.6
- Fix - get tab info before executing hooks

## 1.3.5
- Change - remove cli option show-status to simplify code
- Change - rename default arg on report command

## 1.3.4
- Fix - access step.is_substep only in after_step

## 1.3.3
- Fix - make step run id more unique

## 1.3.2
- Fix - db map workers to one to one per process

## 1.3.1
- Fix - various minor db issues

## 1.3.0
- Add - record test run to local db
  This adds db recording of test runs with the following tables:
  - cucu_run - one per `cucu run`
  - worker - including a "parent" worker"
  - feature - includes tags
  - scenario - includes tags
  - step - granular details including debug and browser logs, browser and screenshot info
- Add - peewee orm lib
- Chore - add copilot instructions

## 1.2.8
- Fix - avoid unfocus event in after_step

## 1.2.7
- Add - steps - add step to save the current browser URL to a variable

## 1.2.6
- Fix - core run - allow config to be changed by environment.py import

## 1.2.5
- Add - CONFIG now can save multiple snapshots in a stack
- Add - features, scenarios and steps - add various metadata
- Add - pytest-check for mulitple asserts
- Add - steps - add browser info and screenshot info
- Add - steps - add debug log and browser log
- Add - steps - add section level, seq and parent_seq info
- Change - extract generate_short_id to utils
- Change - rename .start_timestamp => to .start_at
- Change - use pathlib for paths
- Chore - CI - fix results to not be deleted by pytest
- Chore - makefile - make fix more like make lint

## 1.2.4
- Fix - restore state after tab info
- Change - replace offset with start time in step html report
- Change - make CONFIG yaml dump more robust
- Chore - change to use uv-build packaging

## 1.2.3
- Add - additional tab information steps
- Change - retry open a browser

## 1.2.2
- Chore - make lint also run ruff format --check
- Add - tags command to list tags and affected scenario counts
- Add - click parent label of an input element when the size of the input element is zero

## 1.2.1
- Add - tab information to html report and cucu debug console log

## 1.2.0
- Add - levels 2-4 to section step
- Change - rename comment step to section step
- Add - linting for section step
- Change - min python to 3.10

## 1.1.2
- Add - `cucu init` command to setup new projects

## 1.1.1
- Chore - bump coverage lib from 7.6.12 to 7.8.0
- Chore - change CI to not use experimental COVERAGE_CORE=sysmon

## 1.1.0
- Add - now python 3.13 compatible
- Change - use stdlib pdb instead of unsupported ipdb
- Change - rename CUCU_IPDB_ON_FAILURE => to CUCU_DEBUG_ON_FAILURE
- Chore - bump selenium lib to 4.31.0

## 1.0.13
- Change - rename logger.warn to logger.warning

## 1.0.12
- Chore - add coverage badge
- Chore - add docs on dev automation
- CI - fix renovate config
- CI - change renovate to ignore python minor versions
- CI - fix for bots
- Chore - bump dep versions

## 1.0.11
- Chore - bump psutil

## 1.0.10
- Chore - change package homepage to wiki page

## 1.0.9
- Chore - update for selenium 4.28
- Chore - update CI with selenium docker images to 126

## 1.0.8
- Chore - bump pypi publishing GH action version

## 1.0.7
- Fix - stablize CI runs (increase workers, add envvar tweaks)
- Fix - parse --workers correctly
- Fix - Ctrl-C to terminate for multi-workers
- Fix - ensure testing webserver is online
- Change - use fork when not MacOS for multi-worker
- Chore - bump jellyfish to 1.1.3

## 1.0.6
- Chore - relax required versions for requests library

## 1.0.5
- Fix - Resolved issues with the drag-and-drop feature to ensure compatibility with all input options.

## 1.0.4
- Change - for retry steps, also log before and after call messages

## 1.0.3
- Add - functional test for drag and drop file functionality

## 1.0.2
- Chore - fix logo for pypi

## 1.0.1
- Chore - fix pyproject.toml authors and urls
- Change - add pre-commit to makefile

## 1.0.0
- Change to 1.0.0!
- Chore - fix GH workflow for test publish

## 0.207.0
- Chore - prep for publish - p2
- Replace poetry with uv
- Set default local python to 3.12
- Run pre-commit with uv
- Fix isort with ruff

## 0.206.0
- Chore - prep for publish
- Replace black with ruff
- Remove detect-secrets to be replaced by GH repo security
- Remove bandit to be replaced by GH CodeQL
- Cleanup makefile

## 0.205.0
- Change - increase information logged for failing before_scenario_hooks

## 0.204.0
- Chore - add gh workflows for publishing
- Chore - fix project metadata

## 0.203.0
- Chore - move repo GH org locations
- Chore - remove sonarqube

## 0.202.0
- Add - wait step to saving values from any table cells to a variable

## 0.201.0
- Change - add report path to the JUnit files when available

## 0.200.0
- Change - increase the log level of scheduling a feature file

## 0.199.0
- Chore - remove deprecated CI
- Chore - add PR template

## 0.198.0
- Chore - add sonarqube
- Chore - refactor circle config (config-drive executor, embed commands, move workflows up)
- Chore - configure renovate
- Chore - remove dependabot config (duplicates renovate)
- Chore - remove safety (duplicates sonarqube)
- Change - swap pebble for mpire, kill procs on run timeout

## 0.197.0
- Fix - before all hooks are now executed

## 0.196.0
- Fix - after scenario hook error message unintentionally replaces scenario error message

## 0.195.0
- Fix - HTML report is generated into a wrong folder
- Change - `&` is replaced in file name
- Change - shortened feature name and scenario name are recorded in JUnit

## 0.194.0
- Fix - Ignore exceptions while key in desired dynamic dropdown value

## 0.193.0
- Change - Set default value of `CUCU_SKIP_HIGHLIGHT_BORDER` to `True`

## 0.192.0
- Fix - test status should be independent of ‘mht data' and 'browser logs' download status.

## 0.191.0
- Change - shorten fienames and paths, remove quotes, '{,},#' from file names.

## 0.190.0
- Add - screenshot highlight on find functions
- Change - highlight to be separate overlay element
- Change - enable element border highlight be default
- Change - enable CUCU_MONITOR_PNG by default
- Chore - CI downgrade to python 3.11 for stability
- Chore - CI unpin remote docker executor
- Chore - bump packages
  |  | Package                                                            | From      | To       |
  |--|--------------------------------------------------------------------|-----------|----------|
  |  | [coverage](https://github.com/nedbat/coveragepy)                   | `7.4.2`   | `7.4.3`  |
  |  | [importlib-metadata](https://github.com/python/importlib_metadata) | `6.11.0`  | `7.0.1`  |
  |  | [black](https://github.com/psf/black)                              | `23.12.1` | `24.2.0` |
  |  | [pytest](https://github.com/pytest-dev/pytest)                     | `7.4.4`   | `8.0.2`  |
  |  | [ruff](https://github.com/astral-sh/ruff)                          | `0.1.15`  | `0.2.2`  |
  |  | [safety](https://github.com/pyupio/safety)                         | `2.4.0b2` | `3.0.1`  |
  |  | bandit                                                             | `1.7.5`   | `1.7.7`  |
  |  | jinja2                                                             | `3.1.2`   | `3.1.3`  |
- Chore - black format files

## 0.189.0
- Change - after-hook failures will report as 'passed' instead of 'failed/errored' to testrail and html reports

## 0.188.0
- Fix - how element size is gotten in fuzzy find

## 0.187.0
- Fix - clearing input sometimes causes the input to be not interactable

## 0.186.0
- Fix - handle mht data response that is not of type dictionary

## 0.185.0
- Change - hook failures will report as 'errored' instead of 'failed' to testrail and html reports

## 0.184.0
- Change - Added step duration to failure step

## 0.183.0
- Change - Added ability to take multiple screenshots per step

## 0.182.0
- Chore - Update docker README for ARM64 based CPU
- Chore - Add seleniarm_hub bash file

## 0.181.0
- Change - only obfuscate values in config yaml file

## 0.180.0
- Change - only obfuscate certain parts in json output

## 0.179.0
- Fix - step that expects to not see a table

## 0.178.0
- Add - error message to json and junit
- Change - print expected and found tables on fail
- Chore - bump pebble

## 0.177.0
- Fix - text regex steps mess up the fuzzy find js code
- Chore - bump dependencies
- Chore - update pip in CI pre-commit
- Chore - group dependabot updates

## 0.176.0
- Add - preliminary border injection behind feature flag

## 0.175.0
- Change - left pad duration with zeroes for better alphabetical sorting in flat.html report

## 0.174.0
- Chore - prevent secrets from being merged to main
- Chore - stabilize CI by reducing workers

## 0.173.0
- Add - functions and steps for dragging and dropping elements
- Add - add helper function for two interacting elements

## 0.172.0
- Add repository and homepage fields to solve an issue with pip/poetry failing to install this package.

## 0.171.0
- Change - shorten image filenames for OS compatibiltiy
- Add - enable install on python 3.12
- Change - CI - use python 3.12
- Change - CI - use selenium 117 images
- Change - CI - chain jobs
- Change - CI - pre-commit use smaller resource
- Change - increase runtime-timeout values

## 0.170.0
- Change - retry ElementNotInteractableException exception when clicking a dynamically generated dropdown option

## 0.169.0
- Add - step and test for waiting until a table has a certain number of rows

## 0.168.0
- Add - step and test for clicking a table column within a table row that has specified text

## 0.167.0
- Fix - fuzzy JS code injection in web page redirection

## 0.166.0
- Add - functions and steps for clicking a row in a table

## 0.165.0
- Change - update dependencies

## 0.164.0
- Change - improve colorized log html file

## 0.163.0
- Change - enable color output in cucu logs when running in parallel

## 0.162.0
- Fix - use absolute path when uploading files using drag and drop

## 0.161.0
- Change - add .txt as browser console log file suffix

## 0.160.0
- Add - drag and drop file upload step

## 0.159.0
- Change - ignore exceptions from sub_headers hook
- Security - update Certifi to remove e-Tugra root certificate
- Change - use isinstance instead of direct type compare

## 0.158.0
- Add - steps to handle dynamic dropdown
- Change - improve the robustness of selecting options in a dropdown
- Change - fuzzy find won't consider elements with either 0 width or 0 height

## 0.157.0
- Add - differentiate between cucu built-in and custom steps
## 0.156.0
- Add - option to only find web elements with the name inside in fuzzy find
- Change - when finding dropdown options when the dropdown is not a select element, only considers name inside option

## 0.155.0
- Add - timestamp tooltip to steps in html report

## 0.154.0
- Add - steps to check if the nth button is disabled

## 0.153.0
- Fix - js function fails because element text is undefined

## 0.152.0
- Change - exact text match has higher priority in fuzzy find
- Change - immediate sibling has higher priority in fuzzy find

## 0.151.0
- Fix - standardize junit.xml names to match with feature names

## 0.150.0
- Fix - standardize json and log file names to match with feature names

## 0.149.0
- Fix - run_steps re-raise StopRetryException

## 0.148.0
- Fix - step image filenames that have redacted secrets

## 0.147.0
- Change - move config reload earlier

## 0.146.0
- Add - reload saved scenario config in reporting
- Change - report shows "flat.html" link in stdout

## 0.145.0
- Fix - reporting when file names have secrets

## 0.144.0
- Fix - preserve parent security CUCU_SECRETS setting
- Change - ignore objects in hide_secrets
- Change - skip secrets in config dump

## 0.143.0
- Fix - fuzzy find detect text with padding for radio buttons

## 0.142.0
- Change - hooks to LIFO order

## 0.141.0
- Fix - runtime dependency

## 0.140.0
- Add - favicon to HTML report
- Add - save config per scenario
- Change - enable MHT web page snapshot for all chrome scenarios
- Dev - move hide_secrets into Config
- Dev - update CI to use python 3.11
- Dev - update CI to use selenium-standalone 114.0

## 0.139.0
- Change - migrate to pygls 1.x
- Change - move configs into pyproject.toml
- Change - pyproject.toml author to ddl
- Change - update packages
- Dev - build remove unneeded upload artifacts
- Dev - removed pyenv since using poetry
- Fix - makefile test command

## 0.138.0
- Change - cucu to load unique named jQuery

## 0.137.0
- Add - MHT web page snapshot
- Change - Output table indecies to stdout

## 0.136.0
- Add - more debug logs in cucu steps

## 0.135.0

Prep for packaging

### Add
- add various project files
  - CHANGELOG.md
  - CODE_OF_CONDUCT.md
  - CONTRIBUTING.md - content moved from README.md
  - CONTRIBUTORS.md
  - LICENSE
  - logo.png
- add dev tools
  - detect private keys in pre-commit
  - bandit secure patterns
  - isort linter
  - ruff linter
  - safety deps checker

### Change
- change makefile
- change tooling and pyproject.toml
  - add project classifiers

### Remove
- remove unused libs (nox, retrying, strip-ansi, flake8)
  - remove noxfile.py
- remove unused DESIGN.md

### Fix
- fix many import sorts

### Secure
- add bandit and safety
  - ignore with noseq for subprocess and html

----
# Template
## [{version}]

### Add
### Change
### Deprecate
### Remove
### Fix
### Secure
