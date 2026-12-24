Feature: Trip request
  A traveler describes the trip in one form; invalid values are named (T-03, UC-03).

  Background:
    Given Caner is logged in
    And today is 2026-12-18 in Istanbul

  @SC-05 @US-08 @FR-19
  Scenario Outline: An invalid trip request is rejected with a message for the field
    When he submits a trip request whose <field> is <value>
    Then no route is generated
    And the <field> field says "<message>"

    Examples:
      | field          | value                        | message                               |
      | start date     | 2026-12-17                   | The start date cannot be in the past  |
      | number of days | 0                            | Choose between 1 and 7 days           |
      | number of days | 8                            | Choose between 1 and 7 days           |
      | budget         | 0                            | Enter a budget greater than 0 TL      |
      | interests      | empty                        | Choose at least one interest          |
      | accommodation  | 39.93 N, 32.86 E (in Ankara) | The accommodation must be in Istanbul |

  @SC-05 @US-09 @FR-20
  Scenario: Entered values are kept after a rejection
    Given Caner filled in the trip form with budget 3000 and no interest
    When he submits the form
    Then the interests field shows an error
    And the budget field still shows 3000

  @SC-01 @US-29 @FR-79 @FR-52 @FR-23
  Scenario: A place found by name is part of the new trip
    Given Caner has no route yet
    And he chose museums as his only interest
    When he searches for "kapalicarsi" in the trip form and adds "Kapalıçarşı"
    And he submits the form
    Then the new route visits "Kapalıçarşı"
    And "Kapalıçarşı" is a required place of the route
