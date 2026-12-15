Feature: Radio Buttons
  As a developer I want to make sure the test writer can interact with different
  radio button elements

  Background: HTML page with radio butons
    Given I start a webserver at directory "data/www" and save the port to the variable "PORT"
      And I open a browser at the url "http://{HOST_ADDRESS}:{PORT}/radio_buttons.html"

  Scenario: User can select and verify from a few radio buttons
    Given I should see the radio button "cat" is not selected
      And I should see the radio button "dog" is not selected
      And I should see the radio button "rat" is not selected
     When I select the radio button "dog"
     Then I should see the radio button "cat" is not selected
      And I should see the radio button "dog" is selected
      And I should see the radio button "rat" is not selected

  Scenario: User can select a radio button and account for it being selected
    Given I should see the radio button "cat" is not selected
      And I should see the radio button "dog" is not selected
      And I should see the radio button "rat" is not selected
     When I select the radio button "dog" if it is not selected
     Then I should see the radio button "cat" is not selected
      And I should see the radio button "dog" is selected
      And I should see the radio button "rat" is not selected
     When I select the radio button "dog" if it is not selected
     Then I should see the radio button "cat" is not selected
      And I should see the radio button "dog" is selected
      And I should see the radio button "rat" is not selected

  Scenario: User can select a radio button with leading and trailing spaces in name
    Given I should see the radio button "Chicago" is not selected
      And I should see the radio button "Newyork" is not selected
     When I select the radio button "Chicago" if it is not selected
     Then I should see the radio button "Newyork" is not selected
      And I should see the radio button "Chicago" is selected
     When I select the radio button "Newyork" if it is not selected
     Then I should see the radio button "Chicago" is not selected
      And I should see the radio button "Newyork" is selected

  Scenario: User can select radio button with size 0 by clicking on the label
    Given I should see the radio button "True" is not selected
      And I should see the radio button "False" is not selected
     When I select the radio button "True"
     Then I should see the radio button "False" is not selected
      And I should see the radio button "True" is selected
      And I should see the text "Selected tab: true"

  Scenario: User can select the right radio button when labels are wrapped in a shared container
    Given I should see the radio button "pvc-generic-242f46cb4a1d" is not selected
      And I should see the radio button "pvc-generic-c21a10aaa557" is not selected
     When I select the radio button "pvc-generic-c21a10aaa557" if it is not selected
     Then I should see the radio button "pvc-generic-242f46cb4a1d" is not selected
      And I should see the radio button "pvc-generic-c21a10aaa557" is selected
