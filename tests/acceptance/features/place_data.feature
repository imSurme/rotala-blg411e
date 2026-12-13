Feature: Place data
  The data maintainer collects, loads and checks the places (T-01, UC-09, UC-10).

  @SC-06 @US-01 @US-02 @FR-01 @FR-02
  Scenario: The loaded database has at least 300 active places across all eight categories
    Given the collected places have been cleaned and loaded
    When the data maintainer checks the loaded place database
    Then at least 300 active Istanbul places are stored
    And each of the eight categories has at least one active place

  @SC-06 @US-02 @FR-06
  Scenario: Loading the same data twice creates no duplicates
    Given the loader has loaded the collected places once
    When the data maintainer runs the loader again on the same files
    Then the number of places is unchanged
    And no place is listed twice

  @SC-06 @US-02 @FR-06
  Scenario: A place missing from a complete run is deactivated
    Given "Old Pavilion" was loaded before with the category "park"
    And the collection of every category succeeded in this run
    When the data maintainer loads the data of this run, in which "Old Pavilion" is missing
    Then "Old Pavilion" is inactive and still exists

  @SC-06 @US-02 @FR-06
  Scenario: A place missing from an incomplete run stays active
    Given "Grand Bazaar" was loaded before with the category "market"
    And the collection of the category "market" failed in this run
    When the data maintainer loads the data of this run, in which "Grand Bazaar" is missing
    Then "Grand Bazaar" is still active
    And the report says that the category "market" is incomplete

  @SC-06 @US-03 @FR-03 @FR-05
  Scenario: The top 100 places have checked data with sources
    When the checked data of the top 100 places has been loaded
    Then each of them has opening hours with a source URL and a check date wherever an official page publishes them
    And the other opening hours are marked "osm", "default" or "unknown", without a source URL
    And each of their fees has a source URL and a check date, or is marked "osm", "default", "synthetic" or "unknown"
    And no fee marked "osm", "default", "synthetic" or "unknown" is marked "verified"

  @SC-06 @US-04 @FR-07 @NFR-30
  Scenario: The Google check lists differences without storing Google data
    Given the stored hours of "Place X" are Tuesday to Sunday 09:00–17:00
    And Google Places reports Monday to Sunday 09:00–19:00 for "Place X"
    When the data maintainer runs the Google check for "Place X"
    Then "Place X" is listed as "hours differ"
    And nothing from Google Places is written to the database
