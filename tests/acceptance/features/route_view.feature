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

  @SC-01 @US-14 @FR-37
  Scenario Outline: Every meal break suggests a local dish of the budget level
    Given Elena's 2-day route at the "<level>" level has a lunch and a dinner break on each day
    When she opens the route
    Then every lunch and dinner break shows a dish from the team's list for the "<level>" level

    Examples:
      | level     |
      | economy   |
      | mid_range |
      | high      |

  @SC-01 @US-14 @FR-37
  Scenario: A suggestion names a dish of the area, never a restaurant or a price
    Given day 1 of Elena's route at the "mid_range" level has lunch right after Topkapı Palace
    When she opens day 1
    Then the lunch break shows "Dish to try: fish sandwich"
    And the lunch break still costs the mid-range lunch estimate

  @SC-01 @US-14 @FR-37
  Scenario: No dish is suggested on two days in a row
    Given Elena's 3-day route visits the Historic Peninsula on every day
    When she opens the route
    Then no dish of a day is suggested again on the next day

  @SC-01 @US-14 @FR-37 @FR-51
  Scenario: After an edit every day still has one lunch and one dinner, each with a dish
    Given Elena's 2-day route has a lunch and a dinner break on each day
    When she moves a visit
    Then every day still has exactly one lunch break and one dinner break
    And each of them shows a dish

  @SC-01 @US-14 @FR-37 @NFR-31
  Scenario: The dish is shown in the chosen language
    Given the lunch break of Elena's route suggests "balık ekmek"
    When she switches the language to Turkish
    Then the lunch break shows "Önerilen lezzet: balık ekmek"

  @SC-04 @US-30 @FR-81
  Scenario: A place marked as visited on the phone is marked on every device
    Given Elena's saved route visits "Galata Tower" and "Pera Museum"
    When she marks "Galata Tower" as visited on her phone
    And she opens the route on another device
    Then "Galata Tower" is shown as visited and "Pera Museum" is not
    And the times, the costs and the version of the route are the same as before

  @SC-01 @US-12 @FR-24 @NFR-31
  Scenario: The explanations are shown in the chosen language
    Given Elena's route was planned in English, with an explanation for each visit
    When she switches the language to Turkish
    Then every visit shows its explanation in Turkish
    And opening the route in Turkish again asks the LLM for nothing
    And the times, the costs and the version of the route are the same as before
