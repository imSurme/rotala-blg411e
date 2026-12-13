Feature: Saved routes
  A traveler keeps routes in the account and finds them on any device (T-09, UC-07).

  @SC-04 @US-23 @US-24 @FR-59 @FR-60
  Scenario: Elena saves her route and opens it on her phone
    Given Elena is logged in and has a draft route
    And she has no other saved route
    When she saves it with the title "Cultural Istanbul"
    And later logs in on her phone and opens "My routes"
    Then "Cultural Istanbul" is listed under the saved routes
    And opening it shows the same stops, costs and explanations

  @SC-04 @US-24 @FR-60
  Scenario: Saved routes are listed with the most recently changed first
    Given Elena's saved route "Old plan" was last changed on 2026-11-20 and "Cultural Istanbul" on 2026-12-01
    When she opens "My routes"
    Then "Cultural Istanbul" is listed before "Old plan"

  @SC-04 @US-23 @FR-63
  Scenario: A change from an outdated tab is rejected
    Given Elena has her route open in two browser tabs at version 3
    And she removes a visit in the first tab, so the route is at version 4
    When she moves a visit in the second tab
    Then the change is rejected with "This route was changed elsewhere. Reload to see the latest version."
    And the route stays at version 4

  @SC-04 @US-23 @FR-64
  Scenario: Old drafts are deleted at the next generation, saved routes are kept
    Given Elena has a draft unchanged for 8 days, a draft unchanged for 6 days and a saved route unchanged for 30 days
    When any traveler generates a new route
    Then the draft unchanged for 8 days no longer exists
    And the draft unchanged for 6 days and the saved route still exist

  @SC-04 @US-24 @FR-62
  Scenario: Cancelling the confirmation keeps a saved route
    Given Elena has the saved route "Old plan"
    When she chooses to delete "Old plan" and cancels the confirmation
    Then "Old plan" is still in her list

  @SC-04 @US-24 @FR-62
  Scenario: Confirming the deletion deletes a saved route
    Given Elena has the saved route "Old plan"
    When she chooses to delete "Old plan" and confirms
    Then "Old plan" is no longer in her list

  @SC-04 @US-24 @FR-62
  Scenario: Confirming the deletion deletes a draft
    Given Elena has a draft route
    When she chooses to delete the draft and confirms
    Then the draft is no longer in her list of drafts
