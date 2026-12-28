# Tests of the equivalence classes

The 66 inputs of [§2.3.1](../TestSpec.md) of the Test Specification have 250 classes, listed here with a test for each,
and with a test for each boundary value. Every class and every value has at least one.

The pytest and Vitest tests named here all passed on the product code of `v1.0.0` (RUN-01, RUN-02, RUN-14, RUN-18, RUN-19); `results.md` has the
results of the browser tests (`tests/e2e/`). "(n cases)" means all cases of a parametrized test. A test can cover several rows,
when it sends several values.

## Accounts and administration

| Input | Class or boundary value | Tests |
|---|---|---|
| New password (NFR-08, NFR-09, FR-10, FR-76) | V1: 8–128 characters | `tests/integration/backend/auth/test_register.py::test_register_password_of_8_to_128_characters_is_accepted[8]` |
|  | I1: missing | `tests/integration/backend/auth/test_register.py::test_register_without_a_text_value_is_rejected_on_that_field[missing-password]` |
|  | I2: not text | `tests/integration/backend/auth/test_register.py::test_register_without_a_text_value_is_rejected_on_that_field[number-password]` |
|  | I3: under 8 | `tests/integration/backend/auth/test_register.py::test_register_password_of_7_or_129_characters_is_rejected[7-string_too_short-This password is too short: use at least 8 characters]` |
|  | I4: over 128 | `tests/integration/backend/auth/test_register.py::test_register_password_of_7_or_129_characters_is_rejected[129-string_too_long-This password is too long: use at most 128 characters]` |
|  | I5: common | `tests/integration/backend/auth/test_register.py::test_register_common_password_is_rejected_on_the_password_field` (2 cases) |
|  | 7 | `tests/integration/backend/auth/test_register.py::test_register_password_of_7_or_129_characters_is_rejected[7-string_too_short-This password is too short: use at least 8 characters]` |
|  | 8 | `tests/integration/backend/auth/test_register.py::test_register_password_of_8_to_128_characters_is_accepted[8]` |
|  | 9 | `tests/integration/backend/auth/test_register.py::test_register_password_of_8_to_128_characters_is_accepted[9]` |
|  | 127 | `tests/integration/backend/auth/test_register.py::test_register_password_of_8_to_128_characters_is_accepted[127]` |
|  | 128 | `tests/integration/backend/auth/test_register.py::test_register_password_of_8_to_128_characters_is_accepted[128]` |
|  | 129 | `tests/integration/backend/auth/test_register.py::test_register_password_of_7_or_129_characters_is_rejected[129-string_too_long-This password is too long: use at most 128 characters]` |
| E-mail (FR-10, BR-09) | V1: valid, new, up to 254 characters | `tests/acceptance/test_SC01_accounts.py::test_SC01_a_guest_registers_and_is_logged_in_as_a_traveler` |
|  | I1: missing | `tests/integration/backend/auth/test_register.py::test_register_without_a_text_value_is_rejected_on_that_field[missing-email]` |
|  | I2: not text | `tests/integration/backend/auth/test_register.py::test_register_without_a_text_value_is_rejected_on_that_field[number-email]` |
|  | I3: wrong format | `tests/integration/backend/auth/test_register.py::test_register_invalid_email_is_rejected_on_the_email_field`, `tests/unit/backend/auth/test_auth_schemas.py::test_invalid_emails` (11 cases) |
|  | I4: over 254 | `tests/unit/backend/auth/test_auth_schemas.py::test_invalid_emails[email10]` |
|  | I5: has an account | `tests/integration/backend/auth/test_register.py::test_register_duplicate_email_in_any_case_is_rejected_on_the_email_field` (3 cases) |
|  | 253 | `tests/unit/backend/auth/test_auth_schemas.py::test_email_of_at_most_254_characters_is_accepted[253]` |
|  | 254 | `tests/unit/backend/auth/test_auth_schemas.py::test_email_of_at_most_254_characters_is_accepted[254]` |
|  | 255 | `tests/unit/backend/auth/test_auth_schemas.py::test_invalid_emails[email10]` |
| Other fields (FR-09, NFR-12) | V1: none | `tests/acceptance/test_SC01_accounts.py::test_SC01_a_guest_registers_and_is_logged_in_as_a_traveler` |
|  | I1: `role` | `tests/integration/backend/auth/test_register.py::test_register_with_an_extra_field_is_rejected_and_creates_no_account[role-admin]` |
|  | I2: any other | `tests/integration/backend/auth/test_register.py::test_register_with_an_extra_field_is_rejected_and_creates_no_account[nickname-mal]` |
| Credentials (FR-11, FR-12) | V1: match an active account | `tests/integration/backend/auth/test_login.py::test_login_returns_a_token_valid_for_60_minutes` |
|  | I1: missing | `tests/unit/backend/auth/test_auth_schemas.py::test_login_needs_both_values_as_text[body0-error0]`, `tests/unit/backend/auth/test_auth_schemas.py::test_login_needs_both_values_as_text[body1-error1]` |
|  | I2: not text | `tests/unit/backend/auth/test_auth_schemas.py::test_login_needs_both_values_as_text[body2-error2]`, `tests/unit/backend/auth/test_auth_schemas.py::test_login_needs_both_values_as_text[body3-error3]` |
|  | I3: empty | `tests/unit/backend/auth/test_auth_schemas.py::test_login_limits[body0-error0]`, `tests/unit/backend/auth/test_auth_schemas.py::test_login_limits[body1-error1]` |
|  | I4: too long | `tests/unit/backend/auth/test_auth_schemas.py::test_login_limits[body2-error2]`, `tests/unit/backend/auth/test_auth_schemas.py::test_login_limits[body3-error3]` |
|  | I5: no account | `tests/integration/backend/auth/test_login.py::test_unknown_email_and_wrong_password_get_the_same_answer` |
|  | I6: wrong password | `tests/integration/backend/auth/test_login.py::test_unknown_email_and_wrong_password_get_the_same_answer` |
|  | I7: deactivated account | `tests/integration/backend/auth/test_login.py::test_inactive_account_gets_the_same_answer_as_a_wrong_password` |
|  | e-mail 0 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_limits[body0-error0]` |
|  | e-mail 1 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_accepts_lengths_next_to_its_limits[1-8]` |
|  | e-mail 2 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_accepts_lengths_next_to_its_limits[2-8]` |
|  | e-mail 253 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_accepts_lengths_next_to_its_limits[253-8]` |
|  | e-mail 254 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_accepts_lengths_next_to_its_limits[254-8]` |
|  | e-mail 255 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_limits[body2-error2]` |
|  | password 0 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_limits[body1-error1]` |
|  | password 1 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_accepts_lengths_next_to_its_limits[17-1]` |
|  | password 2 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_accepts_lengths_next_to_its_limits[17-2]` |
|  | password 127 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_accepts_lengths_next_to_its_limits[17-127]` |
|  | password 128 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_accepts_lengths_next_to_its_limits[17-128]` |
|  | password 129 | `tests/unit/backend/auth/test_auth_schemas.py::test_login_limits[body3-error3]` |
| Failed logins, same account and IP address (NFR-11) | V1: 0–9 in 15 minutes | `tests/unit/backend/auth/test_throttle.py::test_nine_failures_do_not_block` |
|  | I1: 10 or more | `tests/integration/backend/auth/test_login_throttling.py::test_the_eleventh_attempt_gets_429_with_retry_after` |
|  | 9 | `tests/unit/backend/auth/test_throttle.py::test_the_10th_failure_blocks_the_next_attempt[9-None]` |
|  | 10 | `tests/unit/backend/auth/test_throttle.py::test_the_10th_failure_blocks_the_next_attempt[10-900]` |
|  | 11 | `tests/unit/backend/auth/test_throttle.py::test_the_10th_failure_blocks_the_next_attempt[11-900]` |
| Access token (FR-11, FR-14, NFR-10) | V1: ours, under 60 minutes old | `tests/integration/backend/auth/test_current_user.py::test_valid_token_gives_its_user` |
|  | I1: missing | `tests/integration/backend/auth/test_current_user.py::test_no_authorization_header_gets_401` |
|  | I2: altered or foreign | `tests/integration/backend/auth/test_current_user.py::test_tampered_token_gets_401`, `tests/integration/backend/auth/test_current_user.py::test_token_signed_with_another_key_gets_401` |
|  | I3: 60 minutes or older | `tests/integration/backend/auth/test_current_user.py::test_expired_token_gets_401` |
|  | I4: account deleted or deactivated | `tests/integration/backend/auth/test_current_user.py::test_token_of_a_deleted_user_gets_401`, `tests/integration/backend/auth/test_current_user.py::test_token_of_an_inactive_user_gets_401` |
|  | I5: password changed since | `tests/integration/backend/auth/test_password_change.py::test_a_change_logs_out_every_other_device` |
|  | 59 | `tests/unit/backend/auth/test_tokens.py::test_token_valid_59_minutes_after_issue` |
|  | 60 | `tests/unit/backend/auth/test_tokens.py::test_token_rejected_from_60_minutes_after_issue[60]` |
|  | 61 | `tests/unit/backend/auth/test_tokens.py::test_token_rejected_from_60_minutes_after_issue[61]` |
| Role (FR-16) | V1: `admin` | `tests/integration/backend/auth/test_admin_role.py::test_an_administrator_is_allowed` |
|  | I1: `traveler` | `tests/integration/backend/auth/test_admin_role.py::test_a_traveler_gets_403` |
| Current password (FR-17, FR-76) | V1: right | `tests/acceptance/test_SC04_accounts.py::test_SC04_deleting_the_account_deletes_the_travelers_routes_and_access` |
|  | I1: missing | `tests/unit/backend/auth/test_auth_schemas.py::test_a_deletion_and_a_password_change_need_the_current_password` (2 cases) |
|  | I2: not text | `tests/unit/backend/auth/test_auth_schemas.py::test_a_deletion_and_a_password_change_need_the_current_password` (2 cases) |
|  | I3: empty | `tests/unit/backend/auth/test_auth_schemas.py::test_a_deletion_and_a_password_change_need_the_current_password` (2 cases) |
|  | I4: over 128 | `tests/unit/backend/auth/test_auth_schemas.py::test_a_deletion_and_a_password_change_need_the_current_password` (2 cases) |
|  | I5: wrong | `tests/integration/backend/auth/test_password_change.py::test_a_wrong_current_password_changes_nothing`, `tests/integration/backend/auth/test_account_deletion.py::test_a_wrong_password_keeps_the_account_and_is_not_401` |
|  | 0, 129 | `tests/unit/backend/auth/test_auth_schemas.py::test_a_deletion_and_a_password_change_need_the_current_password` (2 cases) |
|  | 1 | `tests/unit/backend/auth/test_auth_schemas.py::test_a_current_password_of_1_to_128_characters_is_accepted[1]` |
|  | 2 | `tests/unit/backend/auth/test_auth_schemas.py::test_a_current_password_of_1_to_128_characters_is_accepted[2]` |
|  | 127 | `tests/unit/backend/auth/test_auth_schemas.py::test_a_current_password_of_1_to_128_characters_is_accepted[127]` |
|  | 128 | `tests/unit/backend/auth/test_auth_schemas.py::test_a_current_password_of_1_to_128_characters_is_accepted[128]` |

## Trip planning, text edits, transit and museum card

| Input | Class or boundary value | Tests |
|---|---|---|
| Start date (FR-19, Q-80) | V1: from today (Istanbul) | `tests/unit/backend/test_trip_request.py::test_a_later_start_date_is_accepted` |
|  | I1: missing | `tests/unit/backend/test_trip_request.py::test_an_empty_required_field_is_missing[left out-start_date]` |
|  | I2: wrong type | `tests/unit/backend/test_trip_request.py::test_a_start_date_that_is_not_text_is_rejected[20261218]` |
|  | I3: wrong format | `tests/unit/backend/test_trip_request.py::test_a_start_date_must_be_written_yyyy_mm_dd[18.12.2026]` |
|  | I4: past | `tests/acceptance/test_SC05_trip_request.py::test_SC05_an_invalid_trip_request_is_rejected_with_a_message_for_the_field[start date]` |
|  | I5: trip ends after 9999-12-31 | `tests/unit/backend/test_trip_request.py::test_a_trip_whose_last_day_cannot_exist_is_rejected_on_the_start_date` (3 cases) |
|  | yesterday | `tests/unit/backend/test_trip_request.py::test_today_is_accepted_and_yesterday_is_rejected` |
|  | today | `tests/unit/backend/test_trip_request.py::test_today_is_accepted_and_yesterday_is_rejected` |
|  | tomorrow | `tests/unit/backend/test_trip_request.py::test_values_next_to_a_limit_are_accepted[change2]` |
|  | 7 days from 9999-12-24 | `tests/unit/backend/test_trip_request.py::test_values_next_to_a_limit_are_accepted[change3]` |
|  | 7 days from 9999-12-25 | `tests/unit/backend/test_trip_request.py::test_a_trip_that_ends_on_the_last_date_python_can_hold_is_accepted[9999-12-25-7]` |
|  | 7 days from 9999-12-26 | `tests/unit/backend/test_trip_request.py::test_a_trip_whose_last_day_cannot_exist_is_rejected_on_the_start_date[9999-12-26-7]` |
| Days (FR-19, FR-45) | V1: 1–7 | `tests/unit/backend/test_trip_request.py::test_one_and_seven_days_are_accepted[1]` |
|  | I1: missing | `tests/unit/backend/test_trip_request.py::test_an_empty_required_field_is_missing[left out-day_count]` |
|  | I2: wrong type | `tests/unit/backend/test_trip_request.py::test_days_must_be_a_whole_number[3.5]` |
|  | I3: under 1 | `tests/unit/backend/test_trip_request.py::test_days_outside_one_to_seven_are_rejected[0]` |
|  | I4: over 7 | `tests/unit/backend/test_trip_request.py::test_days_outside_one_to_seven_are_rejected[8]` |
|  | 0 | `tests/unit/backend/test_trip_request.py::test_days_outside_one_to_seven_are_rejected[0]`, `tests/unit/backend/test_llm_edit_parser.py::test_days_outside_1_to_7_change_nothing[llm_change1]` |
|  | 1 | `tests/unit/backend/test_trip_request.py::test_one_and_seven_days_are_accepted[1]`, `tests/unit/backend/test_llm_edit_parser.py::test_1_to_7_days_can_be_chosen[1]` |
|  | 2 | `tests/unit/backend/test_trip_request.py::test_values_next_to_a_limit_are_accepted[change0]`, `tests/unit/backend/test_llm_edit_parser.py::test_1_to_7_days_can_be_chosen[2]` |
|  | 6 | `tests/unit/backend/test_trip_request.py::test_values_next_to_a_limit_are_accepted[change1]`, `tests/unit/backend/test_llm_edit_parser.py::test_1_to_7_days_can_be_chosen[6]` |
|  | 7 | `tests/unit/backend/test_trip_request.py::test_one_and_seven_days_are_accepted[7]`, `tests/unit/backend/test_llm_edit_parser.py::test_1_to_7_days_can_be_chosen[7]` |
|  | 8 | `tests/unit/backend/test_trip_request.py::test_days_outside_one_to_seven_are_rejected[8]`, `tests/unit/backend/test_llm_edit_parser.py::test_days_outside_1_to_7_change_nothing[llm_change4]` |
| Budget in Turkish lira (TL) (FR-19) | V1: 0.01–99,999,999.99 | `tests/unit/backend/test_trip_request.py::test_a_positive_budget_is_accepted_as_an_exact_amount[6000-stored2]` |
|  | I1: missing | `tests/unit/backend/test_trip_request.py::test_an_empty_required_field_is_missing[left out-budget_try]` |
|  | I2: not an amount | `tests/unit/backend/test_trip_request.py::test_a_budget_that_is_not_an_amount_in_lira_is_rejected[1,000-decimal_parsing]` |
|  | I3: 0 or less | `tests/unit/backend/test_trip_request.py::test_a_budget_that_is_not_positive_is_rejected[-1500_0]` |
|  | I4: more | `tests/unit/backend/test_trip_request.py::test_a_budget_that_is_not_an_amount_in_lira_is_rejected[100000000-decimal_whole_digits]` |
|  | −0.01 | `tests/unit/backend/test_trip_request.py::test_a_budget_that_is_not_positive_is_rejected[-0.01]` |
|  | 0 | `tests/unit/backend/test_trip_request.py::test_a_budget_that_is_not_positive_is_rejected[0_0]` |
|  | 0.01 | `tests/unit/backend/test_trip_request.py::test_a_positive_budget_is_accepted_as_an_exact_amount[0.01-stored0]` |
|  | 99,999,999.98 | `tests/unit/backend/test_trip_request.py::test_values_next_to_a_limit_are_accepted[change4]` |
|  | 99,999,999.99 | `tests/unit/backend/test_trip_request.py::test_a_positive_budget_is_accepted_as_an_exact_amount[99999999.99-stored1]` |
|  | 100,000,000 | `tests/unit/backend/test_trip_request.py::test_a_budget_that_is_not_an_amount_in_lira_is_rejected[100000000-decimal_whole_digits]` |
| Interests (FR-19) | V1: 1–8 | `tests/unit/backend/test_trip_request.py::test_1_to_7_interests_are_accepted[2]` |
|  | I1: none | `tests/unit/backend/test_trip_request.py::test_no_interest_is_rejected_however_it_is_sent` (3 cases) |
|  | I2: anything else | `tests/unit/backend/test_trip_request.py::test_an_interest_that_is_not_a_category_is_rejected[beach]` |
|  | 0 | `tests/unit/backend/test_trip_request.py::test_no_interest_is_rejected_however_it_is_sent[[]]` |
|  | 1 | `tests/unit/backend/test_trip_request.py::test_1_to_7_interests_are_accepted[1]` |
|  | 2 | `tests/unit/backend/test_trip_request.py::test_1_to_7_interests_are_accepted[2]` |
|  | 7 | `tests/unit/backend/test_trip_request.py::test_1_to_7_interests_are_accepted[7]` |
|  | 8 | `tests/unit/backend/test_trip_request.py::test_all_eight_interests_are_accepted` |
| Budget level, pace (FR-18) | V1: listed | `tests/unit/backend/test_trip_request.py::test_every_option_is_accepted[budget_level]`, `tests/unit/backend/test_trip_request.py::test_every_option_is_accepted[pace]` |
|  | I1: missing | `tests/unit/backend/test_trip_request.py::test_an_empty_required_field_is_missing[left out-budget_level]`, `tests/unit/backend/test_trip_request.py::test_an_empty_required_field_is_missing[left out-pace]` |
|  | I2: anything else | `tests/unit/backend/test_trip_request.py::test_a_value_that_is_not_one_of_the_options_is_rejected[budget_level-luxury]`, `tests/unit/backend/test_trip_request.py::test_a_value_that_is_not_one_of_the_options_is_rejected[pace-fast]` |
| Visitor type, transport (FR-18, FR-69) | V1: listed | `tests/unit/backend/test_trip_request.py::test_every_option_is_accepted[visitor_type]`, `tests/unit/backend/test_trip_request.py::test_the_transport_mode_is_driving_public_transport_or_left_out` |
|  | V2: missing | `tests/unit/backend/test_trip_request.py::test_a_request_with_only_the_required_fields_is_accepted`, `tests/unit/backend/test_trip_request.py::test_the_transport_mode_is_driving_public_transport_or_left_out` |
|  | I1: anything else | `tests/unit/backend/test_trip_request.py::test_a_value_that_is_not_one_of_the_options_is_rejected[visitor_type-standard]`, `tests/unit/backend/test_trip_request.py::test_the_transport_mode_is_driving_public_transport_or_left_out` |
| Accommodation (FR-19) | V1: in Istanbul | `tests/unit/backend/test_trip_request.py::test_an_accommodation_in_istanbul_is_accepted` (2 cases) |
|  | V2: none | `tests/unit/backend/test_trip_request.py::test_a_request_with_only_the_required_fields_is_accepted` |
|  | I1: not a point | `tests/unit/backend/test_trip_request.py::test_a_coordinate_must_be_a_finite_number` (3 cases), `tests/unit/backend/test_trip_request.py::test_a_name_without_a_point_is_rejected` |
|  | I2: elsewhere | `tests/unit/backend/test_trip_request.py::test_an_accommodation_outside_istanbul_is_rejected` (2 cases) |
| Its name (FR-18, BR-09) | V1: 1–200 characters | `tests/unit/backend/test_trip_request.py::test_a_request_with_every_field_is_accepted` |
|  | V2: none | `tests/unit/backend/test_trip_request.py::test_an_accommodation_in_istanbul_is_accepted` (2 cases) |
|  | I1: not text | `tests/unit/backend/test_trip_request.py::test_an_accommodation_name_must_be_text` |
|  | I2: empty | `tests/unit/backend/test_trip_request.py::test_a_name_must_have_1_to_200_characters[   -string_too_short]` |
|  | I3: over 200 | `tests/unit/backend/test_trip_request.py::test_a_name_must_have_1_to_200_characters[name0-string_too_long]` |
|  | I4: NUL character | `tests/unit/backend/test_trip_request.py::test_a_name_must_have_1_to_200_characters[Hotel\x00Taksim-string_contains_nul]` |
|  | 0 | `tests/unit/backend/test_trip_request.py::test_a_name_must_have_1_to_200_characters[   -string_too_short]` |
|  | 1 | `tests/unit/backend/test_trip_request.py::test_an_accommodation_name_next_to_a_limit_is_accepted[1]` |
|  | 2 | `tests/unit/backend/test_trip_request.py::test_an_accommodation_name_next_to_a_limit_is_accepted[2]` |
|  | 199 | `tests/unit/backend/test_trip_request.py::test_an_accommodation_name_next_to_a_limit_is_accepted[199]` |
|  | 200 | `tests/unit/backend/test_trip_request.py::test_the_name_is_trimmed_and_may_have_200_characters` |
|  | 201 | `tests/unit/backend/test_trip_request.py::test_a_name_must_have_1_to_200_characters[name0-string_too_long]` |
| Matching places (FR-22) | V1: days–60, all used | `tests/unit/backend/test_candidates.py::test_ranking_fewer_than_30_qualifying_uses_all_of_them` |
|  | V2: over 60 | `tests/unit/backend/test_candidates.py::test_rank_all_qualifying_places_together_and_take_top_60_without_radius_tier` |
|  | I1: fewer than days | `tests/acceptance/test_SC01_route_generation.py::test_SC01_fewer_matching_places_than_trip_days_give_no_route` |
|  | 2 places for 3 days | `tests/integration/backend/generation/test_generation_api.py::test_fewer_places_than_days_get_422_without_an_llm_call_or_a_count` |
|  | 3 for 3 days | `tests/integration/backend/generation/test_generation_api.py::test_as_many_places_as_days_are_enough` |
|  | 4 for 3 days | `tests/integration/backend/generation/test_generation_api.py::test_one_place_more_than_days_is_enough_too` |
|  | 59 | `tests/unit/backend/test_candidates.py::test_at_most_the_60_best_qualifying_places_are_candidates[59-59]` |
|  | 60 | `tests/unit/backend/test_candidates.py::test_at_most_the_60_best_qualifying_places_are_candidates[60-60]` |
|  | 61 | `tests/unit/backend/test_candidates.py::test_at_most_the_60_best_qualifying_places_are_candidates[61-60]` |
| Places of one district (FR-22) | V1: up to 20 | `tests/unit/backend/test_candidates.py::test_a_district_gives_at_most_20_candidates_while_others_fill_the_list[19-19]` |
|  | V2: over 20, no others left | `tests/unit/backend/test_candidates.py::test_rank_and_select_candidates_caps_district_and_backfills_overflow` |
|  | I1: over 20, others left | `tests/unit/backend/test_candidates.py::test_rank_and_select_candidates_caps_district_and_backfills_overflow` |
|  | 19 | `tests/unit/backend/test_candidates.py::test_a_district_gives_at_most_20_candidates_while_others_fill_the_list[19-19]` |
|  | 20 | `tests/unit/backend/test_candidates.py::test_a_district_gives_at_most_20_candidates_while_others_fill_the_list[20-20]` |
|  | 21 | `tests/unit/backend/test_candidates.py::test_a_district_gives_at_most_20_candidates_while_others_fill_the_list[21-20]` |
| Place on an island (FR-22) | V1: accommodation on an island | `tests/unit/backend/test_candidates.py::test_rank_and_select_candidates_excludes_islands_and_korugan_keeps_maltepe` |
|  | V2: required place | `tests/unit/backend/test_candidates.py::test_a_required_place_on_an_island_is_a_candidate_of_a_mainland_trip` |
|  | I1: neither | `tests/unit/backend/test_candidates.py::test_rank_and_select_candidates_excludes_islands_and_korugan_keeps_maltepe` |
| Chosen places (FR-41, FR-79) | V1: 1–10 | `tests/acceptance/test_SC01_chosen_places.py::test_SC01_a_place_found_by_name_is_part_of_the_new_trip` |
|  | V2: none | `tests/integration/backend/generation/test_generation_api.py::test_a_valid_request_gets_201_with_the_stored_draft` |
|  | I1: invalid ID | `tests/integration/backend/generation/test_generation_required_places.py::test_wrong_places_get_422_without_an_llm_call[required2-int_type]`, `tests/integration/backend/generation/test_generation_required_places.py::test_wrong_places_get_422_without_an_llm_call[required3-greater_than_equal]` |
|  | I2: over 10 | `tests/integration/backend/generation/test_generation_required_places.py::test_wrong_places_get_422_without_an_llm_call[required1-too_long]` |
|  | I3: unknown | `tests/integration/backend/generation/test_generation_required_places.py::test_wrong_places_get_422_without_an_llm_call[required0-place_not_found]` |
|  | I4: inactive or closed: left out | `tests/integration/backend/generation/test_generation_required_places.py::test_a_place_that_cannot_be_planned_is_named_with_the_reason` |
|  | 0 | `tests/integration/backend/generation/test_generation_api.py::test_a_valid_request_gets_201_with_the_stored_draft` |
|  | 1 | `tests/integration/backend/generation/test_generation_required_places.py::test_up_to_10_required_places_are_planned[1]` |
|  | 2 | `tests/integration/backend/generation/test_generation_required_places.py::test_up_to_10_required_places_are_planned[2]` |
|  | 9 | `tests/integration/backend/generation/test_generation_required_places.py::test_up_to_10_required_places_are_planned[9]` |
|  | 10 | `tests/integration/backend/generation/test_generation_required_places.py::test_up_to_10_required_places_are_planned[10]` |
|  | 11 | `tests/integration/backend/generation/test_generation_required_places.py::test_wrong_places_get_422_without_an_llm_call[required1-too_long]` |
| LLM answer (FR-24, FR-25) | V1: right format, trip's days, candidates once, 1–13 daily | `tests/unit/backend/test_llm_route_generation.py::test_a_valid_answer_is_used_at_once` |
|  | I1: wrong format | `tests/unit/backend/test_llm_route_generation.py::test_an_invalid_answer_is_asked_again_with_its_error[invalid-json]` |
|  | I2: other days | `tests/unit/backend/test_llm_route_generation.py::test_an_invalid_answer_is_asked_again_with_its_error[too-few-days]`, `tests/unit/backend/test_llm_route_generation.py::test_an_invalid_answer_is_asked_again_with_its_error[too-many-days]` |
|  | I3: not a candidate | `tests/unit/backend/test_llm_route_generation.py::test_an_invalid_answer_is_asked_again_with_its_error[place-not-a-candidate]` |
|  | I4: repeated place | `tests/unit/backend/test_llm_route_generation.py::test_an_invalid_answer_is_asked_again_with_its_error[place-twice]` |
|  | I5: over 13 daily | `tests/unit/backend/test_llm_route_generation.py::test_a_day_with_14_visits_is_rejected_and_asked_again` |
|  | I6: day without visits | `tests/unit/backend/test_llm_route_generation.py::test_an_invalid_answer_is_asked_again_with_its_error[day-without-visit]` |
|  | 0 | `tests/unit/backend/test_llm_route.py::test_every_day_needs_at_least_one_stop` |
|  | 1 | `tests/unit/backend/test_llm_route.py::test_day_with_1_to_12_visits_is_accepted[1]` |
|  | 2 | `tests/unit/backend/test_llm_route.py::test_day_with_1_to_12_visits_is_accepted[2]` |
|  | 12 | `tests/unit/backend/test_llm_route.py::test_day_with_1_to_12_visits_is_accepted[12]` |
|  | 13 | `tests/unit/backend/test_llm_route.py::test_day_with_max_visits_is_accepted` |
|  | 14 | `tests/unit/backend/test_llm_route.py::test_day_with_more_than_max_visits_is_rejected` |
| Its explanations (FR-24, BR-09) | V1: 1–200 characters | `tests/unit/backend/test_llm_route.py::test_explanation_next_to_a_limit_is_accepted[199]` |
|  | I1: missing | `tests/unit/backend/test_llm_route.py::test_stop_fields_are_required[explanation]` |
|  | I2: empty | `tests/unit/backend/test_llm_route.py::test_explanation_must_be_non_empty_and_short[empty]` |
|  | I3: over 200 | `tests/unit/backend/test_llm_route.py::test_explanation_must_be_non_empty_and_short[too-long]` |
|  | I4: NUL | `tests/unit/backend/test_llm_route.py::test_explanation_must_be_non_empty_and_short[nul-character]` |
|  | 0 | `tests/unit/backend/test_llm_route.py::test_explanation_must_be_non_empty_and_short[empty]` |
|  | 1 | `tests/unit/backend/test_llm_route.py::test_explanation_next_to_a_limit_is_accepted[1]` |
|  | 2 | `tests/unit/backend/test_llm_route.py::test_explanation_next_to_a_limit_is_accepted[2]` |
|  | 199 | `tests/unit/backend/test_llm_route.py::test_explanation_next_to_a_limit_is_accepted[199]` |
|  | 200 | `tests/unit/backend/test_llm_route.py::test_explanation_at_max_length_is_accepted` |
|  | 201 | `tests/unit/backend/test_llm_route.py::test_explanation_must_be_non_empty_and_short[too-long]` |
| Used today (FR-29) | V1: under 5 plans, 50 edits, 30 translations | `tests/integration/backend/generation/test_generation_api.py::test_a_generation_is_counted_for_today` |
|  | I1: limit reached | `tests/integration/backend/generation/test_generation_api.py::test_at_the_limit_the_answer_is_429_until_midnight_in_istanbul` |
|  | 3, 4, 5 plans | `tests/integration/backend/generation/test_generation_api.py::test_the_5th_generation_of_a_day_is_the_last` |
|  | 48, 49, 50 edits | `tests/integration/backend/text_edits/test_text_edit_api.py::test_the_50th_text_edit_of_a_day_is_the_last` |
|  | 28, 29, 30 translations | `tests/integration/backend/saved_routes/test_explanation_language_api.py::test_the_30th_translation_of_a_day_is_the_last` (3 cases) |
| Edit request (FR-45, FR-46) | V1: change without a conflict | `tests/acceptance/test_SC02_natural_language_editing.py::test_SC02_caner_lowers_the_budget_and_removes_a_place_in_one_sentence` |
|  | V2: with one, to confirm | `tests/acceptance/test_SC02_natural_language_editing.py::test_SC02_a_change_that_meets_a_closed_place_is_applied_only_when_caner_confirms_it` (2 cases) |
|  | V3: question | `tests/acceptance/test_SC02_natural_language_editing.py::test_SC02_a_question_is_answered_with_the_opening_hours_of_the_database` |
|  | I1: unclear | `tests/acceptance/test_SC02_natural_language_editing.py::test_SC02_an_unclear_request_gets_a_clarification_question` |
|  | I2: unsupported | `tests/acceptance/test_SC02_natural_language_editing.py::test_SC02_an_unsupported_or_manipulative_request_changes_nothing`, `tests/unit/backend/test_llm_edit_parser.py::test_unsupported_and_manipulative_requests_list_the_supported_changes` (5 cases) |
|  | I3: unknown place | `tests/unit/backend/test_llm_edit_parser.py::test_place_not_in_the_database_is_rejected` |
| Its text (NFR-12) | V1: 1–1,000 characters (our limit) | `tests/unit/backend/test_llm_edit_parser.py::test_a_request_of_1_to_1000_characters_is_accepted[2]` |
|  | I1: missing | `tests/unit/backend/test_llm_edit_parser.py::test_a_request_without_text_or_over_1000_characters_is_refused[body0-missing]` |
|  | I2: not text | `tests/unit/backend/test_llm_edit_parser.py::test_a_request_without_text_or_over_1000_characters_is_refused[body1-string_type]` |
|  | I3: empty | `tests/unit/backend/test_llm_edit_parser.py::test_a_request_without_text_or_over_1000_characters_is_refused[body2-string_too_short]` |
|  | I4: over 1,000 | `tests/unit/backend/test_llm_edit_parser.py::test_a_request_without_text_or_over_1000_characters_is_refused[body3-string_too_long]` |
|  | I5: NUL | `tests/integration/backend/text_edits/test_text_edit_api.py::test_an_invalid_body_gets_422_without_an_llm_call[body5]` |
|  | 0 | `tests/unit/backend/test_llm_edit_parser.py::test_a_request_without_text_or_over_1000_characters_is_refused[body2-string_too_short]` |
|  | 1 | `tests/unit/backend/test_llm_edit_parser.py::test_a_request_of_1_to_1000_characters_is_accepted[1]` |
|  | 2 | `tests/unit/backend/test_llm_edit_parser.py::test_a_request_of_1_to_1000_characters_is_accepted[2]` |
|  | 999 | `tests/unit/backend/test_llm_edit_parser.py::test_a_request_of_1_to_1000_characters_is_accepted[999]` |
|  | 1000 | `tests/unit/backend/test_llm_edit_parser.py::test_a_request_of_1_to_1000_characters_is_accepted[1000]` |
|  | 1001 | `tests/unit/backend/test_llm_edit_parser.py::test_a_request_without_text_or_over_1000_characters_is_refused[body3-string_too_long]` |
| Walking limit (BR-13) | V1: 0–20 minutes | `tests/unit/backend/test_llm_edit_parser.py::test_walking_limit_of_20_minutes_is_the_highest_kept[19]` |
|  | I1: under 0 | `tests/unit/backend/test_candidates.py::test_route_constraints_validates_categories_weights_walking_and_overlap` |
|  | I2: over 20 | `tests/unit/backend/test_llm_edit_parser.py::test_walking_limit_above_20_minutes_is_ignored_and_said` |
|  | −1, 0, 1 | `tests/unit/backend/test_candidates.py::test_route_constraints_validates_categories_weights_walking_and_overlap` |
|  | 19 | `tests/unit/backend/test_llm_edit_parser.py::test_walking_limit_of_20_minutes_is_the_highest_kept[19]` |
|  | 20 | `tests/unit/backend/test_llm_edit_parser.py::test_walking_limit_of_20_minutes_is_the_highest_kept[20]` |
|  | 21 | `tests/unit/backend/test_llm_edit_parser.py::test_walking_limit_of_20_minutes_is_the_highest_kept[21]` |
| Route version (FR-63) | V1: stored (v) | `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_renaming_a_saved_route_changes_only_its_title_and_version` |
|  | I1: missing | `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[no version in the body]`, `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[no version in the query]` |
|  | I2: not an integer | `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[a version sent as text]` |
|  | I3: under 1 | `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[a version of 0]` |
|  | I4: any other | `tests/integration/backend/manual_edits/test_edit_access.py::test_an_edit_based_on_another_version_gets_409_and_changes_nothing` (6 cases) |
|  | 0 | `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[a version of 0]` |
|  | 1 and 2, each the stored v | `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_a_change_based_on_another_version_gets_409_and_changes_nothing[2]` |
|  | v−1 | `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_a_change_based_on_another_version_gets_409_and_changes_nothing[2]` |
|  | v+1 | `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_a_change_based_on_another_version_gets_409_and_changes_nothing[4]` |
| Transit answer (FR-69) | V1: a ride | `tests/acceptance/test_SC11_public_transport.py::test_SC11_a_leg_gets_a_public_transport_suggestion_where_one_exists` |
|  | I1: no connection | `tests/acceptance/test_SC11_public_transport.py::test_SC11_a_leg_without_a_suggestion_says_why[finds no connection]` |
|  | I2: walking as fast | `tests/acceptance/test_SC11_public_transport.py::test_SC11_a_leg_without_a_suggestion_says_why[is not shorter than walking]` |
|  | I3: limit reached | `tests/acceptance/test_SC11_public_transport.py::test_SC11_a_leg_without_a_suggestion_says_why[has reached its limit]` |
|  | I4: no answer | `tests/acceptance/test_SC11_public_transport.py::test_SC11_a_leg_without_a_suggestion_says_why[does not answer]` |
| Museum card (FR-70) | V1: the only way into a museum | `tests/acceptance/test_SC09_museum_card.py::test_SC09_a_museum_that_opens_only_with_the_muzekart_adds_one_card` |
|  | V2: cheaper than the tickets | `tests/acceptance/test_SC09_museum_card.py::test_SC09_a_museum_card_is_chosen_when_it_is_cheaper` |
|  | V3: neither | `tests/acceptance/test_SC09_museum_card.py::test_SC09_single_tickets_are_kept_when_the_card_is_not_cheaper` (2 cases) |
|  | I1: no official price | `tests/acceptance/test_SC09_museum_card.py::test_SC09_a_card_only_visit_without_a_price_makes_the_total_a_lower_bound[no official price]` |
|  | 1,999.99 | `tests/unit/backend/route_engine/test_admissions.py::test_optional_card_is_bought_when_cheaper_and_compared_for_two_museums[amounts6-single_tickets-None]` |
|  | 2,000 | `tests/unit/backend/route_engine/test_admissions.py::test_optional_card_is_bought_when_cheaper_and_compared_for_two_museums[amounts2-single_tickets-None]` |
|  | 2,000.01 | `tests/unit/backend/route_engine/test_admissions.py::test_optional_card_is_bought_when_cheaper_and_compared_for_two_museums[amounts7-card-saving7]` |
| Entry with the card (FR-70) | V1: before 19:00, by the last entry | `tests/acceptance/test_SC09_museum_card.py::test_SC09_a_museum_card_is_chosen_when_it_is_cheaper` |
|  | I1: from 19:00 | `tests/acceptance/test_SC09_museum_card.py::test_SC09_a_card_only_visit_without_a_price_makes_the_total_a_lower_bound[at 19:00]` |
|  | I2: after the last entry | `tests/unit/backend/route_engine/test_admissions.py::test_the_card_covers_an_entry_before_19_00_and_until_the_last_entry[last_entry5-526-False]` |
|  | 18:59 | `tests/unit/backend/route_engine/test_admissions.py::test_the_card_covers_an_entry_before_19_00_and_until_the_last_entry[last_entry0-539-True]` |
|  | 19:00 | `tests/unit/backend/route_engine/test_admissions.py::test_the_card_covers_an_entry_before_19_00_and_until_the_last_entry[last_entry1-540-False]` |
|  | 19:01 | `tests/unit/backend/route_engine/test_admissions.py::test_the_card_covers_an_entry_before_19_00_and_until_the_last_entry[last_entry2-541-False]` |
|  | 18:44 | `tests/unit/backend/route_engine/test_admissions.py::test_the_card_covers_an_entry_before_19_00_and_until_the_last_entry[last_entry3-524-True]` |
|  | 18:45 | `tests/unit/backend/route_engine/test_admissions.py::test_the_card_covers_an_entry_before_19_00_and_until_the_last_entry[last_entry4-525-True]` |
|  | 18:46 | `tests/unit/backend/route_engine/test_admissions.py::test_the_card_covers_an_entry_before_19_00_and_until_the_last_entry[last_entry5-526-False]` |
| Trip days, MuseumPass (FR-70) | V1: 1–5 | `tests/unit/backend/route_engine/test_admissions.py::test_museumpass_reconsiders_a_shared_parent_only_on_trips_longer_than_five_days[5-1]` |
|  | V2: 6–7, best start day | `tests/acceptance/test_SC09_museum_card.py::test_SC09_the_museumpass_starts_on_its_best_day_on_a_seven_day_trip` |
|  | 5 | `tests/unit/backend/route_engine/test_admissions.py::test_museumpass_reconsiders_a_shared_parent_only_on_trips_longer_than_five_days[5-1]` |
|  | 6 | `tests/unit/backend/route_engine/test_admissions.py::test_museumpass_reconsiders_a_shared_parent_only_on_trips_longer_than_five_days[6-2]` |
|  | 7 | `tests/unit/backend/route_engine/test_admissions.py::test_museumpass_can_start_at_expensive_museums_later_in_the_trip[7]` |

## Route view in the browser

| Input | Class or boundary value | Tests |
|---|---|---|
| Route (FR-14, FR-15) | V1: own | `tests/unit/frontend/RouteView.test.tsx::RouteView > shows the route with its dates, totals and remaining budget (FR-54)` |
|  | I1: no login | `tests/unit/frontend/App.test.tsx::App > My routes (UI-07) > asks for a login when a route is opened without one, then shows the route (UC-04 E2)` |
|  | I2: any other | `tests/unit/frontend/RouteView.test.tsx::RouteView > says "Route not found" and leads back to My routes (UC-04 E1)`, `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_a_route_of_another_user_gets_the_same_404_as_an_unknown_one` (9 cases) |
| Place (FR-60) | V1: active | `tests/unit/frontend/RouteView.test.tsx::RouteView > lists the day's stops with times, legs, costs and explanations; meals have no number (FR-54)` |
|  | I1: inactive | `tests/unit/frontend/RouteView.test.tsx::RouteView > switches days and marks estimated legs and places no longer available (FR-32, FR-60)` |
| Map tiles (FR-56) | V1: some load | `tests/unit/frontend/RouteMap.test.tsx::RouteMap > keeps a partly loaded map: one lost tile hides nothing, and a loaded tile clears the notice` |
|  | I1: none | `tests/unit/frontend/RouteMap.test.tsx::RouteMap > says when no tile can be loaded, and keeps the OpenStreetMap credit (UC-04 A2, FR-57)` |
|  | 0 | `tests/unit/frontend/RouteMap.test.tsx::RouteMap > with 0 loaded tiles and one lost, the map is shown: false (UC-04 A2, FR-56)` |
|  | 1 | `tests/unit/frontend/RouteMap.test.tsx::RouteMap > with 1 loaded tiles and one lost, the map is shown: true (UC-04 A2, FR-56)` |
|  | 2 | `tests/unit/frontend/RouteMap.test.tsx::RouteMap > with 2 loaded tiles and one lost, the map is shown: true (UC-04 A2, FR-56)` |
| Way along the streets (FR-80) | V1: found | `tests/integration/backend/saved_routes/test_route_paths_api.py::test_a_day_gets_the_ways_of_its_walks_and_drives` |
|  | I1: leg estimated | `tests/integration/backend/saved_routes/test_route_paths_api.py::test_an_estimated_leg_stays_straight` |
|  | I2: service fails | `tests/integration/backend/saved_routes/test_route_paths_api.py::test_a_failing_service_is_not_an_error_and_no_position_is_logged` |
|  | I3: none found | `tests/unit/backend/route_paths/test_route_paths_service.py::test_a_leg_the_service_cannot_route_leaves_the_others_their_paths` |
| Mark "visited" (FR-81) | V1: visit of the route | `tests/acceptance/test_SC04_visited_places.py::test_SC04_a_place_marked_as_visited_on_the_phone_is_marked_on_every_device` |
|  | I1: invalid ID | `tests/integration/backend/saved_routes/test_visited_places_api.py::test_only_a_visit_of_the_route_can_be_marked` |
|  | I2: other place | `tests/integration/backend/saved_routes/test_visited_places_api.py::test_only_a_visit_of_the_route_can_be_marked` |
| Explanations (FR-24) | V1: in the page's language | `tests/integration/backend/saved_routes/test_explanation_language_api.py::test_a_route_in_the_language_asked_makes_no_call_and_is_not_counted` |
|  | V2: translated into it | `tests/acceptance/test_SC01_explanation_language.py::test_SC01_the_explanations_are_shown_in_the_chosen_language` |
|  | I1: neither | `tests/integration/backend/saved_routes/test_explanation_language_api.py::test_a_failing_llm_leaves_the_original_and_the_next_time_it_is_asked_again` (2 cases) |
| Link (NFR-12) | V1: `http(s)` | `tests/unit/frontend/Experience.test.tsx::with the website https://example.org/museum, the visit details link to https://example.org/museum (FR-55, NFR-12)` |
|  | V2: none | `tests/unit/frontend/Experience.test.tsx::with the website null, the visit details link to null (FR-55, NFR-12)` |
|  | I1: other | `tests/unit/frontend/Experience.test.tsx::loads visit facts and filters unsafe URLs (FR-55)` |
| Width (px) (NFR-19) | V1: 360–1920 | `tests/e2e/journey.spec.ts::plan, move a visit, save and reopen on any screen` |
|  | 360, 1366, 1920 | `tests/e2e/journey.spec.ts::plan, move a visit, save and reopen on any screen` |
| Browser (NFR-21) | V1: Chrome, Edge, Firefox, Safari; Chrome on Android, Safari on iOS | BB-79 (by hand and in installed browsers) |

## Manual edits, saved routes and place data

| Input | Class or boundary value | Tests |
|---|---|---|
| Visits/day after the edit (FR-50, FR-52, BR-04) | V1: 1–13 | `tests/integration/backend/manual_edits/test_remove_visit_api.py::test_a_removed_visit_is_gone_and_the_route_is_recalculated` |
|  | I1: 0 | `tests/acceptance/test_SC03_manual_editing.py::test_SC03_the_api_rejects_removing_the_last_visit_of_a_day` |
|  | I2: 14+ | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_a_13th_visit_is_accepted_and_a_14th_gets_422` |
|  | 0 | `tests/integration/backend/manual_edits/test_remove_visit_api.py::test_the_only_visit_of_a_day_cannot_be_removed` |
|  | 1 | `tests/integration/backend/manual_edits/test_remove_visit_api.py::test_a_required_place_can_be_removed_and_the_other_constraints_stay` |
|  | 2 | `tests/integration/backend/manual_edits/test_remove_visit_api.py::test_a_removed_visit_is_gone_and_the_route_is_recalculated` |
|  | 12 | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_a_12th_visit_is_accepted` |
|  | 13, 14 | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_a_13th_visit_is_accepted_and_a_14th_gets_422` |
| Visit to move or remove (FR-50, FR-51) | V1: in the route | `tests/integration/backend/manual_edits/test_move_visit_api.py::test_moving_a_visit_up_keeps_the_new_order_and_recalculates_the_day`, `tests/integration/backend/manual_edits/test_remove_visit_api.py::test_a_removed_visit_is_gone_and_the_route_is_recalculated` |
|  | I1: invalid ID | `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[a place id of 0 to remove]`, `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[a place id above bigint to move]` |
|  | I2: not in the route | `tests/integration/backend/manual_edits/test_move_visit_api.py::test_a_place_that_is_not_in_the_route_cannot_move` (3 cases), `tests/integration/backend/manual_edits/test_remove_visit_api.py::test_a_place_that_is_not_in_the_route_gets_422` (3 cases) |
| Move (FR-51) | V1: up or down | `tests/acceptance/test_SC03_manual_editing.py::test_SC03_moving_a_visit_up_keeps_the_travelers_order` |
|  | I1: other word | `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[a direction other than up or down]` |
|  | I2: first visit up, last down | `tests/integration/backend/manual_edits/test_move_visit_api.py::test_the_first_visit_cannot_move_up_and_the_last_cannot_move_down` (6 cases) |
| Place to add (FR-52) | V1: active, not in the route | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_an_added_place_is_on_the_chosen_day_once_at_its_current_fee` |
|  | I1: missing | `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[no place to add]` |
|  | I2: invalid ID | `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[a place id above bigint to add]` |
|  | I3: unknown or inactive | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_an_unknown_inactive_or_visited_place_gets_422[unknown-2-place_not_found]`, `tests/integration/backend/manual_edits/test_add_visit_api.py::test_an_unknown_inactive_or_visited_place_gets_422[rahmi_koc-2-place_not_found]` |
|  | I4: already in the route | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_an_unknown_inactive_or_visited_place_gets_422[topkapi-2-place_already_in_route]` |
| Its day (FR-52) | V1: 1–d (d: trip days) | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_a_place_can_be_added_to_every_day[2]` |
|  | I1: missing | `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[no day to add to]` |
|  | I2: wrong type | `tests/integration/backend/manual_edits/test_edit_access.py::test_a_422_names_the_field_and_changes_nothing[a day that is not a number]` |
|  | I3: any other | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_a_day_outside_the_trip_gets_422` (2 cases) |
|  | 0 | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_a_day_outside_the_trip_gets_422[0]` |
|  | 1 | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_a_place_can_be_added_to_every_day[1]` |
|  | 2, d−1 (d = 3) | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_a_place_can_be_added_to_every_day[2]` |
|  | d | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_a_place_can_be_added_to_every_day[3]` |
|  | d+1 | `tests/integration/backend/manual_edits/test_add_visit_api.py::test_a_day_outside_the_trip_gets_422[4]` |
| End of the edited day (Q-69) | V1: up to 48:00 | `tests/unit/backend/route_engine/test_timeline.py::test_a_day_may_end_exactly_at_the_last_minute[1740-True]` |
|  | I1: later | `tests/integration/backend/manual_edits/test_edit_recalculation.py::test_an_edit_that_would_end_a_day_after_48_00_is_refused` |
|  | 47:59 | `tests/unit/backend/route_engine/test_timeline.py::test_a_day_may_end_exactly_at_the_last_minute[1739-True]` |
|  | 48:00 | `tests/unit/backend/route_engine/test_timeline.py::test_a_day_may_end_exactly_at_the_last_minute[1740-True]` |
|  | 48:01 | `tests/unit/backend/route_engine/test_timeline.py::test_a_day_may_end_exactly_at_the_last_minute[1741-False]` |
| Place search (FR-52) | V1: area | `tests/integration/backend/manual_edits/test_place_search_api.py::test_an_area_gives_matching_names_first_and_then_its_places` |
|  | V2: other name or category, a match | `tests/integration/backend/manual_edits/test_place_search_api.py::test_a_search_without_turkish_letters_finds_the_place`, `tests/integration/backend/manual_edits/test_place_search_api.py::test_a_category_search_matches_the_main_category_most_popular_first` |
|  | V3: no match | `tests/integration/backend/manual_edits/test_place_search_api.py::test_no_match_gives_an_empty_list` |
|  | I1: neither | `tests/integration/backend/manual_edits/test_place_search_api.py::test_an_invalid_search_gets_422_on_the_query[neither]` |
|  | I2: both | `tests/integration/backend/manual_edits/test_place_search_api.py::test_an_invalid_search_gets_422_on_the_query[q and category]` |
|  | I3: unknown category | `tests/integration/backend/manual_edits/test_place_search_api.py::test_an_invalid_search_gets_422_on_the_query[unknown category]` |
| Search limit (FR-52) | V1: 1–20 (our limit) | `tests/integration/backend/manual_edits/test_place_search_api.py::test_ten_places_by_default_and_at_most_twenty` |
|  | I1: not an integer | `tests/integration/backend/manual_edits/test_place_search_api.py::test_an_invalid_search_gets_422_on_the_query[limit ten]` |
|  | I2: under 1 | `tests/integration/backend/manual_edits/test_place_search_api.py::test_an_invalid_search_gets_422_on_the_query[limit 0]` |
|  | I3: over 20 | `tests/integration/backend/manual_edits/test_place_search_api.py::test_an_invalid_search_gets_422_on_the_query[limit 21]` |
|  | 0 | `tests/integration/backend/manual_edits/test_place_search_api.py::test_an_invalid_search_gets_422_on_the_query[limit 0]` |
|  | 1 | `tests/integration/backend/manual_edits/test_place_search_api.py::test_an_area_gives_matching_names_first_and_then_its_places` |
|  | 2 | `tests/integration/backend/manual_edits/test_place_search_api.py::test_a_place_of_the_route_never_takes_a_results_place` (2 cases) |
|  | 19, 20 | `tests/integration/backend/manual_edits/test_place_search_api.py::test_ten_places_by_default_and_at_most_twenty` |
|  | 21 | `tests/integration/backend/manual_edits/test_place_search_api.py::test_an_invalid_search_gets_422_on_the_query[limit 21]` |
| Route title (FR-59, FR-61, BR-09) | V1: 1–200 characters | `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_saving_a_draft_gives_it_the_title_and_the_next_version` |
|  | I1: missing | `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_an_invalid_change_gets_422_on_its_field_and_changes_nothing[body6-loc6-missing]` |
|  | I2: not text | `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_an_invalid_change_gets_422_on_its_field_and_changes_nothing[body3-loc3-string_type]` |
|  | I3: over 200 | `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_an_invalid_change_gets_422_on_its_field_and_changes_nothing[body2-loc2-string_too_long]` |
|  | I4: NUL | `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_an_invalid_change_gets_422_on_its_field_and_changes_nothing[body4-loc4-string_contains_nul]` |
|  | I5: nothing visible | `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_an_invalid_change_gets_422_on_its_field_and_changes_nothing[body0-loc0-string_too_short]`, `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_an_invalid_change_gets_422_on_its_field_and_changes_nothing[body5-loc5-title_not_visible]` |
|  | 0 | `tests/integration/backend/saved_routes/test_saved_routes_api.py::test_an_invalid_change_gets_422_on_its_field_and_changes_nothing[body0-loc0-string_too_short]` |
|  | 1 | `tests/unit/backend/saved_routes/test_title.py::test_a_title_of_1_to_200_characters_is_accepted[1]` |
|  | 2 | `tests/unit/backend/saved_routes/test_title.py::test_a_title_of_1_to_200_characters_is_accepted[2]` |
|  | 199 | `tests/unit/backend/saved_routes/test_title.py::test_a_title_of_1_to_200_characters_is_accepted[199]` |
|  | 200 | `tests/unit/backend/saved_routes/test_title.py::test_a_title_of_1_to_200_characters_is_accepted[200]` |
|  | 201 | `tests/unit/backend/saved_routes/test_title.py::test_a_title_of_201_characters_is_refused` |
| Draft's age (FR-64, BR-07) | V1: under 7 days | `tests/integration/backend/saved_routes/test_draft_cleanup.py::test_drafts_unchanged_for_7_days_are_deleted_and_saved_routes_kept` |
|  | I1: 7 days or older | `tests/integration/backend/saved_routes/test_draft_cleanup.py::test_drafts_unchanged_for_7_days_are_deleted_and_saved_routes_kept` |
|  | 7 days − 1 µs, 7 days, 7 days + 1 µs | `tests/integration/backend/saved_routes/test_draft_cleanup.py::test_drafts_unchanged_for_7_days_are_deleted_and_saved_routes_kept` |
| Place record (FR-01, FR-02, BR-09) | V1: in Istanbul, known category, named | `tests/acceptance/test_SC06_place_data.py::test_SC06_loading_same_data_twice_creates_no_duplicates` |
|  | I1: outside Istanbul | `tests/unit/data/test_clean_places.py::test_istanbul_province_boundary_filter_and_no_silent_fallback`, `tests/unit/backend/test_istanbul_boundary.py::test_places_outside_istanbul_are_outside` (6 cases) |
|  | I2: unknown category | `tests/unit/data/test_load_places.py::test_load_places_to_db_skips_deactivation_for_rejected_categories_per_fr06` |
|  | I3: no name | `tests/integration/backend/test_load_places.py::test_a_place_needs_a_name_and_keeps_its_first_200_characters` |
|  | 0, 1, 2, 199, 200, 201 | `tests/integration/backend/test_load_places.py::test_a_place_needs_a_name_and_keeps_its_first_200_characters` |
| Collection report (FR-06) | V1: complete | `tests/acceptance/test_SC06_place_data.py::test_SC06_place_missing_from_complete_run_is_deactivated` |
|  | I1: incomplete or missing | `tests/acceptance/test_SC06_place_data.py::test_SC06_place_missing_from_incomplete_run_stays_active`, `tests/unit/data/test_load_places.py::test_missing_coverage_report_skips_deactivation_and_cli_main` |
| Verified value (FR-03, FR-05, FR-07) | V1: official URL and date | `tests/acceptance/test_SC06_place_data.py::test_SC06_top_100_places_and_active_museums_have_checked_data_with_sources` |
|  | I1: one missing | `tests/unit/data/test_verified_places.py::test_apply_verified_validation_and_loader_date_parsing` |
|  | I2: Google URL | `tests/unit/data/test_verified_places.py::test_apply_verified_validation_and_loader_date_parsing` |
| Synthetic fee (FR-05) | V1: above 0 | `tests/unit/data/test_verified_places.py::test_a_synthetic_fee_is_above_0[0.01-True]` |
|  | I1: non-museum | `tests/unit/data/test_verified_places.py::test_apply_verified_validation_and_loader_date_parsing` |
|  | I2: 0 or less | `tests/unit/data/test_verified_places.py::test_a_synthetic_fee_is_above_0[-0.01-False]` |
|  | I3: with a source or date | `tests/unit/data/test_verified_places.py::test_a_synthetic_fee_has_no_source` (2 cases) |
|  | −0.01 | `tests/unit/data/test_verified_places.py::test_a_synthetic_fee_is_above_0[-0.01-False]` |
|  | 0 | `tests/unit/data/test_verified_places.py::test_a_synthetic_fee_is_above_0[0-False]` |
|  | 0.01 | `tests/unit/data/test_verified_places.py::test_a_synthetic_fee_is_above_0[0.01-True]` |
| Visit time (minutes) (FR-01) | V1: 1–32767 | `tests/unit/data/test_verified_places.py::test_visit_minutes_from_1_to_32767_are_accepted[2]` |
|  | I1: not an integer | `tests/unit/data/test_verified_places.py::test_apply_verified_validation_and_loader_date_parsing` |
|  | I2: any other | `tests/unit/data/test_verified_places.py::test_apply_verified_validation_and_loader_date_parsing` |
|  | 0 | `tests/unit/data/test_verified_places.py::test_apply_verified_validation_and_loader_date_parsing` |
|  | 1 | `tests/unit/data/test_verified_places.py::test_visit_minutes_from_1_to_32767_are_accepted[1]` |
|  | 2 | `tests/unit/data/test_verified_places.py::test_visit_minutes_from_1_to_32767_are_accepted[2]` |
|  | 32766 | `tests/unit/data/test_verified_places.py::test_visit_minutes_from_1_to_32767_are_accepted[32766]` |
|  | 32767 | `tests/unit/data/test_verified_places.py::test_visit_minutes_from_1_to_32767_are_accepted[32767]` |
|  | 32768 | `tests/unit/data/test_verified_places.py::test_apply_verified_validation_and_loader_date_parsing` |
| Google match (FR-07) | V1: within 300 m | `tests/acceptance/test_SC06_google_check.py::test_SC06_google_check_lists_differences_without_storing_google_data` |
|  | I1: farther | `tests/unit/data/test_check_google_places.py::test_compare_place_with_google_rejects_distant_namesake_over_300m` |
|  | 299 | `tests/unit/data/test_check_google_places.py::test_compare_place_with_google_accepts_a_match_up_to_300_m_away[299-permanently_closed]` |
|  | 300 | `tests/unit/data/test_check_google_places.py::test_compare_place_with_google_accepts_a_match_up_to_300_m_away[300-permanently_closed]` |
|  | 301 | `tests/unit/data/test_check_google_places.py::test_compare_place_with_google_accepts_a_match_up_to_300_m_away[301-not_found]` |
| Rating (FR-67) | V1: 1–5 | `tests/unit/backend/test_community_schemas.py::test_review_accepts_integer_ratings_1_to_5` (5 cases) |
|  | I1: missing | `tests/unit/backend/test_community_schemas.py::test_review_needs_a_rating` |
|  | I2: not an integer | `tests/unit/backend/test_community_schemas.py::test_review_rejects_invalid_and_fractional_ratings[4.5]`, `tests/unit/backend/test_community_schemas.py::test_review_rejects_invalid_and_fractional_ratings[4]` |
|  | I3: under 1 | `tests/unit/backend/test_community_schemas.py::test_review_rejects_invalid_and_fractional_ratings[-1]` |
|  | I4: over 5 | `tests/unit/backend/test_community_schemas.py::test_review_rejects_invalid_and_fractional_ratings[6]` |
|  | 0 | `tests/unit/backend/test_community_schemas.py::test_review_rejects_invalid_and_fractional_ratings[0]` |
|  | 1 | `tests/unit/backend/test_community_schemas.py::test_review_accepts_integer_ratings_1_to_5[1]` |
|  | 2 | `tests/unit/backend/test_community_schemas.py::test_review_accepts_integer_ratings_1_to_5[2]` |
|  | 4 | `tests/unit/backend/test_community_schemas.py::test_review_accepts_integer_ratings_1_to_5[4]` |
|  | 5 | `tests/unit/backend/test_community_schemas.py::test_review_accepts_integer_ratings_1_to_5[5]` |
|  | 6 | `tests/unit/backend/test_community_schemas.py::test_review_rejects_invalid_and_fractional_ratings[6]` |
| Comment (FR-67, NFR-12) | V1: 1–1,000 characters | `tests/unit/backend/test_community_schemas.py::test_review_accepts_a_comment_of_999_chars` |
|  | V2: none | `tests/unit/backend/test_community_schemas.py::test_review_normalizes_blank_comment_to_none` |
|  | I1: not text | `tests/unit/backend/test_community_schemas.py::test_review_rejects_a_comment_that_is_not_text` |
|  | I2: over 1,000 | `tests/unit/backend/test_community_schemas.py::test_review_accepts_1000_chars_with_turkish_letters_and_rejects_1001` |
|  | I3: NUL | `tests/unit/backend/test_community_schemas.py::test_review_rejects_nul_character_in_comment` |
|  | 0 | `tests/unit/backend/test_community_schemas.py::test_review_stores_a_comment_from_1_character[-None]` |
|  | 1 | `tests/unit/backend/test_community_schemas.py::test_review_stores_a_comment_from_1_character[x-x]` |
|  | 2 | `tests/unit/backend/test_community_schemas.py::test_review_stores_a_comment_from_1_character[xy-xy]` |
|  | 999 | `tests/unit/backend/test_community_schemas.py::test_review_accepts_a_comment_of_999_chars` |
|  | 1000, 1001 | `tests/unit/backend/test_community_schemas.py::test_review_accepts_1000_chars_with_turkish_letters_and_rejects_1001` |
| Review (FR-67, FR-68, Q-98) | V1: anyone reads | `tests/acceptance/test_SC10_place_reviews.py::test_SC10_anyone_can_read_reviews` |
|  | V2: traveler writes | `tests/integration/backend/test_reviews_api.py::test_public_reviews_and_guest_write_401` |
|  | V3: reads or deletes their own | `tests/integration/backend/test_reviews_api.py::test_inactive_place_delete_own_review_and_account_delete_cascade` |
|  | I1: guest writes or deletes | `tests/acceptance/test_SC10_place_reviews.py::test_SC10_writing_a_review_needs_a_login`, `tests/integration/backend/test_reviews_api.py::test_a_guest_cannot_delete_a_review` |
|  | I2: extra field | `tests/unit/backend/test_community_schemas.py::test_review_rejects_extra_owner_fields` |
|  | I3: unknown or inactive place, public read or write | `tests/integration/backend/test_reviews_api.py::test_inactive_place_delete_own_review_and_account_delete_cascade`, `tests/integration/backend/test_reviews_api.py::test_an_unknown_place_is_not_found` |
|  | I4: deletes without having one | `tests/integration/backend/test_reviews_api.py::test_review_validation_ownership_and_no_log_or_prompt_leak` |

## Validation and repair

| Input | Class or boundary value | Tests |
|---|---|---|
| Visit times (FR-34, BR-02) | V1: inside one interval, by the last entry | `tests/unit/backend/route_engine/test_hours.py::test_classify_visit_follows_the_rules_of_the_schema[place0-day0-600-750-open]` |
|  | I1: no hours known | `tests/unit/backend/route_engine/test_hours.py::test_classify_visit_follows_the_rules_of_the_schema[place21-day21-600-700-unknown]`, `tests/unit/backend/route_engine/test_validate.py::test_unknown_hours_and_an_unknown_fee_are_warnings_not_violations` |
|  | I2: closed that day | `tests/unit/backend/route_engine/test_hours.py::test_classify_visit_follows_the_rules_of_the_schema[place1-day1-600-660-closed]` |
|  | I3: before opening | `tests/unit/backend/route_engine/test_hours.py::test_classify_visit_follows_the_rules_of_the_schema[place7-day7-530-600-closed]` |
|  | I4: after the last entry | `tests/unit/backend/route_engine/test_hours.py::test_classify_visit_follows_the_rules_of_the_schema[place4-day4-970-1000-closed]` |
|  | I5: past a closing | `tests/unit/backend/route_engine/test_hours.py::test_classify_visit_follows_the_rules_of_the_schema[place5-day5-900-1020-closed]`, `tests/unit/backend/route_engine/test_hours.py::test_a_visit_must_fit_inside_one_interval` |
|  | arrival 8:59 | `tests/unit/backend/route_engine/test_hours.py::test_a_visit_is_open_from_opening_to_the_last_entry_and_closing[539-600-closed]` |
|  | arrival 9:00 | `tests/unit/backend/route_engine/test_hours.py::test_a_visit_is_open_from_opening_to_the_last_entry_and_closing[540-600-open]` |
|  | arrival 9:01 | `tests/unit/backend/route_engine/test_hours.py::test_a_visit_is_open_from_opening_to_the_last_entry_and_closing[541-600-open]` |
|  | arrival 15:59 | `tests/unit/backend/route_engine/test_hours.py::test_a_visit_is_open_from_opening_to_the_last_entry_and_closing[959-1000-open]` |
|  | arrival 16:00 | `tests/unit/backend/route_engine/test_hours.py::test_a_visit_is_open_from_opening_to_the_last_entry_and_closing[960-1000-open]` |
|  | arrival 16:01 | `tests/unit/backend/route_engine/test_hours.py::test_a_visit_is_open_from_opening_to_the_last_entry_and_closing[961-1000-closed]` |
|  | departure 16:44 | `tests/unit/backend/route_engine/test_hours.py::test_a_visit_is_open_from_opening_to_the_last_entry_and_closing[900-1004-open]` |
|  | departure 16:45 | `tests/unit/backend/route_engine/test_hours.py::test_a_visit_is_open_from_opening_to_the_last_entry_and_closing[900-1005-open]` |
|  | departure 16:46 | `tests/unit/backend/route_engine/test_hours.py::test_a_visit_is_open_from_opening_to_the_last_entry_and_closing[900-1006-closed]` |
| Minutes of visits and travel (FR-36, BR-11) | V1: up to the pace's limit | `tests/unit/backend/route_engine/test_load.py::test_a_day_above_the_limit_gets_day_overloaded[-1-False-300]` |
|  | I1: more | `tests/unit/backend/route_engine/test_load.py::test_a_day_above_the_limit_gets_day_overloaded[1-True-300]` |
|  | relaxed 299 | `tests/unit/backend/route_engine/test_load.py::test_a_day_above_the_limit_gets_day_overloaded[-1-False-300]` |
|  | relaxed 300 | `tests/unit/backend/route_engine/test_load.py::test_a_day_above_the_limit_gets_day_overloaded[0-False-300]` |
|  | relaxed 301 | `tests/unit/backend/route_engine/test_load.py::test_a_day_above_the_limit_gets_day_overloaded[1-True-300]` |
|  | normal 419 | `tests/unit/backend/route_engine/test_load.py::test_a_day_above_the_limit_gets_day_overloaded[-1-False-420]` |
|  | normal 420 | `tests/unit/backend/route_engine/test_load.py::test_a_day_above_the_limit_gets_day_overloaded[0-False-420]` |
|  | normal 421 | `tests/unit/backend/route_engine/test_load.py::test_a_day_above_the_limit_gets_day_overloaded[1-True-420]` |
|  | intensive 479 | `tests/unit/backend/route_engine/test_load.py::test_a_day_above_the_limit_gets_day_overloaded[-1-False-480]` |
|  | intensive 480 | `tests/unit/backend/route_engine/test_load.py::test_a_day_above_the_limit_gets_day_overloaded[0-False-480]` |
|  | intensive 481 | `tests/unit/backend/route_engine/test_load.py::test_a_day_above_the_limit_gets_day_overloaded[1-True-480]` |
| End of the day (FR-36, BR-11) | V1: up to 22:00 | `tests/unit/backend/route_engine/test_load.py::test_a_day_ending_at_ten_is_inside_the_window` |
|  | I1: later | `tests/unit/backend/route_engine/test_load.py::test_the_first_stop_ending_after_ten_gets_day_window_exceeded` |
|  | 21:59 | `tests/unit/backend/route_engine/test_load.py::test_the_day_window_ends_at_ten[1319-True]` |
|  | 22:00 | `tests/unit/backend/route_engine/test_load.py::test_the_day_window_ends_at_ten[1320-True]` |
|  | 22:01 | `tests/unit/backend/route_engine/test_load.py::test_the_day_window_ends_at_ten[1321-False]` |
| Start of a meal (FR-37, BR-11) | V1: lunch by 14:00, dinner by 20:00 | `tests/unit/backend/route_engine/test_timeline.py::test_lunch_follows_the_first_visit_that_ends_at_noon_or_later_and_dinner_at_six` |
|  | I1: later | `tests/unit/backend/route_engine/test_timeline.py::test_a_meal_that_cannot_start_in_its_window_gets_a_warning`, `tests/unit/backend/route_engine/test_timeline.py::test_a_dinner_that_cannot_start_in_its_window_gets_a_warning` |
|  | 13:59 | `tests/unit/backend/route_engine/test_timeline.py::test_a_meal_may_start_up_to_the_latest_start_of_its_window[Lunch-839-True]` |
|  | 14:00 | `tests/unit/backend/route_engine/test_timeline.py::test_a_meal_may_start_up_to_the_latest_start_of_its_window[Lunch-840-True]` |
|  | 14:01 | `tests/unit/backend/route_engine/test_timeline.py::test_a_meal_may_start_up_to_the_latest_start_of_its_window[Lunch-841-False]` |
|  | 19:59 | `tests/unit/backend/route_engine/test_timeline.py::test_a_meal_may_start_up_to_the_latest_start_of_its_window[Dinner-1199-True]` |
|  | 20:00 | `tests/unit/backend/route_engine/test_timeline.py::test_a_meal_may_start_up_to_the_latest_start_of_its_window[Dinner-1200-True]` |
|  | 20:01 | `tests/unit/backend/route_engine/test_timeline.py::test_a_meal_may_start_up_to_the_latest_start_of_its_window[Dinner-1201-False]` |
| Known costs, 1,050 TL (FR-35) | V1: up to the budget | `tests/unit/backend/route_engine/test_costs.py::test_a_total_equal_to_the_budget_is_within_budget` |
|  | I1: over it | `tests/unit/backend/route_engine/test_costs.py::test_known_costs_over_the_budget_give_budget_exceeded` |
|  | 1,049.99 | `tests/unit/backend/route_engine/test_costs.py::test_a_total_of_1050_against_a_budget_below_equal_and_above[below]` |
|  | 1,050 | `tests/unit/backend/route_engine/test_costs.py::test_a_total_of_1050_against_a_budget_below_equal_and_above[equal]` |
|  | 1,050.01 | `tests/unit/backend/route_engine/test_costs.py::test_a_total_of_1050_against_a_budget_below_equal_and_above[above]` |
| Fees of the visits (FR-35) | V1: all known | `tests/unit/backend/route_engine/test_costs.py::test_a_total_equal_to_the_budget_is_within_budget` |
|  | I1: any unknown | `tests/unit/backend/route_engine/test_costs.py::test_an_unknown_fee_makes_the_total_a_lower_bound` (2 cases) |
|  | 0 unknown | `tests/unit/backend/route_engine/test_costs.py::test_a_total_equal_to_the_budget_is_within_budget` |
|  | 1 unknown | `tests/unit/backend/route_engine/test_costs.py::test_an_unknown_fee_makes_the_total_a_lower_bound` (2 cases) |
| Walk of a leg (FR-33) | V1: up to 20 minutes | `tests/unit/backend/route_engine/test_timeline.py::test_choose_leg_walks_up_to_the_limit_and_drives_above_it[5-20-walking-5]` |
|  | I1: more (drive) | `tests/unit/backend/route_engine/test_timeline.py::test_choose_leg_walks_up_to_the_limit_and_drives_above_it[21-20-driving-6]` |
|  | 19 | `tests/unit/backend/route_engine/test_timeline.py::test_choose_leg_walks_up_to_the_limit_and_drives_above_it[19-20-walking-19]` |
|  | 20 | `tests/unit/backend/route_engine/test_timeline.py::test_choose_leg_walks_up_to_the_limit_and_drives_above_it[20-20-walking-20]` |
|  | 21 | `tests/unit/backend/route_engine/test_timeline.py::test_choose_leg_walks_up_to_the_limit_and_drives_above_it[21-20-driving-6]` |
