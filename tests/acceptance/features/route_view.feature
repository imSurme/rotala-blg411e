Feature: Route view and map
  The traveler sees each day as a list and on a map (T-08, UC-04).

  @SC-01 @US-22 @FR-56 @FR-57
  Scenario: The map shows numbered visits, the hotel and the OpenStreetMap credit
    Given day 1 of Elena's route has 4 visits, a lunch break and a dinner break, and starts at her hotel
    When she opens day 1
    Then the map shows markers numbered 1 to 4 in visit order, joined by lines
    And a separate marker for her hotel
    And no marker for the meal breaks
    And the credit "© OpenStreetMap contributors" linked to the OpenStreetMap copyright page

  @SC-01 @US-14 @US-21 @FR-42 @FR-58
  Scenario: Warnings are shown as text
    Given a stop of Elena's route has the warning for default opening hours
    When she views that day
    Then the stop shows "Check the opening hours before you go"
    And no warning code is visible
