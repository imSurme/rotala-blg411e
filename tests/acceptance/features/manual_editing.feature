Feature: Manual editing
  A traveler removes, moves or adds visits exactly as they want (T-07, UC-06).

  Background:
    Given Elena is logged in
    And she owns a 3-day draft route

  @SC-03 @US-19 @US-20 @FR-43 @FR-51 @FR-53
  Scenario: Moving a visit up keeps the traveler's order
    Given day 2 of her route has "Archaeology Museums" as its first visit and "Spice Bazaar" as its second
    When she moves "Spice Bazaar" up
    Then "Spice Bazaar" is the first visit of day 2 and "Archaeology Museums" the second
    And the arrival times are recalculated for the new order
    And a visit that is now outside its opening hours keeps its position and shows a warning

  @SC-03 @US-20 @FR-52
  Scenario: A search without Turkish letters finds a place
    When she searches for "suleymaniye"
    Then the results include "Süleymaniye Camii"
    And places already in her route are not offered

  @SC-03 @US-19 @FR-53
  Scenario: A place added by hand stays after a text edit
    Given she added "Süleymaniye Camii" to day 2
    When she sends the edit request "Make the trip 4 days"
    Then "Süleymaniye Camii" is still in the route

  @SC-03 @US-20 @FR-50
  Scenario: The remove control of the last visit of a day is disabled
    Given day 3 of her route has one visit
    When she views day 3
    Then the remove control of that visit is disabled

  @SC-03 @US-20 @FR-50
  Scenario: The API rejects removing the last visit of a day
    Given day 3 of her route has one visit
    When a request to remove that visit is sent to the API
    Then the request is rejected
    And day 3 still has that visit
