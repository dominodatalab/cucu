Feature: Browser 5xx responses
  As a developer I want to see which layer sent a 5xx response the browser got,
  so intermittent gateway errors can be triaged from the test results

  Scenario: User will find the 5xx responses, with their headers, in the scenario logs
    # performance logs are only enabled for chrome
    Given I skip this scenario if the current browser is not "chrome"
     When I run the command "cucu run data/features/scenario_with_5xx_responses.feature --results {CUCU_RESULTS_DIR}/5xx-responses --env CUCU_BROWSER_5XX_CAPTURE=true" and save stdout to "STDOUT" and expect exit code "0"
      And I should see the file at "{CUCU_RESULTS_DIR}/5xx-responses/Feature with 5xx responses/Scenario with a 502 response/logs/browser_5xx_responses.log.txt" matches the following:
      """
      .*"step": "I open a browser at the url .*", "url": "http://.*/gateway", "status": 502, "headers": .*"Domino-Server": "fake-app".*"Server": "fake-gateway".*
      """
      And I should see the file at "{CUCU_RESULTS_DIR}/5xx-responses/Feature with 5xx responses/Scenario without 5xx responses/logs/browser_5xx_responses.log.txt" is equal to the following:
      """
      """

  Scenario: User is warned and gets no 5xx log file when the browser is not chrome
    # the scenario never starts a browser, so firefox does not need to be installed
     When I run the command "cucu run data/features/echo.feature --results {CUCU_RESULTS_DIR}/5xx-responses-firefox --browser firefox --env CUCU_BROWSER_5XX_CAPTURE=true" and save stdout to "STDOUT" and expect exit code "0"
     Then I should see the file at "{CUCU_RESULTS_DIR}/5xx-responses-firefox/Echo/Echo an environment variable/logs/cucu.debug.console.log" contains the following:
      """
      CUCU_BROWSER_5XX_CAPTURE is only supported on chrome, ignoring it for firefox
      """
      And I should not see a file at "{CUCU_RESULTS_DIR}/5xx-responses-firefox/Echo/Echo an environment variable/logs/browser_5xx_responses.log.txt"
