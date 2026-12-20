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
  Scenario: A leg gets a public transport suggestion where one exists
    Given Caner's route goes by car from "Hagia Sophia" to "Galata Tower" on Saturday
    And the transit source finds tram T1 from "Gülhane" to "Karaköy", 3 stops, 26 minutes with the walks
    When Caner opens the route
    Then the route is shown without waiting for the suggestion
    And the leg shows T1 from "Gülhane" to "Karaköy", 3 stops, about 26 minutes
    And the ride's path is drawn on the map in the colour of T1, with the credit "via Google"

  @SC-11 @US-26 @FR-69
  Scenario: Suggestions do not change the route
    Given Caner's route has public transport suggestions
    When Caner opens the route
    Then its order, times, travel legs, costs and warnings are the same as without them

  @SC-11 @US-26 @FR-69
  Scenario Outline: A leg without a suggestion says why
    Given the transit source <answer> for a leg of Caner's route
    When Caner opens the route
    Then that leg shows "<notice>"
    And the route with its walking and driving times stays as it is

    Examples:
      | answer                      | notice                                        |
      | does not answer             | Public transport did not answer for this leg  |
      | finds no connection         | No public transport connection for this leg   |
      | is not shorter than walking | Walking is as fast as public transport here   |
      | has reached its limit       | Today's public transport lookups are used up  |

  @SC-11 @US-26 @FR-69
  Scenario: Public transport information is not available
    Given the transit source answers for none of the legs of Caner's route
    When Caner opens the route
    Then Caner is told once that public transport information is not available
    And the route with its walking and driving times stays as it is

  @SC-11 @US-26 @FR-69
  Scenario: A leg asked for a short time before comes from the cache
    Given Caner opened his route a few minutes ago
    When he opens it again
    Then no new request is sent to the transit source
