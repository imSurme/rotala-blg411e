Feature: Validation, optimization and repair
  Every route is checked against opening hours, budget, travel times and daily load, and repaired where possible (T-05, UC-08).

  @SC-01 @US-14 @US-15 @FR-34 @FR-39
  Scenario: No place is planned on a day it is closed
    Given Topkapı Palace is closed on Tuesdays and its last entry is 16:00
    And the LLM plans Topkapı Palace on Tuesday 2026-12-29, day 1 of Elena's 2-day route
    When the route is validated and repaired
    Then Topkapı Palace is not planned on Tuesday 2026-12-29
    And no visit of the route is classified as closed

  @SC-01 @US-14 @FR-34
  Scenario: A visit must fit inside one opening interval
    Given "Museum C" is open 09:00–12:00 and 13:00–17:00 on Wednesdays and a visit takes 90 minutes
    When a visit to "Museum C" on Wednesday 2026-12-30 is planned to arrive at 11:00
    Then the visit is classified as closed

  @SC-01 @US-14 @FR-34 @FR-42
  Scenario: Unknown opening hours give a warning, not a closed visit
    Given the place "Small Gallery" has no opening hours and its category has no default
    When a route that visits "Small Gallery" is validated
    Then the visit is classified as unknown, not closed
    And the stop has the warning for unknown opening hours

  @SC-05 @US-14 @FR-35 @NFR-28
  Scenario Outline: The fee for the traveler's visitor type is used
    Given the test museum "Museum A" charges 20.00 EUR to foreign visitors and 300.00 TL to Turkish citizens
    And the euro rate is set to 40.00 TL
    When a route for a "<visitor type>" visits "Museum A"
    Then the cost of that visit is <cost> TL

    Examples:
      | visitor type    | cost   |
      | foreign visitor | 800.00 |
      | Turkish citizen | 300.00 |

  @SC-01 @US-14 @FR-35 @FR-42
  Scenario Outline: An unknown fee makes the total a lower bound
    Given Elena's 1-day route has a budget of 3000 TL
    And its known costs add up to <known> TL and one visit has an unknown fee
    When the route is recalculated after a manual edit
    Then the total cost is shown as "at least <known> TL"
    And the route has only the budget warning "<warning>"
    And the route is not shown as within budget

    Examples:
      | known | warning                 |
      | 2800  | budget check incomplete |
      | 3200  | budget exceeded         |

  @SC-01 @US-14 @FR-36
  Scenario: No day is planned beyond the daily load of the pace
    Given the daily load limit for the pace "relaxed" is 300 minutes
    And the LLM plans 380 minutes of visits and travel on day 1 of Elena's relaxed route
    And shorter candidates that pass all checks are available
    When the route is validated and repaired
    Then no day has more than 300 minutes of visits and travel

  @SC-01 @US-15 @FR-38
  Scenario: Reordering a day does not increase its travel time
    Given the LLM ordered day 1 of Elena's route with a total travel time of 95 minutes
    When the route is validated and optimized
    Then day 1 has the same visits
    And its total travel time is at most 95 minutes
    And no visit of day 1 is closed

  @SC-01 @US-14 @FR-37
  Scenario: Every day has a lunch and a dinner break with the estimates of the budget level
    Given the meal estimates for "mid-range" are 800 TL for lunch and 1200 TL for dinner
    When a 3-day route at the "mid-range" level is generated
    Then each day has a lunch break starting between 12:00 and 14:00 and a dinner break starting between 18:00 and 20:00
    And each lunch break costs 800 TL and each dinner break 1200 TL

  @SC-01 @US-14 @FR-37
  Scenario: Validating a route again does not add meal breaks
    Given day 1 of Elena's route has one lunch break and one dinner break
    When the route is validated again
    Then day 1 still has exactly one lunch break and one dinner break

  @SC-01 @US-13 @FR-32 @NFR-04
  Scenario: Travel times are estimated when the routing service is down
    Given the routing service does not answer
    When Elena's route is validated
    Then every leg without a stored travel time is marked as estimated
    And the route is shown without an error message

  @SC-05 @US-15 @FR-39
  Scenario: A route over budget is repaired with free places
    Given the economy estimates for meals and transport add up to 1050 TL per day
    And Caner's 2-day trip at the economy level has a budget of 3000 TL
    And his generated route costs 3250 TL because of a paid tower
    And free candidates that pass all checks are available
    When the route is validated and repaired
    Then the total cost is at most 3000 TL
    And the route has no "budget exceeded" warning

  @SC-05 @US-15 @FR-40
  Scenario: A budget that cannot be met gives a warning
    Given the economy estimates for meals and transport add up to 1050 TL per day
    And Caner's 2-day trip at the economy level has a budget of 1500 TL
    When the route is validated and repaired
    Then the route keeps its meal breaks
    And it shows "Your budget does not cover the meal and transport estimates"

  @SC-01 @US-15 @FR-41
  Scenario: A required place that is closed on every trip day is reported
    Given Elena added Topkapı Palace by hand to her 1-day trip on Tuesday 2026-12-29
    When she sends the edit request "Lower the budget to 5000 TL"
    Then Topkapı Palace is not in the timeline
    And it is still one of her required places
    And she sees "Topkapı Palace is closed on Tuesday, 29 December"

  @SC-01 @US-10 @US-15 @FR-23 @FR-41
  Scenario: A required place that is no longer active is reported, not planned
    Given Elena added "Museum B" to her route by hand
    And "Museum B" has been deactivated since then
    When she sends the edit request "Lower the budget to 12000 TL"
    Then "Museum B" is not in the timeline
    And it is still one of her required places
    And she is told that "Museum B" is currently not available

  @SC-01 @US-15 @FR-39 @FR-40
  Scenario: A full day gives a visit to a day with room so that lunch is in its window
    Given day 2 has visits until after 14:00, so lunch can only start after its window
    And day 1 has room and one of day 2's places is open on day 1
    When the route is repaired
    Then that place is planned on day 1
    And lunch on day 2 starts inside its window
    And no visit is removed

  @SC-01 @US-13 @FR-33 @FR-36
  Scenario: A car ride counts the extra minutes
    Given a leg that is too long to walk and takes 12 minutes by car
    And the extra time per car ride is 10 minutes
    When the route is validated
    Then the leg takes 22 minutes
