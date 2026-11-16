Feature: Optional extensions
  Built only if pulled in from the effort reserve (T-12 to T-14, UC-12 to UC-14).

  @SC-09 @US-27 @FR-70
  Scenario: A museum card is chosen when it is cheaper
    Given a museum card costs 2000 TL and covers "Museum D", "Museum E" and "Museum F"
    And Elena's route visits all three, with single tickets of 900, 800 and 700 TL for a foreign visitor
    When the route is validated
    Then the budget uses the museum card at 2000 TL
    And Elena sees that the card saves her 400 TL

  @SC-10 @US-25 @FR-67
  Scenario: Anyone can read reviews
    Given "Pierre Loti Hill" has two reviews with ratings 4 and 5
    When a guest opens "Pierre Loti Hill"
    Then the guest sees both reviews and the average rating 4.5

  @SC-10 @US-25 @FR-67
  Scenario: Writing a review needs a login
    When a guest tries to write a review of "Pierre Loti Hill"
    Then the request is rejected as unauthenticated (HTTP 401)

  @SC-11 @US-26 @FR-69
  Scenario: Transit times fall back to walking and driving
    Given Caner turned on public transport for Saturday
    And the transit source does not answer
    When his route is validated
    Then Saturday's legs use walking and driving times
    And Caner is told that public transport times are not available
