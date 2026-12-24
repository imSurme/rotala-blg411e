/**
 * Every text of the interface in English (NFR-31, #175). `tr.ts` has the same entries in Turkish;
 * `npm run typecheck` fails when one is missing there. A text with a value in it is a function.
 */
const count = (n: number, unit: string) => `${n} ${unit}${n === 1 ? '' : 's'}`
const lower = (text: string) => text[0].toLowerCase() + text.slice(1)

/** An interest's name ("Museums") and a single place's ("Museum"), for the quick edits. */
type CategoryNames = { plural: string; one: string }

const categories = {
  museum: 'Museums',
  palace: 'Palaces',
  historic: 'Historic sites',
  place_of_worship: 'Places of worship',
  viewpoint: 'Viewpoints',
  park: 'Parks',
  market: 'Markets',
  attraction: 'Other attractions',
}
type Category = keyof typeof categories
/** "Museums", also for a category that a text edit did not name. */
const kind = (category: Category | null | undefined) =>
  category ? categories[category] : 'Places of this kind'

/**
 * Messages that can stay on the page: the app's own and the API's. The page keeps the English
 * text and `messageText` shows it in the chosen language, so a message already on the page
 * follows a language change. `{...}` stands for a value. `tests/unit/frontend/i18n.test.ts`
 * checks that the API still sends the texts of `apiMessages`.
 */
const appMessages = {
  connectionFailed: 'Rotala could not be reached. Check your connection and try again.',
  somethingWentWrong: 'Something went wrong. Please try again.',
  loginNeeded: 'Please log in to plan your trip.',
  logInAgain: 'Log in again to continue.',
  sessionEnded: 'Your session has ended. Log in again to continue.',
  accountDeleted: 'Your account and all your routes have been deleted.',
  loginUnavailable: 'Logging in is not possible right now. Please try again later.',
  registrationUnavailable: 'Registration is not possible right now. Please try again later.',
  budgetFormat: 'Enter the budget without thousands separators, e.g. 15000 or 15000.50',
  editFailed: 'Unable to apply your change. Try again.',
}
const apiMessages = {
  startDateInPast: 'The start date cannot be in the past',
  startDateTooLate: 'Choose an earlier start date: the trip cannot end after {date}',
  dateInvalid: 'Input should be a valid date',
  dateFormat: 'Input should be a valid date in the format YYYY-MM-DD',
  dayCountRange: 'Choose between 1 and 7 days',
  budgetNotPositive: 'Enter a budget greater than 0 TL',
  interestsEmpty: 'Choose at least one interest',
  stayOutsideIstanbul: 'The accommodation must be in Istanbul',
  nameNul: 'The name cannot contain a NUL character',
  requiredPlaceGone: 'A place you added is no longer in Rotala. Remove it and plan again.',
  requiredPlacesDoNotFit:
    'The places you added do not fit into the trip. Remove some or add days.',
  tooFewPlaces:
    'Too few places match your interests for a {days}-day trip. Choose more interests or fewer days.',
  dailyRoutes: 'You have planned {routes} today. You can plan again after midnight, Istanbul time.',
  dailyEdits:
    'You have used your {edits} today. You can edit by text again after midnight, Istanbul time. Manual editing is still available.',
  routeUnavailable: 'Rotala could not plan a route right now. Please try again in a few minutes.',
  editUnavailable:
    'Text editing is not available right now. You can still edit the route by hand, or try again in a few minutes.',
  notAuthenticated: 'Not authenticated',
  routeNotFound: 'Route not found',
  routeChanged: 'This route was changed elsewhere. Reload to see the latest version.',
  nothingToUndo: 'There is no assistant edit to undo',
  placeNotFoundInRoute: 'Place not found in this route',
  titleNotVisible: 'The title needs at least one visible character',
  titleNul: 'The title cannot contain a NUL character',
  textNul: 'The text cannot contain a NUL character',
  lastVisit: 'The only visit of a day cannot be removed',
  placeNotInRoute: 'This place is not in the route',
  cannotMoveUp: 'The first visit of a day cannot move up',
  cannotMoveDown: 'The last visit of a day cannot move down',
  placeNotAvailable: 'This place is not available',
  placeAlreadyInRoute: 'This place is already in the route',
  dayOutOfRange: 'Choose one of the days of the trip',
  dayFull: 'This day already has {visits} visits',
  dayDoesNotFit:
    'This change would make day {dayList} end after the next night, so it is not stored',
  emailInvalid: 'Enter a valid e-mail address',
  emailTaken: 'An account with this e-mail address already exists',
  incorrectCredentials: 'E-mail address or password is incorrect',
  tooManyLogins: 'Too many failed logins. Try again in {wait}.',
  passwordTooShort: 'This password is too short: use at least {n} characters',
  passwordTooLong: 'This password is too long: use at most {n} characters',
  passwordTooCommon: 'This password is too common',
  passwordIncorrect: 'Password is incorrect',
  tooManyPasswords: 'Too many wrong passwords. Try again in {wait}.',
  adminDeletion: 'Administrator accounts are removed with the setup command, not through the app',
  placeNotFound: 'Place not found',
  reviewNotFound: 'Review not found',
  commentNul: 'The comment cannot contain a NUL character',
}
/** The texts of the API's validation library (Pydantic) that the forms can cause. */
const validationMessages = {
  required: 'Field required',
  integer: 'Input should be a valid integer',
  decimal: 'Input should be a valid decimal',
  decimalDigits: 'Decimal input should have no more than {n} digits in total',
  decimalWhole: 'Decimal input should have no more than {n} digits before the decimal point',
  tooShort: 'String should have at least {n} character',
  tooShortPlural: 'String should have at least {n} characters',
  tooLong: 'String should have at most {n} characters',
}

export const en = {
  locale: 'en-GB',
  messages: { ...appMessages, ...apiMessages, ...validationMessages },
  /** Values inside a message, as the API wrote them, e.g. "5" becomes "5 routes". */
  values: {
    routes: (v: string) => count(parseInt(v, 10), 'route'),
    edits: (v: string) => count(parseInt(v, 10), 'text edit'),
    wait: (v: string) => count(parseInt(v, 10), 'minute'),
    /** "2" or "2, 3". */
    dayList: (v: string) => v,
  },

  common: {
    cancel: 'Cancel',
    close: 'Close',
    reload: 'Reload',
    tryAgain: 'Try again',
    save: 'Save',
    title: 'Title',
    password: 'Password',
    logIn: 'Log in',
    planTrip: 'Plan a trip',
    myRoutes: 'My routes',
    account: 'Account',
    draft: 'Draft',
    addPlace: 'Add a place',
    days: (n: number) => count(n, 'day'),
    day: (n: number) => `Day ${n}`,
    minutes: (n: number) => `${n} min`,
    hours: (n: number) => `${n} h`,
    unknown: 'Unknown',
    free: 'Free',
    loadingRoute: 'Loading the route…',
    osmContributors: 'OpenStreetMap contributors',
    /** The words after the link "OpenStreetMap" of a credit. */
    osmAfter: ' contributors',
  },

  app: {
    home: 'Rotala home',
    pages: 'Pages',
    language: 'Language',
    country: 'Türkiye',
    city: 'Istanbul',
    cityAndCountry: 'Istanbul, Türkiye',
  },

  action: { planning: 'Planning…', wait: 'One moment…', ready: 'Route ready' },

  auth: {
    login: {
      title: 'Welcome back',
      lead: 'Log in to plan your next trip or revisit a saved route.',
      action: 'Log in',
    },
    register: {
      title: 'Create your account',
      lead: 'Create an account to plan trips and save your routes.',
      action: 'Create account',
    },
    slogan: ['Your trip,', 'your pace.'],
    promise: 'A day-by-day Istanbul route for your interests, budget and pace.',
    sample: 'Sample trip',
    sampleTrip: 'Istanbul · 3 days',
    sampleKinds: 'Museums, markets & historic sites',
    registerTab: 'Register',
    email: 'E-mail address',
    logInWithAddress: 'Log in with this address',
    passwordRules: '8 to 128 characters. Common passwords are not accepted.',
    privacyTitle: 'Privacy notice',
    privacy: [
      'The Rotala project team (BLG 411E course project, Istanbul Technical University) is the data controller. To give you an account and keep your routes, we store the e-mail address, the routes you enter, including where you stay and the visits you mark as visited, the trip preferences and favorite places you save, a hash of your password (never the password itself), your role, the time of your last login, and any star ratings or reviews you post.',
      'Your e-mail address, routes and accommodation are private to your account. Review ratings and review text are public under the neutral label "Traveler" (without your e-mail address or account ID). Review text is never sent to AI providers; only the average rating of a place and its number of ratings may be. Neither ratings nor review text is written to application logs.',
      'The legal basis is KVKK Article 5(2)(c): we need this data to provide the account and the trip planning you ask for, so we do not ask for a separate consent.',
      'This data is stored on servers in Germany (Render and Neon). Your e-mail address, your account and your accommodation are never sent to the AI providers (Google Gemini, Groq); text you type as an edit or chat message (and recent turns of the open chat, which stay only in your browser memory and are never stored in the database) is sent with e-mail addresses and phone numbers masked. When you ask about weather, only the trip dates and fixed Istanbul city-center coordinates are sent to Open-Meteo; if it does not answer, only those coordinates are sent to MET Norway. Weather data: Open-Meteo.com and MET Norway (CC BY 4.0).',
      "When a route is planned or changed, the positions of its places and where you stay are sent to OpenRouteService to work out travel times. When you open a route, the positions of its legs, including where you stay, are sent to OpenRouteService again to draw their way along the streets. When a public transport trip is planned, and when you open a route that shows public transport, the positions of its legs, including where you stay, and the planned departure times are sent to Google Routes. The shapes of these ways (with the two ends of each leg) and Google's answers are kept for up to a day in the server's memory, so reopening a route does not ask again, and never written to the database. \"Open in Google Maps\" opens google.com with the two ends of a leg, which can be where you stay.",
      'Under KVKK Article 11 you can ask what we store about you and have it corrected or deleted. You can delete your account, your routes and your reviews at any time under Account, with your password.',
    ],
  },

  account: {
    loggedInAs: 'Logged in as',
    logOut: 'Log out',
    deleteTitle: 'Delete account',
    deleteHint: 'Your account and all your routes are deleted. This cannot be undone.',
    deleteAction: 'Delete my account',
    loading: 'Loading…',
    trips: {
      title: 'My trips',
      when: (daysLeft: number) =>
        daysLeft < 0
          ? `Day ${1 - daysLeft}, today`
          : daysLeft === 0
            ? 'Starts today'
            : `${count(daysLeft, 'day')} left`,
      open: (title: string) => `Open ${title}`,
      none: 'You have no saved trip ahead.',
      saved: 'Saved routes',
      drafts: 'Drafts',
      days: 'Trip days',
    },
    usage: {
      title: 'Left for today',
      routes: 'Routes',
      messages: 'Assistant messages',
      left: (left: number, limit: number) => `${left} of ${limit}`,
      hint: 'Both start again after midnight, Istanbul time. Editing a route by hand is not limited.',
    },
    reviews: {
      title: 'My reviews',
      none: 'You have not reviewed a place yet. Open a visit in a route to rate it.',
      edit: 'Edit',
      editOf: (place: string) => `Edit your review of ${place}`,
      deleteOf: (place: string) => `Delete your review of ${place}`,
      confirm: (place: string) => `Delete your review of ${place}? This cannot be undone.`,
    },
    preferences: {
      title: 'My trip preferences',
      hint: 'A new trip form starts with these. You can still change them for each trip.',
      none: 'No preference',
      saved: 'Your preferences have been saved.',
    },
    favorites: {
      title: 'My favorite places',
      hint: 'Add them to a new trip, up to 10 at a time.',
      none: 'You have no favorites yet. Open a visit in a route and tap the heart.',
      inactive: 'Currently not available',
      add: 'Add to favorites',
      remove: 'Remove from favorites',
      addToTrip: 'Add to a new trip',
      inTrip: 'In your new trip',
      removeFromTrip: 'Take out of the trip',
      addToTripOf: (place: string) => `Add to a new trip: ${place}`,
      removeFromTripOf: (place: string) => `Take out of the trip: ${place}`,
      removeOf: (place: string) => `Remove from favorites: ${place}`,
      plan: (places: number) => `Plan a trip with ${count(places, 'place')}`,
    },
    password: {
      title: 'Change password',
      hint: 'Changing it logs you out on all your other devices.',
      current: 'Current password',
      next: 'New password',
      action: 'Change my password',
      changed: 'Your password has been changed. Your other devices are logged out.',
    },
    data: {
      title: 'My data and privacy',
      storedTitle: 'What we store',
      stored: [
        'Your e-mail address, and a hash of your password, never the password itself',
        'Your routes and drafts, with where you stay if you entered it and the visits you marked',
        'Your ratings, reviews, favorite places and trip preferences',
        'Your last login and what you used of the daily limits',
      ],
      notSentTitle: 'What never goes to the AI',
      notSent: [
        'Your e-mail address and your account',
        'Where you stay',
        'The text of your reviews, and which ratings are yours',
      ],
      typed:
        'What you type to the route assistant does go to the AI, with e-mail addresses and phone numbers masked.',
      notice: 'Read the whole privacy notice',
      download: 'Download my data',
      downloading: 'Preparing…',
      downloadHint: 'One JSON file with everything in this list except the password hash.',
      ready: 'Your data has been downloaded.',
    },
    places: {
      title: 'Places in my saved routes',
      total: (districts: number, places: number) =>
        `${count(districts, 'district')}, ${count(places, 'place')}`,
      map: 'Map of the places in your saved routes',
      offline: 'The map could not be loaded. Your places are in the list below.',
      list: 'Show as a list',
      none: 'The places of the routes you save appear here on a map.',
    },
  },

  form: {
    summary: 'Your trip',
    travelDates: 'Travel dates',
    chooseDates: 'Choose dates',
    budget: 'Budget',
    setBudget: 'Set budget',
    aDay: (amount: string) => `About ${amount} a day`,
    selected: (n: number) => `${n} selected`,
    heading: 'Trip details',
    /** In place of the API's "Field required": what to do at each field (NFR-18). */
    required: {
      start_date: 'Choose a start date',
      day_count: 'Choose the number of days',
      budget_try: 'Enter your total budget',
      budget_level: 'Choose a budget level',
      pace: 'Choose a pace',
    },
    when: 'When',
    whenHint: 'Trips last 1 to 7 days.',
    startDate: 'Start date',
    dayCount: 'Number of days',
    fewerDays: 'Fewer days',
    moreDays: 'More days',
    budgetHint: 'Your spending style sets meal and transport estimates.',
    budgetLevelHint: (amount: string) =>
      `About ${amount} a day for meals and transport at this level.`,
    budgetExample: 'e.g. 15000',
    budgetTl: 'Budget (TL)',
    budgetNote:
      'Your total covers entry fees, meals and local transport for one traveler. It excludes accommodation and shopping.',
    budgetTooLow: (amount: string, lowerLevel: boolean) =>
      `Meals and transport need about ${amount}, without entry fees. Raise your budget${lowerLevel ? ' or choose a lower budget level' : ''}.`,
    budgetLevel: 'Budget level',
    budgetLevels: { economy: 'Economy', mid_range: 'Mid-range', high: 'High' },
    pace: 'Pace',
    paceHint: 'How full each day should be.',
    paces: { relaxed: 'Relaxed', normal: 'Normal', intensive: 'Intensive' },
    paceHints: {
      relaxed: 'Fewer stops, more time at each',
      normal: 'A balanced day',
      intensive: 'As many stops as fit',
    },
    visitorType: 'Visitor type',
    visitorHint: 'Some museums charge foreign visitors and citizens different prices.',
    visitorTypes: { foreign: 'Foreign visitor', citizen: 'Turkish citizen' },
    transportMode: 'Getting around',
    transportHint: 'Short legs are walked; longer legs follow your choice here.',
    transportModes: { driving: 'Car or taxi', transit: 'Public transport' },
    places: 'Places you want to see',
    placesHint: 'Optional. The route keeps them unless one is closed on all your days.',
    placesFull: (most: number) => `You can choose at most ${most} places.`,
    noPlaceFound: 'No place found. Try another name or an area, for example Karaköy.',
    removePlace: (place: string) => `Remove ${place} from the trip`,
    interests: 'Interests',
    interestsHint: 'Choose one or more',
    changeStay: 'Change stay',
    chooseOnMap: 'Choose on map',
    stay: 'Accommodation',
    stayHint: 'Optional. Your days start here.',
    loadingMap: 'Loading map…',
    stayName: 'Accommodation name',
    removeStay: 'Remove accommodation',
    anyDays: '1–7 days',
    plan: 'Plan my trip',
    planning: 'Planning your route… This can take up to 30 seconds.',
    /** What Rotala does for every plan, never how far this one is (FR-21). */
    planningLines: [
      'Rotala only picks places from its own database that match your interests.',
      'Rotala checks the opening hours on your trip days.',
      'Rotala keeps an eye on your budget.',
      'Rotala orders the stops so you travel less.',
      'Rotala leaves time for lunch and dinner.',
    ],
  },

  stay: {
    help: 'Click the map or use the arrow keys to move your stay under the pin. Zoom with + and −.',
    map: 'Accommodation map',
    offline: 'Map unavailable. Try again or continue without a stay.',
    use: 'Use map center',
  },

  routes: {
    loading: 'Loading your routes…',
    drafts: 'Drafts',
    saved: 'Saved routes',
    savedRoute: 'Saved route',
    draftsHint: 'Drafts are deleted after 7 days without changes.',
    empty: 'No saved routes yet.',
    emptyHint: 'Plan a trip, then save its route to keep it here.',
    emptyWithDrafts: 'Open a draft and choose Save to keep it here.',
    open: 'Open',
    actions: 'Route actions',
    rename: 'Rename',
    delete: 'Delete',
    confirmDelete: (title: string) => `Delete "${title}"? This cannot be undone.`,
    deleteRoute: 'Delete route',
    today: 'today',
    changed: (when: string) => `Changed ${when}`,
  },

  route: {
    back: 'Back to My routes',
    totals: 'Trip totals',
    dayTotals: (n: number) => `Day ${n} totals`,
    totalCost: 'Total cost',
    transport: 'Transport',
    travel: 'Travel',
    feesAndMeals: 'Fees and meals',
    dayTotal: 'Day total',
    budgetLeft: 'Budget left',
    budgetLeftAfterDay: 'Budget left after day',
    overBudget: 'Over budget',
    overBudgetAfterDay: 'Over budget after day',
    atLeast: (amount: string) => `At least ${amount}`,
    atMost: (amount: string) => `At most ${amount}`,
    days: 'Days',
    dayShort: 'Day',
    map: 'Map',
    both: 'Both',
    list: 'List',
    mapOfDay: (n: number) => `Map of day ${n}`,
    notices: {
      add: 'Place added.',
      remove: 'Place removed.',
      move: 'Visit moved.',
      saved: 'Route saved.',
    },
    pending: {
      add: 'Adding visit…',
      remove: 'Removing visit…',
      move: 'Moving visit…',
    },
    meal: 'Meal',
    meals: { Lunch: 'Lunch', Dinner: 'Dinner' } as Record<string, string>,
    accommodation: 'Your accommodation',
    accommodationStops: {
      'Return to accommodation': 'Return to accommodation',
      'Accommodation break': 'Accommodation break',
    } as Record<string, string>,
    /** The dish of a meal break (CR-06): never a restaurant or a price. */
    dish: (name: string) => `Dish to try: ${name}`,
    place: 'Place',
    updated: 'Updated',
    details: 'Details',
    detailsFor: (name: string) => `Details for ${name}`,
    moveUp: (name: string) => `Move ${name} up`,
    moveDown: (name: string) => `Move ${name} down`,
    remove: (name: string) => `Remove ${name}`,
    /** The mark of a stop the traveler has been to (FR-81). */
    visited: 'Visited',
    visitedNamed: (name: string) => `Visited: ${name}`,
    titleExample: 'e.g. Cultural Istanbul',
    saveRoute: 'Save route',
    /** The leg before a stop, between its card and the previous one. */
    wayTo: (name: string) => `Way to ${name}`,
    walk: (time: string) => `Walk ${time}`,
    /** A driving leg: a taxi for most travelers, who have no car in Istanbul. */
    drive: (time: string) => `By taxi or car ${time}`,
    /** A motorized leg on a route planned for public transport (CR-16). */
    transitLeg: (time: string) => `By public transport ${time}`,
    /** Sea crossing to/from Princes' Islands (straight-line car minutes are omitted). */
    ferryCrossing: 'Ferry crossing',
    fromStay: (move: string) => `From your accommodation · ${lower(move)}`,
    fromStayShort: 'From your accommodation',
    estimated: (move: string) => `${move} · estimated`,
    preferences: 'Active trip preferences',
    prefStay: 'Stay set',
    prefMore: (label: string) => `More ${lower(label)}`,
    prefNo: (label: string) => `No ${lower(label)}`,
    prefWalk: (minutes: number) => `Walk ≤ ${minutes} min`,
    prefLunch: (time: string) => `Lunch ~${time}`,
    prefDinner: (time: string) => `Dinner ~${time}`,
    prefMealLen: (minutes: number) => `Meals ${minutes} min`,
    prefTransitMode: {
      SUBWAY: 'Metro',
      LIGHT_RAIL: 'Tram',
      TRAIN: 'Train',
      RAIL: 'Rail',
      BUS: 'Bus',
      FERRY: 'Ferry',
    } as Record<string, string>,
    /** A stop's category in the singular ("Place of worship · 09:06–09:51"). */
    categories: {
      museum: 'Museum',
      palace: 'Palace',
      historic: 'Historic site',
      place_of_worship: 'Place of worship',
      viewpoint: 'Viewpoint',
      park: 'Park',
      market: 'Market',
      attraction: 'Attraction',
    } as Record<string, string>,
  },

  /** Museum cards, shared tickets and extra charges (FR-70, R16 #176, #167). */
  card: {
    label: 'Museum card',
    names: { museum_pass_istanbul: 'MuseumPass İstanbul', muze_kart: 'MüzeKart' },
    anyCard: 'museum card',
    notNeeded: 'No museum card needed',
    compared: (single: string, card: string, option: string, count?: number) =>
      count === 1
        ? `Single ticket for the covered museum ${single}, with the ${card} ${option}.`
        : `Single tickets for the covered museums ${single}, with the ${card} ${option}.`,
    saves: (saving: string) => `You save ${saving}.`,
    passValidDays: 'Valid for 5 calendar days.',
    needed: 'Part of this route opens only with this card.',
    unpriced: (card: string) =>
      `Part of this route opens only with the ${card}, and the cost of that visit is not known.`,
    source: 'Official price',
    checked: (date: string) => `checked on ${date}`,
    buy: (card: string) => `Buy the ${card}`,
    /** The cost of a stop that the card pays for, and of one with a palace's ticket. */
    withCard: 'With the card',
    included: 'Included',
    entryWith: (card: string) => `Entry with the ${card}`,
    partWith: (card: string) => `The ${card} pays a part of the entry`,
    onlyWith: (card: string) => `Entry only with the ${card}`,
    sharedWith: (place: string) => `Included in the ticket of ${place}`,
    charges: { boat_transfer: 'Boat transfer' },
    otherCharge: 'Extra charge',
    includes: (charge: string) => `Includes: ${charge}`,
    paidSeparately: (charge: string) => `${charge}, paid separately`,
    priceUnknown: (charge: string) => `${charge}: price unknown`,
    notConfirmed: (charge: string) => `${charge} (price not confirmed)`,
  },

  changes: {
    added: 'Added',
    day: (from: number, to: number) => `Day ${from} → ${to}`,
    stop: (from: number, to: number) => `Stop ${from} → ${to}`,
    travel: 'Travel changed',
    order: 'Order changed',
  },

  map: {
    fit: 'Fit route',
    zoomIn: 'Zoom in',
    zoomOut: 'Zoom out',
    unavailable: 'The map is not available right now.',
    approximate: 'Approximate path · ',
    stay: 'Your accommodation',
    select: (number: number, name: string, visited: boolean) =>
      `${number}. Select ${name}${visited ? ' (visited)' : ''}`,
  },

  /** Public transport suggestions next to the legs (FR-69, R17 #177); information only. */
  transit: {
    loading: 'Looking up public transport…',
    unavailable: 'Public transport information is not available right now.',
    via: 'Public transport via Google',
    suggestion: (minutes: string, rides: string) => `Public transport ${minutes}: ${rides}`,
    then: '; then ',
    /** The small window over a leg on the map. */
    title: 'Public transport',
    openInMaps: 'Open in Google Maps',
    /** The link's accessible name: which leg, and that it opens a new tab. */
    openWayInMaps: (name: string) => `Open the way to ${name} in Google Maps (new tab)`,
    /** A suggestion asked for another date: the trip's date has passed or is too far ahead. */
    estimated: 'Times of the same weekday and hour soon, not of your trip date',
    walkingInAll: (time: string) => `${time} walking in all`,
    stops: (n: number) => count(n, 'stop'),
    line: 'Line',
    vehicles: {
      BUS: 'Bus',
      TROLLEYBUS: 'Trolleybus',
      TRAM: 'Tram',
      LIGHT_RAIL: 'Light rail',
      SUBWAY: 'Metro',
      METRO_RAIL: 'Metro',
      RAIL: 'Train',
      COMMUTER_TRAIN: 'Train',
      HEAVY_RAIL: 'Train',
      FERRY: 'Ferry',
      FUNICULAR: 'Funicular',
      CABLE_CAR: 'Cable car',
      GONDOLA_LIFT: 'Cable car',
    } as Record<string, string>,
    notices: {
      walking_shorter: 'Walking is as fast as public transport here',
      no_transit: 'No public transport connection for this leg',
      limit_reached: "Today's public transport lookups are used up",
      unavailable: 'Public transport did not answer for this leg',
    },
  },

  visit: {
    loading: 'Loading visit…',
    istanbulTime: 'Istanbul time',
    noAddress: 'Address unavailable',
    website: 'Website',
    hours: 'Opening hours',
    status: {
      open: 'Open at your visit',
      closed: 'Closed at your visit',
      unknown: 'Visit hours unknown',
    },
    source: {
      verified: 'Verified',
      osm: 'OpenStreetMap',
      default: 'Category estimate',
      unknown: 'Unverified',
    },
    closedDay: 'Closed on this day',
    lastEntry: (time: string) => `Last entry ${time}`,
    hoursSource: 'Hours source',
    fee: 'Entry fee',
    plannedCost: (amount: string) => `Planned cost · ${amount}`,
    currentFee: (amount: string) => `Current fee · ${amount}`,
    synthetic: 'Synthetic estimate',
    assumedFree: 'Assumed free, check before visiting',
    priceSource: 'Price source',
    photoCredit: (artist: string, license: string) => `Photo: ${artist} (${license})`,
    photoSource: 'Source',
  },

  search: {
    name: 'Place name or area',
    orCategory: 'Or choose a category',
    chooseCategory: 'Choose category',
    addToDay: 'Add to day',
    search: 'Search',
    searching: 'Searching…',
    nothing: 'No new places found. Try another name, area or category.',
    add: 'Add',
    addNamed: (name: string) => `Add ${name}`,
  },

  editor: {
    /** Written for the route on the screen (quickEdits.ts). */
    quickEdits: {
      walking: (minutes: number) => `Walk at most ${minutes} minutes`,
      fewer: ({ plural }: CategoryNames) => `No ${plural.toLowerCase()}`,
      more: ({ plural }: CategoryNames) => `More ${plural.toLowerCase()}`,
      budget: (amount: string) => `Make the budget ${amount} TL`,
    },
    quickEditsLabel: 'Quick edits',
    heading: 'What would you change?',
    note: 'English or Turkish · No personal information, please.',
    dismiss: 'Dismiss',
    updating: 'Rotala AI is thinking…',
    yourAnswer: 'Your answer',
    answerPlaceholder: 'Your answer…',
    describe: 'Describe a change',
    placeholder: 'Change my trip…',
    apply: 'Apply change',
    youCanChange: (changes: string) => `You can change: ${changes}.`,
    searchForPlace: 'Search for a place',
    changesLabel: 'Changes',
    updated: 'Your trip was updated.',
    nothingChanged: 'Nothing was changed.',
    chatLabel: 'Conversation',
    clearChat: 'Clear chat',
    undo: 'Undo last edit',
    undoing: 'Undoing the last edit…',
    undone: 'The last edit was undone.',
    addSuggestion: (name: string) => `Add ${name}`,
  },

  /** One sentence per change of a text edit (FR-48, CR-16). */
  edits: {
    place: 'A place',
    budget: (amount: string | null) =>
      amount === null ? 'Budget changed.' : `Budget set to ${amount}.`,
    dayCount: (n: number | null) =>
      n === null ? 'Number of days changed.' : `The trip is now ${count(n, 'day')}.`,
    category: (category: Category | null | undefined, weight: number | null | undefined) => {
      const places = lower(kind(category))
      if (weight === 0) return `No ${places}.`
      return weight === 2 ? `More ${places}.` : `The usual number of ${places}.`
    },
    walking: (minutes: number | null) =>
      minutes === null ? 'Walking limit changed.' : `Walks of at most ${count(minutes, 'minute')}.`,
    added: (place: string, day: number | null) =>
      `${place} added${day === null ? '' : ` to day ${day}`}.`,
    removed: (place: string) => `${place} removed.`,
    moved: (place: string, day: number | null) =>
      `${place} moved${day === null ? '' : ` to day ${day}`}.`,
    swappedDays: (a: number | null, b: number | null) =>
      a !== null && b !== null ? `Day ${a} and day ${b} swapped.` : 'Days swapped.',
    replaced: (removed: string, added: string) => `${removed} replaced with ${added}.`,
    pace: (pace: 'relaxed' | 'normal' | 'intensive' | null | undefined) => {
      const names = { relaxed: 'relaxed', normal: 'normal', intensive: 'intensive' }
      return pace ? `Pace set to ${names[pace]}.` : 'Pace changed.'
    },
    budgetLevel: (level: 'economy' | 'mid_range' | 'high' | null | undefined) => {
      const names = { economy: 'economy', mid_range: 'mid-range', high: 'high' }
      return level ? `Budget level set to ${names[level]}.` : 'Budget level changed.'
    },
    accommodation: (
      enabled: boolean | null | undefined,
      when: 'midday' | 'end' | null | undefined,
      day: number | null,
    ) => {
      const kindLabel = when === 'midday' ? 'Midday accommodation break' : 'Return to accommodation'
      const where = day === null ? '' : ` on day ${day}`
      return enabled === false ? `${kindLabel} removed${where}.` : `${kindLabel} added${where}.`
    },
    dayHours: (start: string | null, end: string | null, day: number | null = null) => {
      const subject = day === null ? 'Days' : `Day ${day}`
      const where = day === null ? '' : ` (day ${day})`
      if (start !== null && end !== null) return `Daily hours set to ${start}–${end}${where}.`
      if (start !== null) return `${subject} now ${day === null ? 'start' : 'starts'} at ${start}.`
      if (end !== null) return `${subject} now ${day === null ? 'end' : 'ends'} by ${end}.`
      return `Daily hours changed${where}.`
    },
    visitDuration: (place: string, minutes: number | null) =>
      minutes === null
        ? `Visit time at ${place} changed.`
        : `Visit time at ${place} set to ${count(minutes, 'minute')}.`,
    visitorType: (type: 'foreign' | 'citizen' | null | undefined): string => {
      if (type === 'citizen') return 'Visitor type set to Turkish citizen and fees updated.'
      if (type === 'foreign') return 'Visitor type set to foreign visitor and fees updated.'
      return 'Visitor type changed.'
    },
    startDate: (iso: string | null) =>
      iso === null ? 'Start date changed.' : `Trip start date moved to ${iso}.`,
    transitModes: (
      modes: readonly string[] | null | undefined,
      transportMode?: 'driving' | 'transit' | null,
    ): string => {
      if (transportMode === 'driving') return 'Transport mode switched to car or taxi.'
      if (!modes || modes.length === 0) {
        return transportMode === 'transit'
          ? 'Transport mode switched to public transport (all modes).'
          : 'All public transport modes allowed.'
      }
      const labels: Record<string, string> = {
        SUBWAY: 'metro & Marmaray',
        LIGHT_RAIL: 'tram',
        TRAIN: 'train & Marmaray',
        RAIL: 'rail (metro, Marmaray, tram)',
        BUS: 'bus',
        FERRY: 'ferry',
      }
      const list = modes.map((m) => labels[m] ?? m).join(', ')
      return `Public transport filtered to: ${list}.`
    },
    mealTimes: (
      lunch: string | null,
      dinner: string | null,
      minutes: number | null,
      day: number | null = null,
    ): string => {
      const where = day === null ? '' : ` (day ${day})`
      const parts: string[] = []
      if (lunch !== null) parts.push(`lunch around ${lunch}`)
      if (dinner !== null) parts.push(`dinner around ${dinner}`)
      if (minutes !== null) parts.push(`${count(minutes, 'minute')} per meal`)
      return parts.length > 0
        ? `Meal times updated${where} (${parts.join(', ')}).`
        : `Meal times updated${where}.`
    },
  },

  /** What a part of a text edit did not change, and why (BR-13, CR-16). */
  editNotices: {
    place: 'The place',
    walkingLimit: (minutes: number | null) =>
      `${minutes === null ? 'That walking limit' : `A limit of ${count(minutes, 'minute')}`} was not used: walks are never longer than 20 minutes.`,
    alreadyInRoute: (place: string) => `${place} is already in your route.`,
    notInRoute: (place: string) => `${place} is not in your route.`,
    alreadyOnDay: (place: string, day: number | null) =>
      `${place} is already on ${day === null ? 'that day' : `day ${day}`}.`,
    sameDaySwap: (day: number | null) =>
      `${day === null ? 'That day' : `Day ${day}`} cannot be swapped with itself.`,
    noAccommodation:
      'No accommodation location was set for this route. Pick one on the map when planning a trip.',
    noReplacementFound: (place: string) =>
      `No suitable replacement place was found in our database for ${place}.`,
    dayHoursOutOfRange:
      'Daily hours must start between 06:00 and 14:00, end between 15:00 and 24:00, and last at least 3 hours.',
    visitDurationOutOfRange: (place: string, minutes: number | null) =>
      `${minutes === null ? `The requested visit duration for ${place}` : `${count(minutes, 'minute')} at ${place}`} is outside the allowed range (15 to 360 minutes).`,
    startDateInPast: 'The trip start date cannot be in the past.',
    mealTimesOutOfRange:
      'Lunch must be between 10:00 and 16:00, dinner between 16:00 and 22:00 (at least 3 hours apart), and meal length between 15 and 180 minutes.',
    notAnInterest: (category: Category | null | undefined) =>
      `${kind(category)} are not one of your interests, so nothing changed for them.`,
    lastVisit: (place: string, day: number | null) =>
      `${place} is the only visit of ${day === null ? 'its day' : `day ${day}`}, so it stays. Add another place first or plan fewer days.`,
    dayFull: (day: number | null) =>
      `${day === null ? 'That day' : `Day ${day}`} is full, so nothing more can be added to it.`,
    routeFull: 'Every day is full, so nothing more can be added.',
    // Also sent while the place is still in the route (Q-90), so this never says it was left out.
    requiredUnavailable: (place: string) =>
      `${place} is a place you asked for, but there is no room for it or it is not open on your dates.`,
    dayDoesNotFit: (day: number | null) =>
      `${day === null ? 'A day' : `Day ${day}`} would be too long, so the change was not made.`,
    gapsNotFilled: 'The free time was not filled with other places. You can add places yourself.',
    tooFewPlaces:
      'There are not enough places for this number of days. Plan fewer days or keep more kinds of places.',
    requiredDoNotFit:
      'You asked to keep more places than the days can hold. Remove a place or plan more days.',
    movedToAnotherDay: (place: string, day: number | null) =>
      `${place} could not stay on the day you named and is now planned on ${day === null ? 'another day' : `day ${day}`}.`,
    // Warnings the edit caused (FR-42, CR-16); a closed place uses `warningClosedPlace`.
    overBudget: (amount: string | null, atLeast: boolean) =>
      amount === null
        ? 'The planned costs are now above your budget.'
        : `The planned costs are now ${atLeast ? 'at least ' : ''}${amount} above your budget.`,
    dayOverloaded: (day: number | null) =>
      `${day === null ? 'A day' : `Day ${day}`} is now longer than your pace allows.`,
    dayTooLate: (day: number | null) =>
      `${day === null ? 'A day' : `Day ${day}`} now runs past its usual end.`,
    other: 'A part of your request changed nothing.',
  },

  /** Why a text edit was refused (FR-46). */
  rejections: {
    unsupported: 'This kind of change is not supported yet.',
    notUnderstood: 'Rotala did not understand the request.',
    unknownPlace: (name: string | null) =>
      `No place called ${name ? `“${name}”` : 'that'} was found. Search for it to add it yourself.`,
    ambiguousPlace: (name: string | null) =>
      `Several places match ${name ? `“${name}”` : 'that name'}. Search for the one you mean.`,
    daysOutOfRange: 'A trip has 1 to 7 days.',
    other: 'Rotala could not make this change.',
  },
  supported: {
    set_budget: 'the budget',
    set_day_count: 'the number of days',
    set_category_weight: 'more or fewer of a kind of place',
    set_max_walking: 'the walking limit',
    add_place: 'adding a place',
    remove_place: 'removing a place',
    move_place: 'moving a place to another day',
    swap_days: 'swapping two days',
    replace_place: 'replacing a place',
    set_pace: 'the pace',
    set_budget_level: 'the budget level',
    set_accommodation_stop: 'returning to your accommodation',
    set_day_hours: 'daily start and end hours',
    set_visit_duration: 'visit duration for a place',
    set_visitor_type: 'visitor type (citizen or foreign)',
    set_start_date: 'trip start date',
    set_transit_modes: 'preferred public transport modes (metro, tram, bus)',
    set_meal_times: 'lunch, dinner times and meal length',
  },

  categories,

  /**
   * The text of each warning code of the validation layer
   * (backend/app/route_engine/warning_codes.py, FR-42). The texts of the scenarios are used as
   * they are (route_view.feature, validation.feature, route_generation.feature).
   */
  warnings: {
    PLACE_CLOSED: 'This place is closed at the planned time',
    HOURS_UNKNOWN: 'Opening hours for this date are unknown',
    HOURS_UNVERIFIED: 'Check the opening hours before you go',
    PRAYER_TIMES: 'Visits may be restricted during prayer times',
    FEE_UNKNOWN: 'The entry fee is unknown and is not counted as free',
    FEE_SYNTHETIC: 'The entry fee is an estimate, not a published price',
    FEE_ASSUMED_FREE: 'Assumed free; check the entry fee before you go',
    BUDGET_INCOMPLETE: 'Some entry fees are unknown, so the total is only a lower bound',
    BUDGET_EXCEEDED: 'The planned costs are above your budget',
    BUDGET_BELOW_ESTIMATES: 'Your budget does not cover the meal and transport estimates',
    TRAVEL_ESTIMATED: 'The travel time is a straight-line estimate',
    MEAL_OUTSIDE_WINDOW: 'This meal could not be placed in its usual time window',
    DAY_OVERLOADED: 'This day is longer than your pace allows',
    DAY_WINDOW_EXCEEDED: 'From here the day runs past its usual end',
    DAY_DOES_NOT_FIT: 'This day is too full to be planned; edit it to make room',
    PLACE_INACTIVE: 'This place is currently not available',
    // Planned with WBS-4.4 (Q-75, #108): a route ordered without the LLM.
    EXPLANATIONS_UNAVAILABLE: 'Explanations are not available for this route',
    // FR-41 (Q-37): a required place left out of the timeline; with its name when it is known.
    REQUIRED_PLACE_INACTIVE: 'A place you added is currently not available',
    REQUIRED_PLACE_CLOSED: 'A place you added is closed on every day of your trip',
    REQUIRED_PLACE_NOT_SCHEDULED: 'A place you added could not be fitted into the route',
  },
  warningClosedPlace: (name: string) => `${name} is closed at the planned time`,
  warningRequiredPlace: {
    REQUIRED_PLACE_INACTIVE: (name: string) => `${name} is currently not available`,
    REQUIRED_PLACE_CLOSED: (name: string) => `${name} is closed on every day of your trip`,
    REQUIRED_PLACE_NOT_SCHEDULED: (name: string) => `${name} could not be fitted into the route`,
  },
  warningOther: 'Check this before you go',

  reviews: {
    heading: 'Ratings & reviews',
    empty: 'No reviews yet',
    loading: 'Loading reviews…',
    count: (n: number) => count(n, 'review'),
    average: (avg: number, n: number) => `${avg.toFixed(1)} · ${count(n, 'review')}`,
    yourRating: 'Your rating',
    starLabel: (n: number) => `${n} ${n === 1 ? 'star' : 'stars'}`,
    commentLabel: 'Review (optional)',
    commentPlaceholder: 'Share a tip or impression for other travelers…',
    charsLeft: (n: number, max: number) => `${n} / ${max}`,
    save: 'Post review',
    update: 'Update review',
    saving: 'Saving…',
    remove: 'Delete review',
    deleting: 'Deleting…',
    saved: 'Your review has been saved.',
    deleted: 'Your review has been deleted.',
    chooseRating: 'Select a star rating from 1 to 5.',
    authorLabel: 'Traveler',
    showMore: 'Show more',
    yourReview: 'Your review',
    inactiveDeleteOnly: 'This place is no longer active. You can still delete your review.',
    inactiveUnavailable: 'Reviews are unavailable because this place is no longer active.',
  },
}

/** The entries of both languages; a Turkish text can be any text. */
export type Texts = typeof en
export { apiMessages }
