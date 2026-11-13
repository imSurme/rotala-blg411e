Feature: Route generation
  Candidates come from the database; the LLM chooses and orders them; Rotala checks the answer (T-04, UC-03).

  @SC-01 @US-09 @US-12 @FR-18 @FR-24 @FR-25 @FR-27 @NFR-27
  Scenario: Elena gets a 3-day route made only of database places
    Given Elena is logged in
    And she requests 3 days from 2026-12-26 with budget 15000 TL, level "mid-range", pace "relaxed", visitor type "foreign visitor", interests "museum" and "palace", and a hotel in Sultanahmet
    When the route is generated
    Then the route has 3 days
    And every visit is a candidate place from the database
    And no place appears twice
    And every visit has an explanation of at most 200 characters
    And the route is stored as a draft owned by Elena

  @SC-01 @US-10 @FR-22
  Scenario: Candidates match the chosen interests
    Given the test database has 80 active places whose main or extra category is "museum" or "palace"
    When candidates are selected for the interests "museum" and "palace"
    Then between 30 and 60 candidates are returned
    And every candidate has "museum" or "palace" as its main or extra category

  @SC-01 @US-10 @FR-22
  Scenario: Fewer matching places than trip days give no route
    Given Elena is logged in
    And the test database has only 2 active places with the category "market"
    When she requests a 3-day trip with the only interest "market"
    Then no route is generated
    And she is asked to choose more interests or fewer days

  @SC-02 @US-10 @FR-23
  Scenario: A removed place is never a candidate again
    Given Caner removed "Galata Tower" from his route
    When candidates are selected for his route again
    Then "Galata Tower" is not among the candidates

  @SC-05 @US-12 @FR-29
  Scenario: The daily limit of route generations is reached
    Given Caner is logged in
    And the daily limit is set to 2 route generations per traveler
    And he has generated 2 routes today
    When he requests another route
    Then no route is generated
    And he is told that he can generate routes again after midnight, Istanbul time

  @SC-08 @US-12 @FR-25
  Scenario: Invalid LLM answers are retried and then replaced by Rotala's own ordering
    Given the LLM answers every request with a place that is not a candidate
    When Elena's route is generated
    Then the LLM was asked 3 times in total
    And the route is built by Rotala's own ordering of the candidates
    And Elena sees "Explanations are not available for this route"

  @SC-01 @US-12 @FR-24 @FR-25
  Scenario: An LLM day with more than 13 visits is not accepted
    Given the LLM first answers with a day of 14 visits and then with a valid route
    When Elena's route is generated
    Then the first answer is rejected and the LLM is asked again with the error
    And no day of the route has more than 13 visits

  @SC-08 @US-11 @FR-26 @NFR-04
  Scenario: The fallback provider is used when the main provider is rate-limited
    Given the main LLM provider answers with a rate-limit error
    And the fallback provider answers with a valid route
    When Elena's route is generated
    Then the route comes from the fallback provider
    And Elena sees her route without an error message

  @SC-08 @US-11 @FR-26 @NFR-04
  Scenario: A route is still produced when both providers fail
    Given both LLM providers time out
    When Elena's route is generated
    Then the route is built by Rotala's own ordering of the candidates
    And it passes the same checks as any other route
    And Elena sees "Explanations are not available for this route"
