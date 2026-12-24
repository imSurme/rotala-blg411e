Feature: Accounts and access control
  Guests register and log in; travelers reach only their own routes (T-02, UC-01, UC-02).

  @SC-01 @US-05 @FR-08 @FR-09
  Scenario: A guest registers and is logged in as a traveler
    Given no account exists for "elena@example.com"
    When a guest registers with e-mail "Elena@Example.com" and password "correct horse battery"
    Then an account for "elena@example.com" with role "traveler" exists
    And the new user is logged in

  @SC-01 @US-05 @FR-09 @NFR-12
  Scenario Outline: A registration with an extra field is rejected
    When a guest registers with e-mail "mallory@example.com", a valid password and the extra field "<field>" set to "<value>"
    Then the registration is rejected as invalid
    And no account exists for "mallory@example.com"

    Examples:
      | field    | value |
      | role     | admin |
      | nickname | mal   |

  @SC-01 @US-05 @US-07 @FR-10
  Scenario: An e-mail address can have only one account
    Given an account exists for "elena@example.com"
    When a guest registers with e-mail "ELENA@example.com" and a valid password
    Then the registration is rejected
    And the e-mail field says "An account with this e-mail address already exists"

  @SC-01 @US-05 @FR-10 @NFR-09
  Scenario: A common password is rejected
    Given "password123" is in the list of common passwords
    When a guest registers with e-mail "new@example.com" and password "password123"
    Then the registration is rejected
    And the password field says that the password is too common

  @SC-04 @US-05 @FR-12
  Scenario Outline: A failed login does not reveal which value was wrong
    Given an account exists for "elena@example.com" with password "correct horse battery"
    When someone logs in with e-mail "<email>" and password "<password>"
    Then the login is rejected with the message "E-mail address or password is incorrect"

    Examples:
      | email              | password              |
      | elena@example.com  | wrong password 123    |
      | nobody@example.com | correct horse battery |

  @SC-04 @US-05 @FR-11
  Scenario: An access token expires after 60 minutes
    Given Elena logged in at 10:00
    And she has a draft route
    When she opens "My routes" at 11:01
    Then she is asked to log in again
    And after logging in she finds her draft route under "My routes"

  @SC-04 @US-07 @FR-13
  Scenario: After logging out, the routes need a new login
    Given Elena is logged in
    When she logs out
    And she opens "My routes"
    Then she is asked to log in
    And the browser no longer holds her access token

  @SC-04 @US-05 @FR-14
  Scenario: Route operations need a login
    When a request to list saved routes is sent without an access token
    Then the request is rejected as unauthenticated (HTTP 401)

  @SC-04 @US-05 @FR-15
  Scenario: A traveler cannot open another traveler's route
    Given Elena owns the saved route "Cultural Istanbul"
    And Caner is logged in
    When Caner requests that route by its identifier
    Then the answer is "route not found" (HTTP 404)

  @SC-04 @US-05 @FR-17
  Scenario: Deleting the account deletes the traveler's routes and access
    Given Elena is logged in with an access token issued at 10:00
    And she has two saved routes and one draft
    When she deletes her account at 10:05 and confirms it with her password
    Then her account no longer exists
    And none of her routes exists
    And a request with the token issued at 10:00 is rejected as unauthenticated (HTTP 401)

  @SC-04 @US-28 @FR-72
  Scenario: The account page shows each place of the saved routes once
    Given Elena's saved routes "Cultural Istanbul" and "Spring visit" both contain "Galata Tower"
    And her draft contains "Pera Museum"
    When she opens the account page
    Then the map of her places shows "Galata Tower" once
    And it does not show "Pera Museum"

  @SC-04 @US-28 @FR-73 @FR-29
  Scenario: The account page shows what is left of today's limits
    Given Elena has generated 3 of 5 routes and sent 43 of 50 assistant messages today
    When she opens the account page
    Then it shows that 2 routes and 7 messages are left today

  @SC-04 @US-28 @FR-74 @FR-67
  Scenario: The account page lists only the traveler's own reviews
    Given Elena reviewed "Galata Tower" with 4 stars
    And Caner reviewed "Galata Tower" with 1 star
    When Elena opens the account page
    Then it lists her review with 4 stars and not Caner's
    And after she deletes it there, the list is empty

  @SC-04 @US-28 @FR-75 @NFR-15
  Scenario: A traveler downloads their own data
    Given Elena has the saved route "Cultural Istanbul" and a review of "Galata Tower"
    And Caner has the saved route "Caner's weekend"
    When Elena downloads her data
    Then the file contains her e-mail address, her route and her review
    And it contains neither her password hash nor anything of Caner's

  @SC-04 @US-28 @FR-76 @FR-13
  Scenario: Changing the password logs out the other devices
    Given Elena is logged in on her phone and on a computer in the hotel
    When she changes her password on her phone and enters the current one
    Then she stays logged in on her phone
    And a request from the computer is rejected as unauthenticated (HTTP 401)
    And only the new password logs her in

  @SC-04 @US-29 @FR-77
  Scenario: Trip preferences are kept for the next trip
    Given Elena saved the pace "relaxed" and the interest "museums" as her preferences
    When she logs in on another device and opens the trip form
    Then the form starts with the pace "relaxed" and the interest "museums"

  @SC-04 @US-29 @FR-78
  Scenario: A favorite that is no longer active is marked
    Given "Galata Tower" and "Pera Museum" are favorites of Elena
    And an administrator deactivated "Pera Museum"
    When she opens the account page
    Then both favorites are listed
    And only "Galata Tower" can be put into a new trip
