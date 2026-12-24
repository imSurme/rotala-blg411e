Feature: Optional extensions
  Built only if pulled in from the effort reserve (T-12 to T-14, UC-12 to UC-14).

  @SC-09 @US-27 @FR-70
  Scenario: A museum card is chosen when it is cheaper
    Given a museum card costs 2000 TL and covers "Museum D", "Museum E" and "Museum F"
    And Elena's route visits all three, with single tickets of 900, 800 and 700 TL for a foreign visitor
    When the route is validated
    Then the budget uses the museum card at 2000 TL
    And Elena sees that the card saves her 400 TL

  @SC-09 @US-27 @FR-70
  Scenario Outline: Single tickets are kept when the card is not cheaper
    Given a museum card costs 2000 TL and covers "Museum D" and "Museum E"
    And Elena's route visits both, with single tickets of <first> and <second> TL for a foreign visitor
    When the route is validated
    Then the budget uses the single tickets, <total> TL together, and no card
    And Elena sees both prices and no saving

    Examples:
      | first | second | total |
      | 900   | 800    | 1700  |
      | 1200  | 800    | 2000  |

  @SC-09 @US-27 @FR-70
  Scenario Outline: A card for one covered museum is used only when it is cheaper
    Given the MüzeKart costs 300 TL and covers "Museum G"
    And Caner's route visits "Museum G", with a single ticket of <ticket> TL for a Turkish citizen, and no other covered museum
    When the route is validated
    Then the budget uses <option> at <cost> TL
    And Caner sees <comparison>

    Examples:
      | ticket | option            | cost | comparison                          |
      | 2250   | the MüzeKart      | 300  | that the MüzeKart saves him 1950 TL |
      | 300    | the single ticket | 300  | no comparison                       |
      | 200    | the single ticket | 200  | no comparison                       |

  @SC-09 @US-27 @FR-70
  Scenario: A museum that opens only with the MüzeKart adds one card
    Given the MüzeKart costs 300 TL and covers "Museum G", "Museum H" and "Museum J"
    And "Museum G" and "Museum H" sell no single ticket to Turkish citizens
    And Caner's route visits all three, with a single ticket of 200 TL for "Museum J"
    When the route is validated
    Then the budget uses the MüzeKart once, at 300 TL, for all three visits
    And Caner sees that a part of his route needs the card, without a saving

  @SC-09 @US-27 @FR-70
  Scenario: A palace ticket pays for its second museum before the card is compared
    Given the ticket of "Dolmabahçe Palace" also pays for the "Painting Museum"
    And the MüzeKart costs 300 TL and covers the "Painting Museum" and "Beylerbeyi Palace"
    And Caner's route visits all three, with single tickets of 250, 200 and 200 TL for a Turkish citizen
    When the route is validated
    Then the budget uses the single tickets of the two palaces, 450 TL together, and no card
    And Caner sees that the "Painting Museum" is included in the ticket of "Dolmabahçe Palace"

  @SC-09 @US-27 @FR-70
  Scenario Outline: The ticket of Topkapı Palace pays for Hagia Irene on the same day only
    Given Elena's route visits "Topkapı Palace" on day 1 and "Hagia Irene" on day <day>
    And their single tickets cost 2750 and 1050 TL for a foreign visitor
    When the route is validated
    Then the admissions in the budget are <cost> TL

    Examples:
      | day | cost |
      | 1   | 2750 |
      | 2   | 3800 |

  @SC-09 @US-27 @FR-35 @FR-70
  Scenario Outline: A card-only visit without a price makes the total a lower bound
    Given "Museum G" opens for Turkish citizens only with the MüzeKart
    And Caner's route visits "Museum G"
    And <reason>
    When the route is validated
    Then the admission of "Museum G" is unknown and the budget has no MüzeKart
    And Caner sees "at least" before the total and that the cost of this visit is not known

    Examples:
      | reason                             |
      | the visit starts at 19:00          |
      | the MüzeKart has no official price |

  @SC-09 @US-27 @FR-35 @FR-70
  Scenario: A late card-only visit does not hide the comparison of the other museums
    Given the MüzeKart costs 300 TL and covers "Museum G", "Museum H" and "Museum J"
    And "Museum G" opens for Turkish citizens only with the MüzeKart
    And Caner's route visits "Museum H" and "Museum J" by day, with single tickets of 1100 and 1000 TL, and "Museum G" at 19:00
    When the route is validated
    Then the budget uses the MüzeKart at 300 TL for "Museum H" and "Museum J"
    And Caner sees that the card saves him 1800 TL, and "at least" before the total

  @SC-09 @US-27 @FR-70
  Scenario: The MuseumPass starts on its best day on a seven-day trip
    Given the MuseumPass İstanbul costs 2000 TL, is valid for 5 calendar days and covers "Museum D", "Museum E" and "Museum F"
    And Elena's seven-day route visits "Museum D" on day 1, "Museum E" and "Museum F" on day 7 and free places on the other days
    And the three museums have single tickets of 100, 1500 and 1200 TL for a foreign visitor
    When the route is validated
    Then the budget uses the single ticket of "Museum D" and the card, 2100 TL together
    And Elena sees that she buys the card on day 7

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
