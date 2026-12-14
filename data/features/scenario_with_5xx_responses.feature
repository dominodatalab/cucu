Feature: Feature with 5xx responses

  Scenario: Scenario with a 502 response
    Given I start a webserver that always responds with status "502" and save the port to the variable "PORT"
     Then I open a browser at the url "http://{HOST_ADDRESS}:{PORT}/gateway"
      And I should see the text "Gateway Error"

  Scenario: Scenario without 5xx responses
    Given I start a webserver at directory "data/www" and save the port to the variable "PORT"
     Then I open a browser at the url "http://{HOST_ADDRESS}:{PORT}/buttons.html"
