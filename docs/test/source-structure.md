<!-- Generated from the release `v1.0.0` (8c2f17f) with Python's `ast` module and the TypeScript compiler; do not edit by hand. -->

# Source structure of `v1.0.0`

Every module of the build under test with its classes and functions, by component of the Design Specification (Test Specification §2.4.1). `__init__.py` files and TypeScript declaration files are left out, and so is the third-party code in `frontend/vendor/`. A dot joins a method or an inner function to the class or function around it. Functions of the web app are function declarations, functions assigned to a name and methods, React components included.

| Component | Modules | Classes | Functions |
|---|---:|---:|---:|
| CMP-01 Web app | 90 | 0 | 401 |
| CMP-02 Accounts and administration | 10 | 9 | 49 |
| CMP-03 Candidate selection and place search | 3 | 1 | 30 |
| CMP-04 Route generation and text edits | 25 | 63 | 265 |
| CMP-05 Route engine | 15 | 37 | 173 |
| CMP-06 Saved routes and manual edits | 8 | 13 | 102 |
| CMP-07 Place data pipeline | 4 | 16 | 73 |
| CMP-08 Data model | 23 | 16 | 39 |
| Shared: API entry point and shared support | 34 | 119 | 133 |
| Test tooling | 10 | 29 | 176 |
| **Total** | 222 | 303 | 1441 |

## CMP-01: Web app

| Module | Classes | Functions |
|---|---|---|
| `frontend/src/App.tsx` | – | `scrollToTop`, `authenticate`, `loadRoutes`, `renameSaved`, `deleteSaved`, `saveRoute`, `App`, `App.handleAuthenticated`, `App.ownsSession`, `App.planTrip`, `App.logOut`, `App.deleteMyAccount` |
| `frontend/src/account/AccountSection.tsx` | – | `AccountSection`, `WhenLoaded` |
| `frontend/src/account/AccountSections.tsx` | – | `AccountSections` |
| `frontend/src/account/DailyUsage.tsx` | – | `DailyUsage` |
| `frontend/src/account/DataPrivacy.tsx` | – | `saveAsFile`, `DataPrivacy`, `DataPrivacy.download` |
| `frontend/src/account/Favorites.tsx` | – | `Favorites`, `Favorites.without`, `Favorites.remove` |
| `frontend/src/account/MyReviews.tsx` | – | `MyReviews`, `ReviewRow`, `ReviewRow.open`, `ReviewRow.save`, `ReviewRow.remove` |
| `frontend/src/account/PasswordForm.tsx` | – | `PasswordForm`, `PasswordForm.handleSubmit`, `PasswordField` |
| `frontend/src/account/PlacesMap.tsx` | – | `PlacesMap` |
| `frontend/src/account/PreferencesForm.tsx` | – | `PreferencesForm`, `Fields`, `Fields.change`, `Fields.save`, `Choice` |
| `frontend/src/account/SavedPlaces.tsx` | – | `byDistrict`, `SavedPlaces` |
| `frontend/src/account/TripSummary.tsx` | – | `load`, `TripSummary`, `Count` |
| `frontend/src/account/changePassword.ts` | – | `send`, `changePassword` |
| `frontend/src/account/focusSection.ts` | – | `focusSection` |
| `frontend/src/account/nextTrip.ts` | – | `nextTrip` |
| `frontend/src/account/useAccountData.ts` | – | `useAccountData` |
| `frontend/src/account/usePreferences.ts` | – | `usePreferences` |
| `frontend/src/api/account.ts` | – | `deleteAccount` |
| `frontend/src/api/accountData.ts` | – | `getSavedPlaces`, `getUsage`, `getMyReviews`, `getAccountExport`, `isPreferences`, `getPreferences`, `savePreferences`, `isFavorites`, `getFavorites`, `addFavorite`, `removeFavorite` |
| `frontend/src/api/auth.ts` | – | `authenticate`, `logIn`, `register` |
| `frontend/src/api/community.ts` | – | `sendPublic`, `sendAuth`, `getPlaceReviews`, `getMyReview`, `saveMyReview`, `deleteMyReview` |
| `frontend/src/api/contract.ts` | – | – |
| `frontend/src/api/explanations.ts` | – | `getExplanations` |
| `frontend/src/api/fieldErrors.ts` | – | `validationErrors`, `fieldErrorsFrom422`, `errorTypes` |
| `frontend/src/api/http.ts` | – | `apiUrl`, `request`, `postJson`, `readJson`, `detailMessage` |
| `frontend/src/api/paths.ts` | – | `getPaths` |
| `frontend/src/api/savedRoutes.ts` | – | `failure`, `isSummary`, `listRoutes`, `openRoute`, `hasItinerary`, `storedRouteOf`, `setTitle`, `renameRoute`, `saveDraft`, `deleteRoute` |
| `frontend/src/api/textEdits.ts` | – | `editByText`, `undoTextEdit`, `isResult` |
| `frontend/src/api/transit.ts` | – | `getTransit` |
| `frontend/src/api/trips.ts` | – | `requestBody`, `submitTripRequest` |
| `frontend/src/api/visits.ts` | – | `send`, `routeUrl`, `getVisit`, `searchPlaces`, `changeVisit`, `changeVisit.valid`, `markVisited` |
| `frontend/src/api/wakeApi.ts` | – | `wakeApi` |
| `frontend/src/assets/placePhoto.ts` | – | `placePhotoInfo`, `placePhoto`, `routeCoverPhoto` |
| `frontend/src/auth/AccountPage.tsx` | – | `AccountPage`, `AccountPage.handleSubmit` |
| `frontend/src/auth/AuthPage.tsx` | – | `AuthPage`, `AuthPage.switchTo`, `AuthPage.handleSubmit`, `failureOf`, `describedBy`, `FieldMessage`, `PrivacyNotice` |
| `frontend/src/auth/PrivacyParagraphs.tsx` | – | `PrivacyParagraphs` |
| `frontend/src/auth/session.ts` | – | `userIdFromToken`, `readRaw`, `parse`, `write`, `currentSession`, `saveSession`, `clearSession`, `logOutEverywhere`, `logOutOf`, `onLogOutElsewhere`, `onLogOutElsewhere.onStorage`, `refreshSession`, `endSessionOf`, `removeExpired`, `subscribe`, `subscribe.watchExpiry`, `subscribe.onChange`, `subscribe.onStorage`, `useSession`, `renewSession`, `loginNeeded`, `withSession` |
| `frontend/src/components/layout/Destination.tsx` | – | `Destination`, `Cover` |
| `frontend/src/components/layout/LanguageSwitch.tsx` | – | `LanguageSwitch` |
| `frontend/src/components/layout/usePageTitle.ts` | – | `usePageTitle` |
| `frontend/src/components/ui/Action.tsx` | – | `Action`, `Action.execute`, `Action.finish` |
| `frontend/src/components/ui/Dialog.tsx` | – | `Dialog`, `Dialog.dismiss` |
| `frontend/src/components/ui/Skeleton.tsx` | – | `bars`, `RoutesSkeleton`, `RouteSkeleton` |
| `frontend/src/components/ui/controls.ts` | – | – |
| `frontend/src/components/ui/formSubmit.ts` | – | `submitAction` |
| `frontend/src/components/ui/glass.tsx` | – | – |
| `frontend/src/components/ui/plain.tsx` | – | `Nothing`, `native`, `PlainCard`, `PlainButton`, `PlainTabs` |
| `frontend/src/i18n/en.ts` | – | `count`, `lower`, `kind` |
| `frontend/src/i18n/index.ts` | – | `stored`, `show`, `language`, `texts`, `chooseLanguage`, `onLanguage`, `useLanguage`, `useTexts`, `messageText`, `placeName` |
| `frontend/src/i18n/tr.ts` | – | `kind` |
| `frontend/src/main.tsx` | – | – |
| `frontend/src/motion/coverFlight.ts` | – | `useCoverFlight`, `landCover`, `landCover.rect`, `landCover.clean` |
| `frontend/src/motion/motion.ts` | – | `canMove`, `morphDialog`, `watchMotion`, `watchMotion.cancel` |
| `frontend/src/motion/traceRoute.ts` | – | `traceRoute` |
| `frontend/src/motion/useRouteMotion.ts` | – | `useRouteMotion`, `useRouteMotion.capture`, `useRouteMotion.release` |
| `frontend/src/routes/CardLine.tsx` | – | `CardLine`, `CardLine.amount`, `CardCharge` |
| `frontend/src/routes/FavoriteButton.tsx` | – | `FavoriteButton`, `FavoriteButton.toggle` |
| `frontend/src/routes/MyRoutesPage.tsx` | – | `MyRoutesPage`, `MyRoutesPage.reload`, `MyRoutesPage.settle`, `SavedRouteCard`, `SavedRouteCard.open`, `SavedRouteCard.close`, `SavedRouteCard.run`, `SavedRouteCard.submitTitle`, `changedOn`, `RouteHeading` |
| `frontend/src/routes/PlaceCommunity.tsx` | – | `formatReviewDate`, `PlaceCommunity`, `PlaceCommunity.showMore`, `PlaceCommunity.submitReview`, `PlaceCommunity.removeReview` |
| `frontend/src/routes/PlaceThumb.tsx` | – | `PlaceThumb` |
| `frontend/src/routes/RouteMap.tsx` | – | `el`, `tip`, `still`, `legPoints`, `pin`, `RouteMap`, `RouteMap.sizePins`, `RouteMap.legKey`, `RouteMap.look`, `RouteMap.path`, `RouteMap.walk`, `RouteMap.drawLine`, `RouteMap.drawLine.show`, `RouteMap.drawLine.hit`, `RouteMap.drawLine.hit.place`, `RouteMap.below`, `RouteMap.above`, `RouteMap.margins`, `RouteMap.focus`, `RouteMap.day`, `RouteMap.frameDay`, `RouteMap.fit` |
| `frontend/src/routes/RouteView.tsx` | – | `shownTransit`, `RouteView`, `RouteView.reload`, `LoadedRoute`, `LoadedRoute.chooseDay`, `LoadedRoute.onTabKey`, `LoadedRoute.change`, `LoadedRoute.applyText`, `TripPrefs`, `useScrollableStrip`, `useScrollableStrip.measure`, `Balance`, `DayMap`, `reveal`, `mapLegs`, `mapLegs.ferry`, `mapLegs.way`, `dayName`, `DayView`, `DayView.warningsOf`, `SaveDraft`, `SaveDraft.submit`, `useTransit`, `usePaths`, `useExplanations`, `useExplanations.forget`, `Explanation`, `TransitStatus`, `LegTransit`, `Stat`, `Warnings`, `Warnings.nameOf`, `bound`, `duration`, `isPrincesIsland`, `approxKm`, `isFerryCrossing`, `leg` |
| `frontend/src/routes/TextEditor.tsx` | – | `assistantSummary`, `TextEditor`, `TextEditor.position`, `TextEditor.run`, `TextEditor.takeBack`, `TextEditor.send`, `TextEditor.onOutside`, `TextEditor.dismiss`, `TextEditor.onEscape`, `TextEditor.clearChat`, `Outcome` |
| `frontend/src/routes/VisitDialogs.tsx` | – | `Link`, `Refusal`, `VisitDialog`, `AddVisit`, `AddVisit.search` |
| `frontend/src/routes/VisitedButton.tsx` | – | `VisitedButton`, `VisitedButton.toggle` |
| `frontend/src/routes/cardPricing.ts` | – | `pricingOf`, `visitPricing`, `cardName`, `cardPrice`, `checkedDate`, `routeCosts`, `stopCost`, `admissionText`, `stopPayment` |
| `frontend/src/routes/landmarks.ts` | – | – |
| `frontend/src/routes/mapNames.ts` | – | `pinPlaces`, `keepNames`, `keepNames.update`, `keepNames.soon` |
| `frontend/src/routes/mapPoints.ts` | – | `dayPoints`, `wheelWhileFocused`, `tileUrlFrom` |
| `frontend/src/routes/mapSigns.ts` | – | `letter`, `shape`, `signImage`, `signImage.face` |
| `frontend/src/routes/mapStyle.ts` | – | `grow`, `appear`, `kinds`, `ways`, `places`, `inLanguages`, `sights`, `parks`, `labels`, `streetNames` |
| `frontend/src/routes/quickEdits.ts` | – | `quickEdits`, `quickEdits.name`, `quickEdits.count` |
| `frontend/src/routes/routeChanges.ts` | – | `routeChanges`, `routeChanges.visits`, `routeChanges.stayKey` |
| `frontend/src/routes/textEditCopy.ts` | – | `changeText`, `isWarning`, `noticeText`, `rejectionText`, `supportedText` |
| `frontend/src/routes/tileLayer.ts` | – | `pictureTiles`, `hasWebGL`, `tileLayer`, `tileLayer.change`, `tileLayer.failed`, `tileLayer.fallBack`, `tileLayer.wait` |
| `frontend/src/routes/transitFormat.ts` | – | `ride`, `badgeName`, `suggestionParts`, `suggestionText`, `legNotice`, `legPaths`, `tipDirection`, `luminance`, `lineColors`, `mapsUrl` |
| `frontend/src/routes/useSheet.ts` | – | `snapSheet`, `useSheet`, `useSheet.heights`, `useSheet.current`, `useSheet.place`, `useSheet.settle`, `useSheet.settle.finish`, `useSheet.settle.tick`, `useSheet.release`, `useSheet.onPointerDown`, `useSheet.onPointerMove` |
| `frontend/src/routes/vectorLayer.ts` | – | `onAdd`, `onRemove`, `vectorLayer` |
| `frontend/src/routes/visitFormat.ts` | – | `cost`, `clock`, `kurus` |
| `frontend/src/routes/warnings.ts` | – | `warningText` |
| `frontend/src/trip/PlacePicker.tsx` | – | `PlacePicker`, `PlacePicker.change`, `PlacePicker.find`, `PlacePicker.put` |
| `frontend/src/trip/PlanningPhotos.tsx` | – | `PlanningPhotos`, `PlanningPhotos.settle` |
| `frontend/src/trip/StayPicker.tsx` | – | `StayPicker` |
| `frontend/src/trip/TripForm.tsx` | – | `withDefaults`, `withDefaults.own`, `TripForm`, `TripForm.atMidnight`, `TripForm.update`, `TripForm.clearError`, `TripForm.changeStay`, `TripForm.stepDays`, `TripForm.toggleInterest`, `TripForm.handleSubmit`, `TripForm.errorId`, `TripForm.describedBy`, `Section`, `formMessage`, `FieldError`, `Choices` |
| `frontend/src/trip/budget.ts` | – | `normalizeBudget` |
| `frontend/src/trip/icons.tsx` | – | `InterestIcon` |
| `frontend/src/trip/summary.ts` | – | `parseDate`, `untilIstanbulMidnight`, `todayInIstanbul`, `tripDay`, `inLanguage`, `formatDay`, `formatLongDay`, `formatFullDay`, `formatWeekday`, `formatDayMonth`, `dateRange`, `parseBudget`, `formatLira` |
| `frontend/src/trip/types.ts` | – | – |
| `frontend/src/trip/usePlanningShow.ts` | – | `usePlanningShow`, `usePlanningShow.loadNext`, `usePlanningShow.step`, `bringIntoView` |
| `frontend/src/usePageHistory.ts` | – | `entryOf`, `usePageHistory`, `usePageHistory.onPopState` |

## CMP-02: Accounts and administration

| Module | Classes | Functions |
|---|---|---|
| `backend/app/account/service.py` | – | `saved_places`, `usage_today`, `my_reviews`, `favorites_of`, `add_favorite`, `remove_favorite`, `preferences_of`, `save_preferences`, `export_account` |
| `backend/app/admin/llm_usage.py` | `UsageRow` | `usage_rows`, `build_report`, `llm_usage` |
| `backend/app/admin/places.py` | `PlaceNotFoundError`, `WikidataConflictError` | `set_place_active`, `admin_deactivated_places` |
| `backend/app/auth/admin_setup.py` | `AdminSetupError` | `checked_email`, `check_password`, `create_admin`, `remove_admin`, `main`, `_required`, `_default_session` |
| `backend/app/auth/emails.py` | – | `normalize_email`, `is_valid_email` |
| `backend/app/auth/passwords.py` | – | `hash_password`, `verify_password`, `needs_rehash`, `_dummy_hash`, `verify_dummy`, `common_passwords`, `is_common_password`, `password_problem` |
| `backend/app/auth/service.py` | `EmailTakenError` | `email_exists`, `register_user`, `authenticate`, `change_password`, `delete_account` |
| `backend/app/auth/throttle.py` | `_Entry`, `LoginThrottle` | `LoginThrottle.__init__`, `LoginThrottle.begin_attempt`, `LoginThrottle.retry_after`, `LoginThrottle.record_success`, `LoginThrottle.tracked_keys`, `LoginThrottle._retry_after`, `LoginThrottle._count_failure`, `LoginThrottle._limit_size`, `LoginThrottle._is_blocked`, `LoginThrottle._is_live` |
| `backend/app/auth/tokens.py` | `InvalidAccessTokenError`, `AccessToken` | `utcnow`, `create_access_token`, `decode_access_token` |
| `backend/manage.py` | – | – |

## CMP-03: Candidate selection and place search

| Module | Classes | Functions |
|---|---|---|
| `backend/app/candidates/selection.py` | – | `district_of_area`, `find_area_anchor`, `_tr_lower`, `_contains_word`, `is_princes_island`, `_is_anatolian_side`, `_district_from_coordinates`, `resolve_district`, `resolve_closed_weekdays`, `to_prompt_candidate_dict`, `compute_candidate_score`, `effective_category_weight`, `_to_candidate_place`, `rank_and_select_candidates`, `rank_and_select_candidates._sort_key`, `select_candidates`, `select_candidates_for_route` |
| `backend/app/geo/istanbul.py` | – | `boundary_ring`, `is_in_istanbul`, `_inside` |
| `backend/app/places/search.py` | `PlaceRow` | `rank_places`, `rank_places_of_area`, `_from_a_word`, `find_places_by_name`, `search_places`, `_active_places`, `find_places_by_category`, `_match`, `_check_limit`, `_order` |

## CMP-04: Route generation and text edits

| Module | Classes | Functions |
|---|---|---|
| `backend/app/explanations/service.py` | – | `translate_route`, `_translate_missing`, `_in_another_language`, `_to_translate`, `_stored`, `source_hash`, `_lock_key` |
| `backend/app/generation/checked_route.py` | `RepairedRoute`, `DayDoesNotFit`, `RequiredPlacesDoNotFit` | `repair_or_own_route`, `repair_or_own_route.repaired` |
| `backend/app/generation/route_inputs.py` | – | `entry_budget_try`, `day_visit_minutes`, `engine_fees`, `prompt_candidate`, `trip_preferences` |
| `backend/app/generation/service.py` | – | `get_session_factory`, `get_route_completion`, `generate_route`, `_generate_route`, `stage2_seconds`, `with_explanations`, `_blocked_required_places`, `_candidate_query`, `_preferences`, `_rules`, `_link_calls`, `_unavailable` |
| `backend/app/generation/usage.py` | – | `has_generations_left`, `has_text_edits_left`, `has_translations_left`, `count_generation`, `count_text_edit`, `count_translation`, `_count`, `seconds_until_midnight`, `daily_limit_reached`, `text_edit_limit_reached` |
| `backend/app/llm/areas.py` | – | `is_asian_side`, `_km`, `area_of`, `area_neighbours` |
| `backend/app/llm/call_log.py` | `DbCallRecorder` | `DbCallRecorder.__init__`, `DbCallRecorder.__call__` |
| `backend/app/llm/client.py` | `LLMCallRecord`, `AttemptResult`, `LLMClient` | `_provider`, `_outcome_of`, `_log_failure`, `_quiet_litellm_logging`, `_answer_text`, `_usage`, `LLMClient.__init__`, `LLMClient.clock`, `LLMClient.attempt`, `LLMClient._attempt`, `LLMClient._request`, `LLMClient._call`, `_api_keys`, `route_client`, `edit_client`, `translation_client` |
| `backend/app/llm/edit_parser.py` | `PlaceMatch`, `PlaceLookup`, `_Model`, `PlaceAddition`, `PlaceMove`, `DaySwap`, `PlaceReplacement`, `AccommodationEdit`, `VisitDurationEdit`, `RouteEdit`, `EditNotice`, `EditAccepted`, `EditReply`, `EditClarification`, `EditRejected`, `EditLookupArea`, `EditUnavailable`, `_NoChangeError`, `_Wording`, `_Named`, `_Addition`, `_Move`, `_Replacement`, `_Resolver` | `PlaceMatch.id`, `PlaceMatch.name`, `PlaceMatch.name_en`, `PlaceMatch.district`, `PlaceLookup.__call__`, `parse_edit`, `_masked`, `_feedback`, `_interpret`, `_NoChangeError.__init__`, `_clarify`, `_amount`, `_capitalized`, `_turkish_capitalized`, `_Wording.label`, `_Wording.weight_option`, `_english_days`, `_english_minutes`, `_turkish_minutes`, `_parse_clock_minute`, `_format_clock_minute`, `_normalize_transit_modes`, `_english_walking`, `_turkish_walking`, `_budget_option`, `_Named.name`, `_Named.name_en`, `_Named.district`, `_names`, `_joined_names`, `_called`, `_place_label`, `_distinct_labels`, `_district_matches`, `_in_district`, `_with_suffix`, `_beginning_of`, `_shortened_or_with_suffix`, `_shortened_or_with_suffix_joined`, `_named_places`, `_named_places.matching`, `_Resolver.__init__`, `_Resolver.resolve`, `_Resolver._budget`, `_Resolver._day_count`, `_Resolver._weight`, `_Resolver._resolve_target_place`, `_Resolver._add`, `_Resolver._find_route_place`, `_Resolver._remove`, `_Resolver._move`, `_Resolver._pick_candidate`, `_Resolver._replace`, `_Resolver._day_hours`, `_Resolver._visit_duration`, `_Resolver._start_date`, `_Resolver._meal_times`, `_Resolver._search`, `_Resolver._ambiguous`, `_Resolver._single`, `_Resolver._build`, `_Resolver._adds_and_removes`, `_Resolver._place_additions` |
| `backend/app/llm/edit_prompts.py` | `Clarification`, `ChatTurn`, `EditRequest`, `RoutePlace`, `RouteMeal`, `CandidateHint`, `TransitRide`, `TransitLegHint`, `TransitAnswers`, `WeatherDaySummary`, `MuseumCardVisit`, `MuseumCardFigures`, `EditRouteContext` | `_no_nul`, `_system_message`, `_rating_data`, `_marks_data`, `_place_data`, `_meal_data`, `_candidate_data`, `_transit_data`, `_weather_data`, `_day_data`, `build_edit_messages`, `parse_edit_answer` |
| `backend/app/llm/masking.py` | – | `_mask_phone`, `_mask_phones`, `mask_personal_data` |
| `backend/app/llm/prompts.py` | `TripPreferences`, `PromptCandidate` | `_system_message`, `_required_rule`, `_shorten`, `_candidate_data`, `_day_data`, `_trip_data`, `build_route_messages`, `parse_route_answer`, `close_json_end`, `_closed_at_the_end`, `strip_code_fence` |
| `backend/app/llm/repair_prompts.py` | – | `build_repair_messages`, `parse_repair_answer`, `make_repair_callback`, `make_repair_callback.correct` |
| `backend/app/llm/route_generation.py` | `LLMRouteResult` | `check_route_answer`, `generate_llm_route`, `_feedback` |
| `backend/app/llm/translation.py` | `Explanation` | `build_translation_messages`, `parse_translations`, `translate_explanations` |
| `backend/app/text_edits/apply.py` | `Notice`, `MergedEdit`, `Applied`, `Unchanged` | `_merge_accommodation_stops`, `merge_edit`, `apply_without_llm`, `apply_to_stored`, `store_edit`, `_ids`, `day_for`, `_nearest_day`, `_nearest_day.nearest`, `unavailable_places`, `marked_visits`, `on_named_days`, `back_on_their_days`, `moved_from_named_day`, `_distances`, `_reordered`, `_repaired`, `with_planned_fees`, `accommodation_days_for`, `rules_for`, `interests_of`, `accommodation_of` |
| `backend/app/text_edits/museum_card.py` | – | `museum_card_context`, `_lira`, `_valid_days`, `_differs_from_ticket`, `_visit`, `_extra` |
| `backend/app/text_edits/regenerate.py` | `_Levels` | `regenerate`, `regenerate.arranged`, `_Levels.__init__`, `_level`, `_effective_weights`, `_days_of_marked`, `_candidates`, `_closed_on_every_day`, `_place_data`, `with_left_out`, `_recalculated`, `_recalculated.planned` |
| `backend/app/text_edits/service.py` | `_Before` | `_wants_weather`, `_find_place_anchor`, `_mentioned_area`, `_normalized_answer`, `_answer_confirms`, `_answer_cancels`, `edit_route_by_text`, `_edit`, `_apply`, `_changes`, `_level`, `_notices`, `_names`, `_before_closed_place_ids`, `_new_warnings`, `_schedule_conflict`, `_suggested_places`, `_is_indoor`, `_clock_str`, `_day_hour_str`, `_weekday_hours`, `_hours_on_visit_day`, `_closed_weekdays`, `_other_hours`, `_hours_on_trip_days`, `_with_trip_hours`, `_average_ratings`, `_format_warnings`, `_legs_from_accommodation`, `_context`, `_nearest_area_candidates`, `_hint_rows`, `_hints`, `_with_favorites`, `_assistant_candidates`, `_link_calls`, `_unavailable` |
| `backend/app/text_edits/topics.py` | – | `conversation`, `mentions`, `topics_of` |
| `backend/app/text_edits/transit_lines.py` | – | `_named_days`, `days_asked_about`, `transit_answers`, `_hint` |
| `backend/app/text_edits/undo.py` | `UndoSnapshot` | `snapshot_before_edit`, `_kept_plan`, `undo_last_edit` |
| `backend/app/weather/client.py` | `WeatherUnavailableError`, `DailyWeather`, `WeatherClient`, `OpenMeteoClient` | `WeatherClient.forecast`, `wmo_condition`, `_default_get`, `OpenMeteoClient.__init__`, `OpenMeteoClient.forecast`, `_parse_daily` |
| `backend/app/weather/met_norway.py` | `MetNorwayClient` | `forget_answer`, `condition_of`, `MetNorwayClient.__init__`, `MetNorwayClient.forecast`, `MetNorwayClient._all_days`, `_parse_days`, `_number` |
| `backend/app/weather/service.py` | `WeatherForecast`, `WeatherCache`, `FirstAnswerClient` | `WeatherCache.__init__`, `WeatherCache.get`, `WeatherCache.put`, `FirstAnswerClient.__init__`, `FirstAnswerClient.forecast`, `get_weather_cache`, `get_weather_client`, `get_trip_weather` |

## CMP-05: Route engine

| Module | Classes | Functions |
|---|---|---|
| `backend/app/route_engine/admission_catalog.py` | `SharedTicket`, `ValidityPolicy`, `Coverage`, `CardPolicy`, `AdmissionCatalog` | `ValidityPolicy.__post_init__`, `ValidityPolicy.end`, `Coverage.verified`, `Coverage.confirmed`, `CardPolicy.__post_init__`, `admission_catalog` |
| `backend/app/route_engine/admissions.py` | `AdmissionVisit` | `to_lira`, `entry_in_time`, `card_quote`, `_admission_amount`, `_coverage`, `_eligible`, `_shared_parents`, `_admissions`, `_windows`, `_comparison`, `_explanation`, `_totals`, `price_admissions` |
| `backend/app/route_engine/costs.py` | `FeeRow`, `PlaceFees`, `Fee`, `DayPlanCosts`, `DayCost`, `RouteTotals`, `CostCheck` | `Fee.quote`, `DayPlanCosts.per_day`, `lookup_fee`, `card_price_caps`, `day_plan_costs`, `check_costs`, `_fee_warnings`, `shared_ticket_visits`, `split_total`, `load_place_fees` |
| `backend/app/route_engine/directions.py` | `DirectionsClient` | `DirectionsClient.__init__`, `DirectionsClient.__repr__`, `DirectionsClient.shapes`, `_parse`, `_without_repeats`, `directions_client_from_settings` |
| `backend/app/route_engine/distance.py` | `StraightLine`, `Coordinate`, `TravelEstimate`, `OrsUnavailableError`, `OrsCooldown`, `OrsClient` | `StraightLine.__post_init__`, `StraightLine.kmh`, `straight_line_from_settings`, `TravelEstimate.minutes`, `TravelEstimate.estimated`, `OrsUnavailableError.__init__`, `OrsCooldown.__init__`, `OrsCooldown.remaining`, `OrsCooldown.pause`, `haversine_meters`, `straight_line_estimate`, `urllib_post`, `_chunks`, `OrsClient.__init__`, `OrsClient.__repr__`, `OrsClient.matrix`, `OrsClient._request`, `_parse_matrix`, `_is_grid`, `ors_client_from_settings`, `_coordinates`, `_ask_ors`, `get_travel_matrix`, `_routed`, `_store`, `get_travel_from_point`, `get_travel_to_point`, `_on_island` |
| `backend/app/route_engine/fallback.py` | `RequiredPlacesDoNotFitError` | `own_route`, `own_route.load`, `own_route.leg` |
| `backend/app/route_engine/hours.py` | `OpeningInterval`, `PlaceHours` | `OpeningInterval.valid_on`, `_contains`, `classify_visit`, `earliest_open_start`, `visit_hours_warnings`, `check_opening_hours`, `load_place_hours` |
| `backend/app/route_engine/load.py` | – | `daily_load_limit`, `day_load_minutes`, `check_day_load` |
| `backend/app/route_engine/reorder.py` | – | `day_travel_minutes`, `_closed`, `_nearest_neighbor`, `reorder_day`, `reorder_day.cost`, `reorder_day.check`, `reorder_day.time_left`, `reorder_day.take`, `reorder_route` |
| `backend/app/route_engine/repair.py` | `Repair`, `_State`, `_Search` | `repair_route`, `_visit_count`, `_usable`, `_Search.__init__`, `_Search.time_left`, `_Search.state`, `_Search._rank`, `_Search.evaluate`, `_Search._reordered`, `_Search.repair`, `_Search._meals`, `_Search._better_meals`, `_Search._keep`, `_Search._step`, `_Search._shrink`, `_Search._smaller`, `_Search._states`, `_Search._neighbors`, `_Search._admission_neighbors`, `_Search._near_first`, `_Search._near_first.distance`, `_Search._in_time`, `_Search._card_can_expire`, `_Search._unused`, `_Search._without`, `_Search._move_anywhere`, `_Search._move_within_day`, `_Search._move_to_other_days`, `_Search._exchange_with_other_days`, `_Search._exchange_with_other_days.travel`, `_Search._exchange_with_other_days.insertions`, `_Search._replace`, `_Search._remove`, `_unpriced_card_visits`, `_unknown_costs`, `_hides_excess`, `_over_budget`, `_card_plateau`, `_better_without_a_meal`, `_violations`, `_day_meals`, `_added_day_meal`, `_travel_first`, `_size` |
| `backend/app/route_engine/required.py` | – | `required_place_reasons`, `with_required_warnings` |
| `backend/app/route_engine/timeline.py` | `MealWindow`, `DayPlanTimes`, `DayAccommodationPlan`, `TravelTimes`, `_Leg`, `_DayPlan` | `_minute`, `day_plan_times`, `day_plan_times_with_overrides`, `day_plan_times_by_day`, `DayAccommodationPlan.active`, `accommodation_days_from_constraints`, `estimate_transit_minutes`, `_as_transit_estimate`, `with_transit_travel_times`, `walking_limit`, `choose_leg`, `_meal`, `_accommodation_stop`, `_leg_from_point`, `_leg_to_point`, `_legs`, `_plan_day`, `_plan_day.add_meal`, `_plan_day.add_slot_events`, `_build_day`, `build_timeline`, `load_visit_minutes` |
| `backend/app/route_engine/validate.py` | `PlaceData`, `TripRules`, `Validation` | `Validation.violations`, `_route_order`, `validate_route`, `visits_of`, `revalidate_route`, `load_place_data`, `with_visit_duration_overrides` |
| `backend/app/route_engine/warning_codes.py` | – | – |
| `backend/app/route_paths/service.py` | `_Leg`, `PathLookup` | `PathLookup.__init__`, `PathLookup.find`, `PathLookup._known`, `PathLookup._ask`, `PathLookup._may_send`, `_chains`, `_pin_to_pin`, `_rounded`, `_is_ferry`, `_legs`, `street_paths`, `get_path_lookup`, `get_directions_client` |

## CMP-06: Saved routes and manual edits

| Module | Classes | Functions |
|---|---|---|
| `backend/app/community/service.py` | – | `_active_place_or_404`, `_review_item`, `_review_aggregates`, `list_place_reviews`, `get_my_review`, `upsert_my_review`, `delete_my_review` |
| `backend/app/manual_edits/service.py` | `EditRefusedError`, `DayDoesNotFitError`, `PlannedVisit` | `EditRefusedError.__init__`, `DayDoesNotFitError.__init__`, `planned_visits`, `remove_visit`, `move_visit`, `add_visit`, `with_place_removed`, `with_place_required`, `recalculate`, `_find`, `_with_places`, `planned_fee`, `_travel_times`, `_accommodation`, `_warning_order` |
| `backend/app/meals/dishes.py` | `Dish` | `_lunch`, `_dinner` |
| `backend/app/meals/suggestions.py` | – | `_area`, `_candidates`, `suggest_dishes` |
| `backend/app/saved_routes/service.py` | – | `list_routes`, `stored_days`, `stored_route`, `visited_place_ids`, `mark_visited`, `unmark_visited`, `visit_details`, `inactive_place_warnings`, `set_title`, `replace_route_plan`, `delete_route`, `delete_expired_drafts`, `create_draft`, `_stop`, `_places`, `_interests`, `_accommodation` |
| `backend/app/transit/client.py` | `TransitUnavailableError`, `TransitLimitError`, `TransitClient`, `GoogleRoutesClient` | `_google_allowed_modes`, `_matches_modes`, `TransitClient.transit`, `_connection`, `_read`, `https_post`, `https_post.shut`, `_seconds`, `_minutes`, `_unexpected`, `_object`, `_list`, `_count`, `_text`, `_path`, `_name`, `_line`, `parse_answer`, `_suggestion`, `_parse_route`, `_location`, `GoogleRoutesClient.__init__`, `GoogleRoutesClient.__repr__`, `GoogleRoutesClient.transit` |
| `backend/app/transit/polyline.py` | – | `_values`, `decode_polyline` |
| `backend/app/transit/service.py` | `TransitBusyError`, `AccountLimitError`, `TransitCache`, `TransitCalls`, `_Leg` | `_rounded`, `_key`, `TransitCache.__init__`, `TransitCache.__len__`, `TransitCache.get`, `TransitCache.purge`, `TransitCache._purge`, `TransitCache.sweep_every`, `TransitCache.sweep_every.run`, `TransitCache.put`, `_settled`, `TransitCalls.__init__`, `TransitCalls.pending`, `TransitCalls.used`, `TransitCalls.ask`, `TransitCalls._count`, `TransitCalls._start`, `TransitCalls._finished`, `TransitCalls.shutdown`, `get_transit_cache`, `get_transit_calls`, `get_transit_client`, `departure_time`, `_thin`, `_thinned`, `_status`, `_Leg.key`, `_legs`, `_call`, `suggest_transit`, `stored_suggestions`, `fetch_transit_durations` |

## CMP-07: Place data pipeline

| Module | Classes | Functions |
|---|---|---|
| `data/scripts/check_google_places.py` | `GooglePlacesError`, `GoogleQuotaError`, `GooglePlacesLookup`, `PlaceCheckResult`, `VerificationReport`, `GooglePlacesClient` | `_is_finite_number`, `_haversine_meters`, `_today_in_istanbul`, `_parse_iso_date`, `_resolve_api_key`, `GooglePlacesLookup.lookup_place`, `google_periods_to_intervals`, `normalize_intervals_for_compare`, `compare_place_with_google`, `GooglePlacesClient.__init__`, `GooglePlacesClient.lookup_place`, `select_places_for_check`, `check_places`, `format_verification_report`, `main` |
| `data/scripts/clean_places.py` | – | `point_in_polygon`, `_get_istanbul_polygon`, `is_within_istanbul_province`, `should_keep_place`, `normalize_text`, `normalize_address`, `normalize_url`, `compute_popularity_score`, `parse_time_to_minutes`, `expand_days_range`, `parse_opening_hours_to_intervals`, `parse_fee_raw`, `resolve_duplicate_wikidata_places`, `clean_places_dataset`, `rank_top_places`, `apply_verified_and_museum_data`, `run_clean_pipeline` |
| `data/scripts/collect_places.py` | `CollectionError`, `BoundingBox`, `RawOsmPlace`, `WikidataEntity`, `WikidataValidationIssue`, `WikidataAuditResult`, `CollectedPlaceRecord`, `OverpassCollector`, `WikidataCollector`, `CategoryCoverage` | `BoundingBox.contains`, `BoundingBox.to_overpass_bbox`, `classify_osm_tags`, `normalize_wikidata_id`, `normalize_http_url`, `extract_address`, `build_overpass_query`, `parse_overpass_element`, `parse_overpass_response`, `OverpassCollector.__init__`, `OverpassCollector.collect`, `OverpassCollector._fetch_overpass_payload`, `build_wikidata_sparql_query`, `parse_wkt_point`, `haversine_km`, `_fold_label`, `labels_conflict`, `validate_wikidata_links`, `count_unchecked_wikidata_coords`, `format_wikidata_audit_report`, `_places_to_audit_osm`, `audit_places_wikidata`, `parse_wikidata_response`, `_binding_str`, `WikidataCollector.__init__`, `WikidataCollector.collect`, `WikidataCollector._fetch_batches`, `WikidataCollector._execute_batch_query`, `compute_osm_tag_completeness`, `build_coverage_report`, `format_coverage_report`, `merge_osm_and_wikidata`, `_find_latest_cached_file`, `collect_istanbul_places`, `main` |
| `data/scripts/load_places.py` | – | `_parse_iso_date`, `parse_incomplete_categories_from_report`, `format_load_report`, `load_places_to_db`, `run_load_pipeline`, `main` |

## CMP-08: Data model

| Module | Classes | Functions |
|---|---|---|
| `backend/app/db/base.py` | `Base` | – |
| `backend/app/db/session.py` | – | `get_engine`, `get_sessionmaker`, `get_db` |
| `backend/app/models/community.py` | `PlaceFavorite`, `PlaceReview` | – |
| `backend/app/models/place.py` | `Category`, `Place`, `PlaceExtraCategory`, `PlaceOpeningHours`, `PlaceFee` | – |
| `backend/app/models/route.py` | `Route`, `RouteInterest`, `RouteStop`, `VisitedPlace`, `ExplanationTranslation` | `Route.pricing_snapshot` |
| `backend/app/models/rules.py` | – | `inside_istanbul`, `http_link`, `max_length` |
| `backend/app/models/support.py` | `TravelTime`, `LlmCall` | – |
| `backend/app/models/user.py` | `User` | – |
| `backend/migrations/env.py` | – | `include_object`, `database_url`, `run_migrations_offline`, `run_migrations_online` |
| `backend/migrations/versions/20261031_0001_enable_postgis.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261101_0002_create_schema.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261102_0003_seed_categories.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261119_0004_admin_deactivation.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261128_0005_usage_counts.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261219_0006_admission_pricing.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261219_0007_accommodation_stops.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261222_0008_undo_snapshot.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261223_0009_place_reviews.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261224_0010_token_version.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261224_0011_preferences.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261224_0012_place_favorites.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261224_0013_visited_places.py` | – | `upgrade`, `downgrade` |
| `backend/migrations/versions/20261224_0014_explanation_translations.py` | – | `upgrade`, `downgrade` |

## Shared

| Module | Classes | Functions |
|---|---|---|
| `backend/app/api/deps.py` | – | `get_app_settings`, `get_current_user`, `require_admin`, `client_ip`, `get_login_throttle`, `get_ors_client`, `get_owned_route_or_404`, `lock_route_for_change`, `_owned_route`, `_route_not_found`, `_not_authenticated` |
| `backend/app/api/errors.py` | – | `field_error_response`, `validation_error_handler`, `_first_per_field`, `field_error`, `too_many_attempts` |
| `backend/app/api/routes/account.py` | – | `delete_my_account`, `change_my_password`, `my_places`, `my_usage`, `list_my_reviews`, `my_preferences`, `replace_my_preferences`, `my_favorites`, `add_my_favorite`, `remove_my_favorite`, `export_my_data` |
| `backend/app/api/routes/admin.py` | – | `get_llm_usage`, `update_place`, `list_deactivated_places` |
| `backend/app/api/routes/auth.py` | – | `register`, `login`, `token_for` |
| `backend/app/api/routes/health.py` | – | `liveness`, `readiness` |
| `backend/app/api/routes/places.py` | `PlaceSearchResult` | `search_places` |
| `backend/app/api/routes/reviews.py` | – | `read_place_reviews`, `read_my_review`, `save_my_review`, `remove_my_review` |
| `backend/app/api/routes/routes.py` | – | `plan_route`, `my_routes`, `open_route`, `change_title`, `delete_saved_route`, `visit_of_place`, `edit_by_text`, `undo_text_edit`, `transit_suggestions`, `day_paths`, `explanations_in_language`, `mark_as_visited`, `unmark_as_visited` |
| `backend/app/api/routes/visits.py` | – | `remove`, `move`, `add`, `_store`, `_refused` |
| `backend/app/core/clock.py` | – | `utcnow`, `today_in_istanbul` |
| `backend/app/core/config.py` | `Settings`, `AdminSetupSettings` | `normalize_database_url`, `Settings._use_psycopg_driver`, `Settings._empty_key_is_no_key`, `Settings._split_origins`, `Settings._empty_jwt_secret_is_unset`, `Settings._split_route_models`, `Settings._check_route_models`, `Settings._check_header_name`, `Settings._whole_minute`, `Settings._check_day_plan_times`, `Settings._check_day_plan_times.minute`, `Settings._check_jwt_secret`, `Settings.jwt_secret`, `AdminSetupSettings._empty_is_unset`, `get_settings` |
| `backend/app/core/log_setup.py` | `RequestLogMiddleware` | `configure_logging`, `_missing`, `_all_missing`, `missing_key_warnings`, `log_missing_keys`, `route_template`, `RequestLogMiddleware.__init__`, `RequestLogMiddleware.__call__`, `RequestLogMiddleware.__call__.send_and_note_status` |
| `backend/app/core/text.py` | – | `_closes`, `_without_punctuation`, `fold`, `joined` |
| `backend/app/core/text_language.py` | – | `language_of` |
| `backend/app/main.py` | – | `create_app` |
| `backend/app/schemas/account.py` | `MyPlace`, `MyPlaces`, `DailyAllowance`, `DailyUsage`, `MyReview`, `MyReviews`, `Favorite`, `Favorites`, `Preferences`, `AccountRecord`, `AccountExport` | `_each_once` |
| `backend/app/schemas/admin.py` | `PlaceActiveChange`, `AdminPlace`, `DeactivatedPlace`, `LlmUsageByProvider`, `LlmUsageDay`, `LlmUsageReport` | – |
| `backend/app/schemas/admission_pricing.py` | `PricingModel`, `SourceEvidence`, `FeeQuote`, `AdditionalCharge`, `VisitAdmissionPricing`, `CardQuote`, `CardWindow`, `CardPurchase`, `CardComparison`, `PricingTotal`, `DayAdmissionPricing`, `PricingExplanation`, `AdmissionPricingV1` | `FeeQuote.verified` |
| `backend/app/schemas/auth.py` | `RegisterRequest`, `LoginRequest`, `TokenResponse`, `AccountDeletionRequest`, `PasswordChangeRequest` | `_valid_email`, `_password_rules` |
| `backend/app/schemas/candidate.py` | `AccommodationStop`, `DayHoursOverride`, `MealTimesOverride`, `RouteConstraints`, `CandidateQueryParams`, `CandidatePlace` | `AccommodationStop._normalize_minutes`, `DayHoursOverride._check_span`, `MealTimesOverride._check_gap`, `RouteConstraints._dedupe_transit_modes`, `RouteConstraints._parse_override_keys`, `RouteConstraints._check_disjoint_place_lists`, `CandidateQueryParams._validate_params`, `CandidatePlace.place_id`, `CandidatePlace.main_category` |
| `backend/app/schemas/community.py` | `ReviewUpsertRequest`, `PublicReviewItem`, `PlaceReviewSummary`, `PlaceReviewsResponse`, `MyReviewResponse`, `PlaceReviewMutationResponse` | `ReviewUpsertRequest._normalize_comment` |
| `backend/app/schemas/dates.py` | – | `iso_date` |
| `backend/app/schemas/errors.py` | `FieldError`, `FieldErrorResponse` | – |
| `backend/app/schemas/llm_edit.py` | `_Change`, `SetBudget`, `SetCategoryWeight`, `SetMaxWalking`, `SetDayCount`, `AddPlace`, `RemovePlace`, `MovePlace`, `SwapDays`, `ReplacePlace`, `SetPace`, `SetBudgetLevel`, `SetAccommodationStop`, `SetDayHours`, `SetVisitDuration`, `SetVisitorType`, `SetStartDate`, `SetTransitModes`, `SetMealTimes`, `LLMEditAnswer` | `_no_nul`, `_clock_time`, `_exactly_one`, `SetBudget._check`, `SetDayCount._check`, `SetDayHours._check`, `SetStartDate._check`, `SetMealTimes._check`, `LLMEditAnswer._check_kind` |
| `backend/app/schemas/llm_route.py` | `LLMStop`, `LLMDay`, `LLMRoute` | `_no_nul`, `LLMRoute._check_days_and_places` |
| `backend/app/schemas/manual_edit.py` | `VisitMove`, `VisitAdd` | – |
| `backend/app/schemas/place.py` | `PlaceMatch` | – |
| `backend/app/schemas/route.py` | `MealSuggestion`, `RouteStop`, `RouteDay`, `RouteWarning`, `Route` | `RouteStop._check_stop`, `RouteDay._check_positions_and_times`, `RouteWarning._check_place`, `Route.check_admission_pricing`, `Route._check_route` |
| `backend/app/schemas/route_paths.py` | `LegPath`, `DayPaths` | – |
| `backend/app/schemas/stored_route.py` | `RouteSummary`, `MyRoutes`, `StoredAccommodation`, `StoredTrip`, `StoredPlace`, `DayTotal`, `StoredPreferences`, `StoredRoute`, `VisitedPlaces`, `TitleChange`, `HoursInterval`, `HoursOnDate`, `CurrentFee`, `VisitDetails`, `ExplanationRequest`, `TranslatedExplanation`, `ExplanationTranslations` | `_no_nul`, `_is_visible`, `_has_visible_character` |
| `backend/app/schemas/text_edit.py` | `TextEditRequest`, `TextEditUndo`, `SuggestedPlace`, `TextEditChange`, `TextEditNotice`, `TextEditApplied`, `TextEditUnchanged`, `TextEditReply`, `TextEditClarification`, `TextEditRejected` | – |
| `backend/app/schemas/transit.py` | `TransitLine`, `TransitSuggestion`, `TransitLeg`, `RouteTransit` | – |
| `backend/app/schemas/trip.py` | `Accommodation`, `TripRequest` | `optional_in_typescript`, `_not_in_past`, `_one_to_seven`, `_positive`, `_at_least_one`, `_no_nul`, `Accommodation._in_istanbul`, `TripRequest._last_day_exists`, `TripRequest._null_is_left_out` |

## Test tooling

| Module | Classes | Functions |
|---|---|---|
| `backend/scripts/llm_smoke_check.py` | `RouteRequest`, `Probe`, `RouteFigures`, `EditProbe` | `_budgets`, `_hard_candidates`, `route_request`, `required_trip`, `Probe.__init__`, `Probe.completion`, `Probe.parse`, `Probe.parse_tiny`, `Probe.record`, `_matches_interests`, `_weekday`, `_closed_on_a_trip_day`, `_words`, `looks_turkish`, `names_a_fee_or_time`, `budget_check`, `check_route`, `print_route_summary`, `print_route_summary.med`, `EditProbe.__init__`, `EditProbe.completion`, `_short_hash`, `_load_edit_cases`, `_expected`, `_short`, `_median`, `run_edit`, `main` |
| `backend/scripts/transit_smoke_check.py` | – | `coming_tuesday`, `main` |
| `scripts/build_test_index.py` | `Requirement`, `UseCase`, `UnitModule`, `MatrixRow`, `Index` | `MatrixRow.links`, `_key`, `expand_ids`, `parse_requirements`, `parse_use_cases`, `python_tests`, `_python_imports`, `_line_of`, `unit_component`, `_exists`, `_python_target`, `_typescript_target`, `_most_specific`, `code_under_test`, `_mask_typescript`, `_skip_space`, `_matching`, `_unescape`, `typescript_tests`, `_python_test_files`, `unit_paths`, `read_ids`, `_number`, `assign_ids`, `_read`, `integration_area`, `scenario_requirements`, `build`, `_list`, `_code_cell`, `render_ids`, `render_index`, `_components`, `render_matrix`, `main` |
| `scripts/build_test_results.py` | `RunCase`, `Result` | `Result.runs`, `Result.count`, `_run_key`, `_python_file`, `_script_file`, `_status`, `read_junit`, `_case`, `spec_cases`, `latest`, `_matches`, `_settle`, `collect`, `_summary_row`, `_code`, `_cell`, `_note`, `_table`, `render`, `main` |
| `scripts/check_traceability.py` | `Scenario`, `Link`, `Row`, `Report` | `Row.status`, `Report.markdown`, `_cell`, `parse_features`, `acceptance_tests`, `trace`, `main`, `_one` |
| `scripts/export_openapi.py` | – | `openapi_text`, `main` |
| `scripts/export_pdf.py` | `ExportError`, `Outputs`, `Report`, `_Collector` | `outputs_for`, `render_markdown`, `_words`, `_Collector.__init__`, `_Collector.handle_starttag`, `_Collector.handle_endtag`, `_Collector.handle_data`, `_collect`, `headings_of`, `_folder_uri`, `_local_path`, `missing_images`, `_keep_together`, `_keep_together.mark`, `page_html`, `count_words`, `_words_and_line_edges`, `_find_heading`, `section_counts`, `_is_complete`, `print_pdf`, `pdf_text`, `_read`, `_edge`, `export`, `_replace`, `main` |
| `scripts/measure_performance.py` | `Reply`, `Timing`, `MeasurementResult`, `LimitReachedError` | `LimitReachedError.__init__`, `trip_request`, `parse_config_entries`, `_normalize_edit`, `_is_valid_route`, `_is_next_route`, `_has_fallback`, `_visit_ids`, `_find_day_with_visits`, `_reply_error`, `_safe_edit_status`, `measure`, `measure.abort`, `measure.timed`, `measure.eval_generation`, `measure.eval_route_response`, `measure.eval_dict_response`, `measure.eval_edit`, `_first_search_place_id`, `fallback_summary`, `verdicts`, `_verdict_status`, `_all_passed`, `write_results`, `http_send`, `http_send.send`, `main` |
| `scripts/smoke_staging.py` | `Answer`, `_NoRedirects`, `_Scripts`, `_Parser` | `Answer.media_type`, `Answer.json`, `Answer.allows`, `_NoRedirects.redirect_request`, `fetch`, `_Scripts.__init__`, `_Scripts.handle_starttag`, `module_script`, `_same_origin`, `smoke_test`, `smoke_test.record`, `smoke_test.preflight`, `_check_bundle`, `_token`, `_dict`, `_Parser.error`, `main` |
| `scripts/warm_up.py` | `Answer`, `_NoRedirects` | `_NoRedirects.redirect_request`, `ask`, `ask.request`, `_ask_once`, `_has_fields`, `wait_for`, `warm_up`, `base_url`, `positive_seconds`, `main` |
