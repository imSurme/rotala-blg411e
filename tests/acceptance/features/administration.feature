Feature: Administration
  An administrator takes a temporarily closed place out of planning (T-02, UC-11).

  @SC-07 @US-06 @US-23 @FR-65 @FR-60
  Scenario: A deactivated place is no longer planned and is flagged in saved routes
    Given Zeynep is logged in as an administrator
    And Elena's saved route contains "Museum B"
    When Zeynep deactivates "Museum B" through the API
    Then "Museum B" is not selected as a candidate for new routes
    And the place search does not find "Museum B"
    And Elena's saved route shows "This place is currently not available" at "Museum B"

  @SC-07 @US-06 @FR-16
  Scenario: A traveler cannot use administrator operations
    Given Caner is logged in as a traveler
    When he tries to deactivate a place
    Then the request is refused (HTTP 403)

  @SC-07 @US-06 @FR-65 @FR-06
  Scenario: A later data load keeps a deactivated place inactive
    Given Zeynep deactivated "Museum B" through the API
    And the place data still lists "Museum B" as open
    When the data maintainer loads the place data again
    Then "Museum B" is still inactive
    And the load report counts one place kept inactive for an administrator
