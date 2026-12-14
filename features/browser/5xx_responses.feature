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
