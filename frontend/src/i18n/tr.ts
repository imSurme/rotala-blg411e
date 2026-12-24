import type { Texts } from './en'

/**
 * Every text of the interface in Turkish (NFR-31, #175), with the entries of `en.ts`. Place names
 * stay free of suffixes, because their vowels are not known here.
 */
const categories: Texts['categories'] = {
  museum: 'Müzeler',
  palace: 'Saraylar',
  historic: 'Tarihî yerler',
  place_of_worship: 'İbadethaneler',
  viewpoint: 'Manzara noktaları',
  park: 'Parklar',
  market: 'Çarşılar',
  attraction: 'Diğer gezi yerleri',
}
const kind = (category: keyof typeof categories | null | undefined) =>
  category ? categories[category] : 'Bu tür yerler'

export const tr: Texts = {
  locale: 'tr-TR',
  messages: {
    connectionFailed: 'Rotala’ya ulaşılamadı. Bağlantını kontrol edip tekrar dene.',
    somethingWentWrong: 'Bir şeyler ters gitti. Lütfen tekrar dene.',
    loginNeeded: 'Gezini planlamak için lütfen giriş yap.',
    logInAgain: 'Devam etmek için tekrar giriş yap.',
    sessionEnded: 'Oturumun sona erdi. Devam etmek için tekrar giriş yap.',
    accountDeleted: 'Hesabın ve tüm rotaların silindi.',
    loginUnavailable: 'Şu anda giriş yapılamıyor. Lütfen daha sonra tekrar dene.',
    registrationUnavailable: 'Şu anda kayıt olunamıyor. Lütfen daha sonra tekrar dene.',
    budgetFormat: 'Bütçeyi binlik ayırıcı olmadan yaz, örneğin 15000 veya 15000,50',
    editFailed: 'Değişikliğin uygulanamadı. Tekrar dene.',
    startDateInPast: 'Başlangıç tarihi geçmişte olamaz',
    startDateTooLate: 'Daha erken bir başlangıç tarihi seç: gezi {date} tarihinden sonra bitemez',
    dateInvalid: 'Geçerli bir tarih gir',
    dateFormat: 'Geçerli bir tarih gir (YYYY-AA-GG)',
    dayCountRange: '1 ile 7 gün arasında seç',
    budgetNotPositive: '0 TL’den büyük bir bütçe gir',
    interestsEmpty: 'En az bir ilgi alanı seç',
    stayOutsideIstanbul: 'Konaklama yeri İstanbul’da olmalı',
    nameNul: 'Ad geçersiz bir karakter (NUL) içeremez',
    requiredPlaceGone: 'Eklediğin bir yer artık Rotala’da yok. Onu çıkarıp tekrar planla.',
    requiredPlacesDoNotFit:
      'Eklediğin yerler geziye sığmıyor. Bazılarını çıkar veya gün ekle.',
    tooFewPlaces:
      'İlgi alanlarına uyan yerler {days} günlük bir gezi için çok az. Daha fazla ilgi alanı veya daha az gün seç.',
    dailyRoutes:
      'Bugün {routes} planladın. İstanbul saatiyle gece yarısından sonra tekrar planlayabilirsin.',
    dailyEdits:
      'Bugünkü {edits} hakkını kullandın. İstanbul saatiyle gece yarısından sonra yine yazarak düzenleyebilirsin. Elle düzenleme hâlâ açık.',
    routeUnavailable: 'Rotala şu anda rota planlayamadı. Lütfen birkaç dakika sonra tekrar dene.',
    editUnavailable:
      'Yazarak düzenleme şu anda kullanılamıyor. Rotayı elle düzenleyebilir veya birkaç dakika sonra tekrar deneyebilirsin.',
    notAuthenticated: 'Giriş yapılmamış',
    routeNotFound: 'Rota bulunamadı',
    routeChanged: 'Bu rota başka bir yerde değiştirildi. Son hâlini görmek için yeniden yükle.',
    nothingToUndo: 'Geri alınacak bir asistan düzenlemesi yok',
    placeNotFoundInRoute: 'Bu rotada böyle bir yer yok',
    titleNotVisible: 'Başlıkta en az bir görünür karakter olmalı',
    titleNul: 'Başlık geçersiz bir karakter (NUL) içeremez',
    textNul: 'Metin geçersiz bir karakter (NUL) içeremez',
    lastVisit: 'Bir günün tek ziyareti kaldırılamaz',
    placeNotInRoute: 'Bu yer rotada değil',
    cannotMoveUp: 'Günün ilk ziyareti yukarı taşınamaz',
    cannotMoveDown: 'Günün son ziyareti aşağı taşınamaz',
    placeNotAvailable: 'Bu yer şu anda kullanılamıyor',
    placeAlreadyInRoute: 'Bu yer zaten rotada',
    dayOutOfRange: 'Gezinin günlerinden birini seç',
    dayFull: 'Bu günde zaten {visits} ziyaret var',
    dayDoesNotFit:
      'Bu değişiklikle {dayList} ertesi geceden sonra bitecekti, bu yüzden kaydedilmedi',
    emailInvalid: 'Geçerli bir e-posta adresi gir',
    emailTaken: 'Bu e-posta adresiyle açılmış bir hesap zaten var',
    incorrectCredentials: 'E-posta adresi veya şifre yanlış',
    tooManyLogins: 'Çok fazla hatalı giriş denemesi. {wait} sonra tekrar dene.',
    passwordTooShort: 'Bu şifre çok kısa: en az {n} karakter kullan',
    passwordTooLong: 'Bu şifre çok uzun: en fazla {n} karakter kullan',
    passwordTooCommon: 'Bu şifre çok yaygın',
    passwordIncorrect: 'Şifre yanlış',
    tooManyPasswords: 'Çok fazla yanlış şifre girildi. {wait} sonra tekrar dene.',
    adminDeletion: 'Yönetici hesapları uygulamadan değil, kurulum komutuyla silinir',
    placeNotFound: 'Yer bulunamadı',
    reviewNotFound: 'Değerlendirme bulunamadı',
    commentNul: 'Yorum geçersiz bir karakter (NUL) içeremez',
    required: 'Bu alan zorunlu',
    integer: 'Bir tam sayı gir',
    decimal: 'Geçerli bir sayı gir',
    decimalDigits: 'Sayı toplam en fazla {n} basamaklı olabilir',
    decimalWhole: 'Sayının tam kısmı en fazla {n} basamaklı olabilir',
    tooShort: 'En az {n} karakter gir',
    tooShortPlural: 'En az {n} karakter gir',
    tooLong: 'En fazla {n} karakter gir',
  },
  values: {
    routes: (v) => `${parseInt(v, 10)} rota`,
    edits: (v) => `${parseInt(v, 10)} yazarak düzenleme`,
    wait: (v) => `${parseInt(v, 10)} dakika`,
    // "2" → "2. gün", "2, 3" → "2. ve 3. gün"
    dayList: (v) => {
      const days = v.split(', ').map((day) => `${day}.`)
      return `${days.length > 1 ? `${days.slice(0, -1).join(', ')} ve ${days.at(-1)}` : days[0]} gün`
    },
  },

  common: {
    cancel: 'Vazgeç',
    close: 'Kapat',
    reload: 'Yeniden yükle',
    tryAgain: 'Tekrar dene',
    save: 'Kaydet',
    title: 'Başlık',
    password: 'Şifre',
    logIn: 'Giriş yap',
    planTrip: 'Gezi planla',
    myRoutes: 'Rotalarım',
    account: 'Hesap',
    draft: 'Taslak',
    addPlace: 'Yer ekle',
    days: (n) => `${n} gün`,
    day: (n) => `${n}. gün`,
    minutes: (n) => `${n} dk`,
    hours: (n) => `${n} sa`,
    unknown: 'Bilinmiyor',
    free: 'Ücretsiz',
    loadingRoute: 'Rota yükleniyor…',
    osmContributors: 'OpenStreetMap katkıda bulunanlar',
    osmAfter: ' katkıda bulunanlar',
  },

  app: {
    home: 'Rotala ana sayfa',
    pages: 'Sayfalar',
    language: 'Dil',
    country: 'Türkiye',
    city: 'İstanbul',
    cityAndCountry: 'İstanbul, Türkiye',
  },

  action: {
    planning: 'Planlanıyor…',
    wait: 'Bir saniye…',
    ready: 'Rota hazır',
  },

  auth: {
    login: {
      title: 'Tekrar hoş geldin',
      lead: 'Yeni gezini planlamak veya kayıtlı bir rotana dönmek için giriş yap.',
      action: 'Giriş yap',
    },
    register: {
      title: 'Hesabını oluştur',
      lead: 'Gezi planlamak ve rotalarını kaydetmek için bir hesap oluştur.',
      action: 'Hesap oluştur',
    },
    slogan: ['Senin gezin,', 'senin tempon.'],
    promise: 'İlgi alanlarına, bütçene ve tempona göre gün gün İstanbul rotası.',
    sample: 'Örnek gezi',
    sampleTrip: 'İstanbul · 3 gün',
    sampleKinds: 'Müzeler, çarşılar ve tarihî yerler',
    registerTab: 'Kayıt ol',
    email: 'E-posta adresi',
    logInWithAddress: 'Bu adresle giriş yap',
    passwordRules: '8 ile 128 karakter arası. Yaygın şifreler kabul edilmez.',
    privacyTitle: 'Aydınlatma metni',
    privacy: [
      'Veri sorumlusu Rotala proje ekibidir (İstanbul Teknik Üniversitesi, BLG 411E ders projesi). Sana bir hesap açmak ve rotalarını saklamak için e-posta adresini, konakladığın yer ve gezildi olarak işaretlediğin ziyaretler dâhil girdiğin rotaları, kaydettiğin gezi tercihlerini ve favori yerleri, şifrenin özetini (hiçbir zaman şifrenin kendisini değil), rolünü, son giriş zamanını ve yazdığın yıldızlı değerlendirme ile yorumları saklarız.',
      'E-posta adresin, rotaların ve konaklaman yalnızca sana görünür. Yıldızlı değerlendirmeler ve yorum metinleri "Gezgin" etiketiyle (e-posta adresin veya hesap kimliğin olmadan) herkese açıktır. Yorum metinleri yapay zekâ sağlayıcılarına hiçbir zaman gönderilmez; yalnızca bir yerin ortalama puanı ve puan sayısı gönderilebilir. Hiçbiri uygulama günlüklerine yazılmaz.',
      'Hukuki sebep KVKK’nın 5. maddesinin 2. fıkrasının (c) bendidir: bu verilere, istediğin hesabı ve gezi planlamasını sunmak için ihtiyacımız var; bu yüzden ayrıca açık rıza istemiyoruz.',
      'Bu veriler Almanya’daki sunucularda (Render ve Neon) saklanır. E-posta adresin, hesabın ve konaklama yerin yapay zekâ sağlayıcılarına (Google Gemini, Groq) hiçbir zaman gönderilmez; düzenleme veya sohbet mesajı olarak yazdığın metin (ve yalnızca tarayıcı belleğinde tutulup veritabanına hiç yazılmayan son sohbet mesajları) e-posta adresleri ve telefon numaraları maskelenerek gönderilir. Hava durumunu sorduğunda Open-Meteo’ya yalnızca gezi tarihleri ve sabit İstanbul merkez koordinatı gönderilir; oradan cevap gelmezse MET Norway’e yalnızca bu koordinat gönderilir. Hava durumu verisi: Open-Meteo.com ve MET Norway (CC BY 4.0).',
      'Bir rota planlanırken veya değiştirilirken, yol sürelerini hesaplamak için mekânların ve konakladığın yerin konumu OpenRouteService’e gönderilir. Bir rotayı açtığında, yollarının konumları (konakladığın yer dâhil) sokakları izleyen çizgiyi çizmek için yeniden OpenRouteService’e gönderilir. Toplu taşımalı bir gezi planlanırken ve toplu taşıma gösteren bir rotayı açtığında, yollarının konumları (konakladığın yer dâhil) ve planlanan çıkış saatleri Google Routes’a gönderilir. Bu çizgiler (her yolun iki ucunun konumuyla birlikte) ve Google’ın yanıtları, rota yeniden açıldığında tekrar sorulmasın diye sunucunun belleğinde en fazla bir gün tutulur; veritabanına hiç yazılmaz. “Google Haritalar’da aç” bağlantısı, bir yolun iki ucunu (konakladığın yer olabilir) google.com’da açar.',
      'KVKK’nın 11. maddesine göre hakkında ne sakladığımızı sorabilir, bunların düzeltilmesini veya silinmesini isteyebilirsin. Hesabını, tüm rotalarını ve yorumlarını istediğin zaman Hesap sayfasında şifrenle silebilirsin.',
    ],
  },

  account: {
    loggedInAs: 'Giriş yapılan hesap',
    logOut: 'Çıkış yap',
    deleteTitle: 'Hesabı sil',
    deleteHint: 'Hesabın ve tüm rotaların silinir. Bu işlem geri alınamaz.',
    deleteAction: 'Hesabımı sil',
    loading: 'Yükleniyor…',
    trips: {
      title: 'Gezilerim',
      when: (daysLeft) =>
        daysLeft < 0
          ? `Bugün ${1 - daysLeft}. gün`
          : daysLeft === 0
            ? 'Bugün başlıyor'
            : `${daysLeft} gün kaldı`,
      open: (title) => `${title}: aç`,
      none: 'Önünde kayıtlı bir gezin yok.',
      saved: 'Kayıtlı rota',
      drafts: 'Taslak',
      days: 'Gezi günü',
    },
    usage: {
      title: 'Bugün kalan hakkın',
      routes: 'Rota',
      messages: 'Asistan mesajı',
      left: (left, limit) => `${left} / ${limit}`,
      hint: 'İkisi de İstanbul saatiyle gece yarısı yenilenir. Rotayı elle düzenlemek sınırsızdır.',
    },
    reviews: {
      title: 'Değerlendirmelerim',
      none: 'Henüz bir yeri değerlendirmedin. Puan vermek için bir rotadaki ziyareti aç.',
      edit: 'Düzenle',
      editOf: (place) => `${place} değerlendirmeni düzenle`,
      deleteOf: (place) => `${place} değerlendirmeni sil`,
      confirm: (place) => `${place} değerlendirmen silinsin mi? Bu işlem geri alınamaz.`,
    },
    preferences: {
      title: 'Gezi tercihlerim',
      hint: 'Yeni gezi formu bunlarla dolu açılır. Her gezide yine değiştirebilirsin.',
      none: 'Tercih yok',
      saved: 'Tercihlerin kaydedildi.',
    },
    favorites: {
      title: 'Favori yerlerim',
      hint: 'Yeni bir geziye bir seferde en fazla 10 tanesini ekle.',
      none: 'Henüz favorin yok. Bir rotadaki ziyareti açıp kalbe dokun.',
      inactive: 'Şu anda kullanılamıyor',
      add: 'Favorilere ekle',
      remove: 'Favorilerden çıkar',
      addToTrip: 'Yeni geziye ekle',
      inTrip: 'Yeni gezinde',
      removeFromTrip: 'Geziden çıkar',
      addToTripOf: (place) => `Yeni geziye ekle: ${place}`,
      removeFromTripOf: (place) => `Geziden çıkar: ${place}`,
      removeOf: (place) => `Favorilerden çıkar: ${place}`,
      plan: (places) => `${places} yerle gezi planla`,
    },
    password: {
      title: 'Şifre değiştir',
      hint: 'Değiştirince diğer tüm cihazlarından çıkış yapılır.',
      current: 'Mevcut şifre',
      next: 'Yeni şifre',
      action: 'Şifremi değiştir',
      changed: 'Şifren değişti. Diğer cihazlarından çıkış yapıldı.',
    },
    data: {
      title: 'Verilerim ve gizlilik',
      storedTitle: 'Neyi saklıyoruz',
      stored: [
        'E-posta adresin ve şifrenin özeti; şifrenin kendisi hiçbir zaman saklanmaz',
        'Rotaların ve taslakların, girdiysen konakladığın yerle ve işaretlediğin ziyaretlerle birlikte',
        'Puanların, yorumların, favori yerlerin ve gezi tercihlerin',
        'Son giriş zamanın ve günlük haklarından ne kadarını kullandığın',
      ],
      notSentTitle: 'Yapay zekâya hiç gitmeyenler',
      notSent: [
        'E-posta adresin ve hesabın',
        'Konakladığın yer',
        'Yorumlarının metni ve hangi puanı senin verdiğin',
      ],
      typed:
        'Rota asistanına yazdıkların yapay zekâya gider; içindeki e-posta adresleri ve telefon numaraları maskelenir.',
      notice: 'Aydınlatma metninin tamamını oku',
      download: 'Verilerimi indir',
      downloading: 'Hazırlanıyor…',
      downloadHint: 'Şifre özeti dışında bu listedeki her şey tek bir JSON dosyasında.',
      ready: 'Verilerin indirildi.',
    },
    places: {
      title: 'Kayıtlı rotalarımdaki yerler',
      total: (districts, places) => `${districts} ilçe, ${places} yer`,
      map: 'Kayıtlı rotalarındaki yerlerin haritası',
      offline: 'Harita yüklenemedi. Yerlerin aşağıdaki listede.',
      list: 'Liste olarak göster',
      none: 'Kaydettiğin rotalardaki yerler burada haritada görünür.',
    },
  },

  form: {
    summary: 'Gezin',
    travelDates: 'Gezi tarihleri',
    chooseDates: 'Tarih seç',
    budget: 'Bütçe',
    setBudget: 'Bütçe gir',
    aDay: (amount) => `Günde yaklaşık ${amount}`,
    selected: (n) => `${n} seçili`,
    heading: 'Gezi bilgileri',
    required: {
      start_date: 'Başlangıç tarihi seç',
      day_count: 'Gün sayısını seç',
      budget_try: 'Toplam bütçeni gir',
      budget_level: 'Bir bütçe düzeyi seç',
      pace: 'Bir tempo seç',
    },
    when: 'Ne zaman',
    whenHint: 'Geziler 1 ile 7 gün arasında sürer.',
    startDate: 'Başlangıç tarihi',
    dayCount: 'Gün sayısı',
    fewerDays: 'Gün azalt',
    moreDays: 'Gün artır',
    budgetHint: 'Yemek ve ulaşım tahminleri bütçe düzeyine göre yapılır.',
    budgetLevelHint: (amount) => `Yemek ve ulaşım bu düzeyde günde yaklaşık ${amount}.`,
    budgetExample: 'ör. 15000',
    budgetTl: 'Bütçe (TL)',
    budgetNote:
      'Toplam; bir kişinin giriş ücretlerini, yemeklerini ve şehir içi ulaşımını kapsar. Konaklama ve alışveriş dâhil değildir.',
    budgetTooLow: (amount, lowerLevel) =>
      `Yemek ve ulaşım için yaklaşık ${amount} gerekir, giriş ücretleri hariç. Bütçeni artır${lowerLevel ? ' veya daha düşük bir bütçe düzeyi seç' : ''}.`,
    budgetLevel: 'Bütçe düzeyi',
    budgetLevels: { economy: 'Ekonomik', mid_range: 'Orta', high: 'Yüksek' },
    pace: 'Tempo',
    paceHint: 'Günlerin ne kadar dolu olacağı.',
    paces: { relaxed: 'Rahat', normal: 'Normal', intensive: 'Yoğun' },
    paceHints: {
      relaxed: 'Daha az durak, her birinde daha çok zaman',
      normal: 'Dengeli bir gün',
      intensive: 'Sığdığı kadar durak',
    },
    visitorType: 'Ziyaretçi türü',
    visitorHint: 'Bazı müzelerde yabancı ziyaretçi ve vatandaş ücretleri farklıdır.',
    visitorTypes: { foreign: 'Yabancı ziyaretçi', citizen: 'T.C. vatandaşı' },
    transportMode: 'Ulaşım tercihi',
    transportHint: 'Kısa mesafeler yürünür; uzun geçişler seçtiğin ulaşım türüne göre planlanır.',
    transportModes: { driving: 'Araç / taksi', transit: 'Toplu taşıma' },
    places: 'Görmek istediğin yerler',
    placesHint: 'İsteğe bağlı. Gezi günlerinin hepsinde kapalı olmayan her yer rotada kalır.',
    placesFull: (most) => `En fazla ${most} yer seçebilirsin.`,
    noPlaceFound: 'Yer bulunamadı. Başka bir ad veya semt dene, örneğin Karaköy.',
    removePlace: (place) => `${place}: geziden çıkar`,
    interests: 'İlgi alanları',
    interestsHint: 'Bir veya daha fazla seç',
    changeStay: 'Konaklamayı değiştir',
    chooseOnMap: 'Haritadan seç',
    stay: 'Konaklama',
    stayHint: 'İsteğe bağlı. Günlerin buradan başlar.',
    loadingMap: 'Harita yükleniyor…',
    stayName: 'Konaklama yerinin adı',
    removeStay: 'Konaklamayı kaldır',
    anyDays: '1–7 gün',
    plan: 'Gezimi planla',
    planning: 'Rotan planlanıyor… Bu 30 saniyeye kadar sürebilir.',
    planningLines: [
      'Rotala ilgi alanlarına uyan yerleri yalnızca kendi veri tabanından seçer.',
      'Rotala gezi günlerindeki açılış saatlerini kontrol eder.',
      'Rotala bütçeni göz önünde tutar.',
      'Rotala durakları daha az yol gideceğin şekilde sıralar.',
      'Rotala öğle ve akşam yemeğine zaman ayırır.',
    ],
  },

  stay: {
    help: 'Konaklama yerini işaretin altına getirmek için haritaya tıkla veya ok tuşlarını kullan. + ve − ile yakınlaştır.',
    map: 'Konaklama haritası',
    offline: 'Harita kullanılamıyor. Tekrar dene veya konaklama seçmeden devam et.',
    use: 'Harita merkezini kullan',
  },

  routes: {
    loading: 'Rotaların yükleniyor…',
    drafts: 'Taslaklar',
    saved: 'Kayıtlı rotalar',
    savedRoute: 'Kayıtlı rota',
    draftsHint: 'Taslaklar 7 gün değiştirilmezse silinir.',
    empty: 'Henüz kayıtlı rota yok.',
    emptyHint: 'Bir gezi planlayıp rotasını kaydedince burada saklanır.',
    emptyWithDrafts: 'Bir taslağı açıp Kaydet’e basınca burada saklanır.',
    open: 'Aç',
    actions: 'Rota işlemleri',
    rename: 'Yeniden adlandır',
    delete: 'Sil',
    confirmDelete: (title) => `“${title}” silinsin mi? Bu işlem geri alınamaz.`,
    deleteRoute: 'Rotayı sil',
    today: 'bugün',
    changed: (when) => `Son değişiklik: ${when}`,
  },

  route: {
    back: 'Rotalarıma dön',
    totals: 'Gezi toplamları',
    dayTotals: (n) => `${n}. günün toplamları`,
    totalCost: 'Toplam maliyet',
    transport: 'Ulaşım',
    travel: 'Yol süresi',
    feesAndMeals: 'Ücretler ve yemek',
    dayTotal: 'Gün toplamı',
    budgetLeft: 'Kalan bütçe',
    budgetLeftAfterDay: 'Gün sonunda kalan bütçe',
    overBudget: 'Bütçe aşımı',
    overBudgetAfterDay: 'Gün sonunda bütçe aşımı',
    atLeast: (amount) => `En az ${amount}`,
    atMost: (amount) => `En fazla ${amount}`,
    days: 'Günler',
    dayShort: 'Gün',
    map: 'Harita',
    both: 'İkisi',
    list: 'Liste',
    mapOfDay: (n) => `${n}. günün haritası`,
    notices: {
      add: 'Yer eklendi.',
      remove: 'Yer kaldırıldı.',
      move: 'Ziyaret taşındı.',
      saved: 'Rota kaydedildi.',
    },
    pending: {
      add: 'Ziyaret ekleniyor…',
      remove: 'Ziyaret kaldırılıyor…',
      move: 'Ziyaret taşınıyor…',
    },
    meal: 'Yemek',
    meals: { Lunch: 'Öğle yemeği', Dinner: 'Akşam yemeği' },
    accommodation: 'Konaklama yerin',
    accommodationStops: {
      'Return to accommodation': 'Konaklama yerine dönüş',
      'Accommodation break': 'Konaklama yerinde mola',
    },
    dish: (name) => `Önerilen lezzet: ${name}`,
    place: 'Yer',
    updated: 'Güncellendi',
    details: 'Ayrıntılar',
    detailsFor: (name) => `${name}: ayrıntılar`,
    moveUp: (name) => `${name}: yukarı taşı`,
    moveDown: (name) => `${name}: aşağı taşı`,
    remove: (name) => `${name}: kaldır`,
    visited: 'Gezildi',
    visitedNamed: (name) => `Gezildi: ${name}`,
    titleExample: 'ör. Kültür turu',
    saveRoute: 'Rotayı kaydet',
    wayTo: (name) => `${name} için yol`,
    walk: (time) => `Yürüyerek ${time}`,
    drive: (time) => `Taksi/araçla ${time}`,
    transitLeg: (time) => `Toplu taşıma ${time}`,
    ferryCrossing: 'Vapur / deniz geçişi',
    fromStay: (move) => `Konaklama yerinden · ${move.toLocaleLowerCase('tr-TR')}`,
    fromStayShort: 'Konaklama yerinden',
    estimated: (move) => `${move} · tahminî`,
    preferences: 'Aktif gezi tercihleri',
    prefStay: 'Konaklama seçili',
    prefMore: (label) => `Daha çok ${label.toLocaleLowerCase('tr-TR')}`,
    prefNo: (label) => `${label} hariç`,
    prefWalk: (minutes) => `Yürüme ≤ ${minutes} dk`,
    prefLunch: (time) => `Öğle ~${time}`,
    prefDinner: (time) => `Akşam ~${time}`,
    prefMealLen: (minutes) => `Yemek ${minutes} dk`,
    prefTransitMode: {
      SUBWAY: 'Metro',
      LIGHT_RAIL: 'Tramvay',
      TRAIN: 'Tren',
      RAIL: 'Raylı sistem',
      BUS: 'Otobüs',
      FERRY: 'Vapur',
    },
    categories: {
      museum: 'Müze',
      palace: 'Saray',
      historic: 'Tarihî yer',
      place_of_worship: 'İbadethane',
      viewpoint: 'Manzara noktası',
      park: 'Park',
      market: 'Çarşı',
      attraction: 'Gezi yeri',
    },
  },

  card: {
    label: 'Müze kartı',
    names: { museum_pass_istanbul: 'MuseumPass İstanbul', muze_kart: 'MüzeKart' },
    anyCard: 'müze kartı',
    notNeeded: 'Müze kartı gerekmiyor',
    compared: (single, card, option, count) =>
      count === 1
        ? `Kapsanan müze bileti ${single}, ${card} ile ${option}.`
        : `Kapsanan müzelerin tek tek biletleri ${single}, ${card} ile ${option}.`,
    saves: (saving) => `${saving} tasarruf edersin.`,
    passValidDays: '5 takvim günü geçerlidir.',
    needed: 'Bu rotanın bir bölümüne yalnızca bu kartla girilir.',
    unpriced: (card) =>
      `Bu rotanın bir bölümüne yalnızca ${card} ile girilir ve o ziyaretin ücreti bilinmiyor.`,
    source: 'Resmî fiyat',
    checked: (date) => `${date} tarihinde kontrol edildi`,
    buy: (card) => `${card} satın al`,
    withCard: 'Kartla',
    included: 'Dâhil',
    entryWith: (card) => `${card} ile giriş`,
    partWith: (card) => `Girişin bir bölümünü ${card} karşılıyor`,
    onlyWith: (card) => `Yalnızca ${card} ile girilir`,
    sharedWith: (place) => `${place} biletine dâhil`,
    charges: { boat_transfer: 'Tekne ulaşımı' },
    otherCharge: 'Ek ücret',
    includes: (charge) => `Dâhil: ${charge}`,
    paidSeparately: (charge) => `${charge}, ayrı ödenir`,
    priceUnknown: (charge) => `${charge}: fiyatı bilinmiyor`,
    notConfirmed: (charge) => `${charge} (fiyat doğrulanmadı)`,
  },

  changes: {
    added: 'Eklendi',
    day: (from, to) => `${from}. gün → ${to}. gün`,
    stop: (from, to) => `${from}. durak → ${to}. durak`,
    travel: 'Yol değişti',
    order: 'Sıra değişti',
  },

  map: {
    fit: 'Rotayı sığdır',
    zoomIn: 'Yakınlaştır',
    zoomOut: 'Uzaklaştır',
    unavailable: 'Harita şu anda kullanılamıyor.',
    approximate: 'Yaklaşık yol · ',
    stay: 'Konaklama yerin',
    select: (number, name, visited) => `${number}. ${name}: seç${visited ? ' (gezildi)' : ''}`,
  },

  transit: {
    loading: 'Toplu taşıma aranıyor…',
    unavailable: 'Toplu taşıma bilgisi şu anda alınamıyor.',
    via: 'Toplu taşıma · Kaynak: Google',
    suggestion: (minutes, rides) => `Toplu taşıma ${minutes}: ${rides}`,
    then: '; sonra ',
    title: 'Toplu taşıma',
    openInMaps: "Google Haritalar'da aç",
    openWayInMaps: (name) => `${name} için yolu Google Haritalar'da aç (yeni sekme)`,
    estimated: 'Gezi tarihin değil, yakın bir tarihte aynı gün ve saat esas alındı',
    walkingInAll: (time) => `Toplam ${time} yürüyüş`,
    stops: (n) => `${n} durak`,
    line: 'Hat',
    vehicles: {
      BUS: 'Otobüs',
      TROLLEYBUS: 'Troleybüs',
      TRAM: 'Tramvay',
      LIGHT_RAIL: 'Hafif raylı',
      SUBWAY: 'Metro',
      METRO_RAIL: 'Metro',
      RAIL: 'Tren',
      COMMUTER_TRAIN: 'Tren',
      HEAVY_RAIL: 'Tren',
      FERRY: 'Vapur',
      FUNICULAR: 'Füniküler',
      CABLE_CAR: 'Teleferik',
      GONDOLA_LIFT: 'Teleferik',
    },
    notices: {
      walking_shorter: 'Burada yürümek toplu taşıma kadar hızlı',
      no_transit: 'Bu yol için toplu taşıma bağlantısı yok',
      limit_reached: 'Bugünkü toplu taşıma sorgu hakkı doldu',
      unavailable: 'Bu yol için toplu taşıma yanıt vermedi',
    },
  },

  visit: {
    loading: 'Ziyaret yükleniyor…',
    istanbulTime: 'İstanbul saati',
    noAddress: 'Adres bilgisi yok',
    website: 'Web sitesi',
    hours: 'Açılış saatleri',
    status: {
      open: 'Ziyaret saatinde açık',
      closed: 'Ziyaret saatinde kapalı',
      unknown: 'Ziyaret saatindeki durum bilinmiyor',
    },
    source: {
      verified: 'Doğrulandı',
      osm: 'OpenStreetMap',
      default: 'Kategori tahmini',
      unknown: 'Doğrulanmadı',
    },
    closedDay: 'Bu gün kapalı',
    lastEntry: (time) => `Son giriş ${time}`,
    hoursSource: 'Saatlerin kaynağı',
    fee: 'Giriş ücreti',
    plannedCost: (amount) => `Planlanan tutar · ${amount}`,
    currentFee: (amount) => `Güncel ücret · ${amount}`,
    synthetic: 'Yapay tahmin',
    assumedFree: 'Ücretsiz varsayıldı, gitmeden kontrol et',
    priceSource: 'Ücretin kaynağı',
    photoCredit: (artist, license) => `Fotoğraf: ${artist} (${license})`,
    photoSource: 'Kaynak',
  },

  search: {
    name: 'Yer veya semt adı',
    orCategory: 'Veya bir kategori seç',
    chooseCategory: 'Kategori seç',
    addToDay: 'Eklenecek gün',
    search: 'Ara',
    searching: 'Aranıyor…',
    nothing: 'Yeni bir yer bulunamadı. Başka bir ad, semt veya kategori dene.',
    add: 'Ekle',
    addNamed: (name) => `${name}: ekle`,
  },

  editor: {
    quickEdits: {
      walking: (minutes) => `En fazla ${minutes} dakika yürüyeyim`,
      fewer: ({ one }) => `${one} olmasın`,
      more: ({ one }) => `Daha çok ${one.toLocaleLowerCase('tr')}`,
      budget: (amount) => `Bütçeyi ${amount} TL yap`,
    },
    quickEditsLabel: 'Hızlı düzenlemeler',
    heading: 'Neyi değiştirelim?',
    note: 'Türkçe veya İngilizce · Lütfen kişisel bilgi yazma.',
    dismiss: 'Kapat',
    updating: 'Rotala AI düşünüyor…',
    yourAnswer: 'Cevabın',
    answerPlaceholder: 'Cevabın…',
    describe: 'Bir değişiklik yaz',
    placeholder: 'Gezimi değiştir…',
    apply: 'Değişikliği uygula',
    youCanChange: (changes) => `Şunları değiştirebilirsin: ${changes}.`,
    searchForPlace: 'Yer ara',
    changesLabel: 'Değişiklikler',
    updated: 'Gezin güncellendi.',
    nothingChanged: 'Hiçbir şey değişmedi.',
    chatLabel: 'Sohbet',
    clearChat: 'Sohbeti temizle',
    undo: 'Son düzenlemeyi geri al',
    undoing: 'Son düzenleme geri alınıyor…',
    undone: 'Son düzenleme geri alındı.',
    addSuggestion: (name) => `${name} ekle`,
  },

  edits: {
    place: 'Bir yer',
    budget: (amount) => (amount === null ? 'Bütçe değişti.' : `Yeni bütçe: ${amount}.`),
    dayCount: (n) => (n === null ? 'Gün sayısı değişti.' : `Gezi artık ${n} gün.`),
    category: (category, weight) => {
      const places = kind(category)
      if (weight === 0) return `${places}: rotada olmayacak.`
      return weight === 2 ? `${places}: daha fazla.` : `${places}: her zamanki kadar.`
    },
    walking: (minutes) =>
      minutes === null ? 'Yürüme sınırı değişti.' : `Yürüyüşler en fazla ${minutes} dakika.`,
    added: (place, day) => (day === null ? `${place} eklendi.` : `${place} ${day}. güne eklendi.`),
    removed: (place) => `${place} kaldırıldı.`,
    moved: (place, day) => (day === null ? `${place} taşındı.` : `${place} ${day}. güne taşındı.`),
    swappedDays: (a, b) =>
      a !== null && b !== null ? `${a}. ve ${b}. gün yer değiştirildi.` : 'Günler yer değiştirildi.',
    replaced: (removed, added) => `${removed} yerine ${added} eklendi.`,
    pace: (pace) => {
      const names = { relaxed: 'rahat', normal: 'normal', intensive: 'yoğun' }
      return pace ? `Tempo ${names[pace]} olarak ayarlandı.` : 'Tempo değişti.'
    },
    budgetLevel: (level) => {
      const names = { economy: 'ekonomik', mid_range: 'orta', high: 'yüksek' }
      return level ? `Bütçe düzeyi ${names[level]} olarak ayarlandı.` : 'Bütçe düzeyi değişti.'
    },
    accommodation: (enabled, when, day) => {
      const label = when === 'midday' ? 'Gün ortası konaklama molası' : 'Konaklama yerine dönüş'
      const where = day === null ? '' : ` (${day}. gün)`
      return enabled === false ? `${label} kaldırıldı${where}.` : `${label} eklendi${where}.`
    },
    dayHours: (start, end, day = null) => {
      const where = day === null ? '' : ` (${day}. gün)`
      if (start !== null && end !== null) {
        return `Günlük saatler ${start}–${end} olarak ayarlandı${where}.`
      }
      if (start !== null) return `Gün başlangıç saati ${start} olarak ayarlandı${where}.`
      if (end !== null) return `Gün bitiş saati ${end} olarak ayarlandı${where}.`
      return `Günlük saatler değişti${where}.`
    },
    visitDuration: (place, minutes) =>
      minutes === null
        ? `${place} için ziyaret süresi değişti.`
        : `${place} için ziyaret süresi ${minutes} dakika olarak ayarlandı.`,
    visitorType: (type) => {
      if (type === 'citizen') return 'Ziyaretçi tipi T.C. vatandaşı olarak güncellendi, ücretler yenilendi.'
      if (type === 'foreign') return 'Ziyaretçi tipi yabancı ziyaretçi olarak güncellendi, ücretler yenilendi.'
      return 'Ziyaretçi tipi değişti.'
    },
    startDate: (iso) =>
      iso === null ? 'Başlangıç tarihi değişti.' : `Gezi başlangıç tarihi ${iso} olarak güncellendi.`,
    transitModes: (modes, transportMode) => {
      if (transportMode === 'driving') return 'Ulaşım tercihi araç/taksi olarak güncellendi.'
      if (!modes || modes.length === 0) {
        return transportMode === 'transit'
          ? 'Ulaşım tercihi toplu taşıma (tüm araçlar) olarak güncellendi.'
          : 'Tüm toplu taşıma araçları serbest bırakıldı.'
      }
      const labels: Record<string, string> = {
        SUBWAY: 'metro ve Marmaray',
        LIGHT_RAIL: 'tramvay',
        TRAIN: 'tren ve Marmaray',
        RAIL: 'raylı sistem (metro, Marmaray, tramvay)',
        BUS: 'otobüs',
        FERRY: 'vapur',
      }
      const list = modes.map((m) => labels[m] ?? m).join(', ')
      return `Toplu taşıma tercihi güncellendi: ${list}.`
    },
    mealTimes: (lunch, dinner, minutes, day = null) => {
      const where = day === null ? '' : ` (${day}. gün)`
      const parts: string[] = []
      if (lunch !== null) parts.push(`öğle ${lunch}`)
      if (dinner !== null) parts.push(`akşam ${dinner}`)
      if (minutes !== null) parts.push(`süre ${minutes} dk`)
      return parts.length > 0
        ? `Yemek saatleri güncellendi${where} (${parts.join(', ')}).`
        : `Yemek saatleri güncellendi${where}.`
    },
  },

  editNotices: {
    place: 'Bu yer',
    walkingLimit: (minutes) =>
      `${minutes === null ? 'Bu yürüme sınırı' : `${minutes} dakikalık sınır`} kullanılmadı: yürüyüşler hiçbir zaman 20 dakikadan uzun olmaz.`,
    alreadyInRoute: (place) => `${place} zaten rotanda.`,
    notInRoute: (place) => `${place} rotanda değil.`,
    alreadyOnDay: (place, day) =>
      `${place} zaten ${day === null ? 'o günde' : `${day}. günde`}.`,
    sameDaySwap: (day) =>
      `${day === null ? 'Aynı gün' : `${day}. gün`} kendisiyle yer değiştirilemez.`,
    noAccommodation:
      'Bu rota için konaklama yeri girilmedi. Yeni gezi planlarken haritadan konaklama yerini seçebilirsin.',
    noReplacementFound: (place) =>
      `${place} yerine koyulabilecek uygun bir mekan veritabanında bulunamadı.`,
    dayHoursOutOfRange:
      'Günlük saatler 06:00–14:00 arasında başlamalı, 15:00–24:00 arasında bitmeli ve en az 3 saat sürmeli.',
    visitDurationOutOfRange: (place, minutes) =>
      `${place} için ${minutes === null ? 'istenen ziyaret süresi' : `${minutes} dakika`} izin verilen aralığın (15–360 dakika) dışında.`,
    startDateInPast: 'Gezi başlangıç tarihi geçmiş bir tarih olamaz.',
    mealTimesOutOfRange:
      'Öğle yemeği 10:00–16:00, akşam yemeği 16:00–22:00 arasında (arada en az 3 saat) ve yemek süresi 15–180 dakika arasında olmalıdır.',
    notAnInterest: (category) =>
      `${kind(category)} ilgi alanların arasında değil, bu yüzden bir şey değişmedi.`,
    lastVisit: (place, day) =>
      `${place} ${day === null ? 'o günün' : `${day}. günün`} tek ziyareti olduğu için kaldı. Önce başka bir yer ekle veya daha az gün planla.`,
    dayFull: (day) => `${day === null ? 'O gün' : `${day}. gün`} dolu, başka yer eklenemez.`,
    routeFull: 'Bütün günler dolu, başka yer eklenemez.',
    requiredUnavailable: (place) =>
      `${place} istediğin bir yer, ama ona yer kalmadı veya gezi tarihlerinde açık değil.`,
    dayDoesNotFit: (day) =>
      `${day === null ? 'Bir gün' : `${day}. gün`} çok uzun olacaktı, bu yüzden değişiklik yapılmadı.`,
    gapsNotFilled: 'Boş kalan zaman başka yerlerle doldurulmadı. Kendin yer ekleyebilirsin.',
    tooFewPlaces:
      'Bu kadar gün için yeterli yer yok. Daha az gün planla veya daha fazla yer türü bırak.',
    requiredDoNotFit:
      'Kalmasını istediğin yerler günlere sığmıyor. Bir yeri kaldır veya daha fazla gün planla.',
    movedToAnotherDay: (place, day) =>
      `${place} söylediğin günde kalamadı, ${day === null ? 'başka bir güne' : `${day}. güne`} alındı.`,
    overBudget: (amount, atLeast) =>
      amount === null
        ? 'Planlanan masraflar artık bütçeni aşıyor.'
        : `Planlanan masraflar artık bütçeni ${atLeast ? 'en az ' : ''}${amount} aşıyor.`,
    dayOverloaded: (day) =>
      `${day === null ? 'Bir gün' : `${day}. gün`} artık seçtiğin tempoya göre fazla uzun.`,
    dayTooLate: (day) =>
      `${day === null ? 'Bir gün' : `${day}. gün`} artık her zamanki bitiş saatini aşıyor.`,
    other: 'İsteğinin bir kısmı hiçbir şeyi değiştirmedi.',
  },

  rejections: {
    unsupported: 'Bu tür bir değişiklik henüz desteklenmiyor.',
    notUnderstood: 'Rotala isteğini anlayamadı.',
    unknownPlace: (name) =>
      `${name ? `“${name}” adında` : 'Bu adda'} bir yer bulunamadı. Arayıp kendin ekleyebilirsin.`,
    ambiguousPlace: (name) =>
      `${name ? `“${name}” adına` : 'Bu ada'} birden fazla yer uyuyor. İstediğin yeri ara.`,
    daysOutOfRange: 'Bir gezi 1 ile 7 gün arasında olur.',
    other: 'Rotala bu değişikliği yapamadı.',
  },
  supported: {
    set_budget: 'bütçe',
    set_day_count: 'gün sayısı',
    set_category_weight: 'bir yer türünden daha fazla veya daha az',
    set_max_walking: 'yürüme sınırı',
    add_place: 'yer ekleme',
    remove_place: 'yer kaldırma',
    move_place: 'bir yeri başka güne taşıma',
    swap_days: 'iki günü yer değiştirme',
    replace_place: 'bir yeri başka bir yerle değiştirme',
    set_pace: 'tempo',
    set_budget_level: 'bütçe düzeyi',
    set_accommodation_stop: 'konaklama yerine dönüş veya mola',
    set_day_hours: 'gün başlangıç ve bitiş saatleri',
    set_visit_duration: 'bir mekanın ziyaret süresi',
    set_visitor_type: 'ziyaretçi tipi (yerli veya yabancı)',
    set_start_date: 'gezi başlangıç tarihi',
    set_transit_modes: 'toplu taşıma araç tercihi (metro, tramvay, otobüs)',
    set_meal_times: 'öğle/akşam yemeği saatleri ve süresi',
  },

  categories,

  warnings: {
    PLACE_CLOSED: 'Bu yer planlanan saatte kapalı',
    HOURS_UNKNOWN: 'Bu tarihteki açılış saatleri bilinmiyor',
    HOURS_UNVERIFIED: 'Gitmeden önce açılış saatlerini kontrol et',
    PRAYER_TIMES: 'Namaz vakitlerinde ziyaret kısıtlanabilir',
    FEE_UNKNOWN: 'Giriş ücreti bilinmiyor, ücretsiz sayılmadı',
    FEE_SYNTHETIC: 'Giriş ücreti bir tahmin, yayımlanmış bir fiyat değil',
    FEE_ASSUMED_FREE: 'Ücretsiz varsayıldı; gitmeden önce giriş ücretini kontrol et',
    BUDGET_INCOMPLETE: 'Bazı giriş ücretleri bilinmiyor, toplam en az bu kadar',
    BUDGET_EXCEEDED: 'Planlanan masraflar bütçeni aşıyor',
    BUDGET_BELOW_ESTIMATES: 'Bütçen yemek ve ulaşım tahminlerini karşılamıyor',
    TRAVEL_ESTIMATED: 'Yol süresi kuş uçuşu mesafeye göre tahmin edildi',
    MEAL_OUTSIDE_WINDOW: 'Bu yemek her zamanki saat aralığına yerleştirilemedi',
    DAY_OVERLOADED: 'Bu gün, seçtiğin tempoya göre fazla uzun',
    DAY_WINDOW_EXCEEDED: 'Gün buradan sonra her zamanki bitiş saatini aşıyor',
    DAY_DOES_NOT_FIT: 'Bu gün planlanamayacak kadar dolu; yer açmak için düzenle',
    PLACE_INACTIVE: 'Bu yer şu anda kullanılamıyor',
    EXPLANATIONS_UNAVAILABLE: 'Bu rota için açıklamalar yok',
    REQUIRED_PLACE_INACTIVE: 'Eklediğin bir yer şu anda kullanılamıyor',
    REQUIRED_PLACE_CLOSED: 'Eklediğin bir yer gezinin her günü kapalı',
    REQUIRED_PLACE_NOT_SCHEDULED: 'Eklediğin bir yer rotaya sığdırılamadı',
  },
  warningClosedPlace: (name) => `${name} planlanan saatte kapalı`,
  warningRequiredPlace: {
    REQUIRED_PLACE_INACTIVE: (name) => `${name} şu anda kullanılamıyor`,
    REQUIRED_PLACE_CLOSED: (name) => `${name} gezinin her günü kapalı`,
    REQUIRED_PLACE_NOT_SCHEDULED: (name) => `${name} rotaya sığdırılamadı`,
  },
  warningOther: 'Gitmeden önce bunu kontrol et',

  reviews: {
    heading: 'Puanlar ve yorumlar',
    empty: 'Henüz değerlendirme yok',
    loading: 'Değerlendirmeler yükleniyor…',
    count: (n) => `${n} değerlendirme`,
    average: (avg, n) => `${avg.toFixed(1).replace('.', ',')} · ${n} değerlendirme`,
    yourRating: 'Puanın',
    starLabel: (n) => `${n} yıldız`,
    commentLabel: 'Yorum (isteğe bağlı)',
    commentPlaceholder: 'Diğer gezginler için kısa bir ipucu veya izlenim paylaş…',
    charsLeft: (n, max) => `${n} / ${max}`,
    save: 'Değerlendir',
    update: 'Güncelle',
    saving: 'Kaydediliyor…',
    remove: 'Değerlendirmeyi sil',
    deleting: 'Siliniyor…',
    saved: 'Değerlendirmen kaydedildi.',
    deleted: 'Değerlendirmen silindi.',
    chooseRating: '1 ile 5 arasında bir yıldız seç.',
    authorLabel: 'Gezgin',
    showMore: 'Daha fazla göster',
    yourReview: 'Değerlendirmen',
    inactiveDeleteOnly: 'Bu yer artık aktif değil. Yine de kendi değerlendirmeni silebilirsin.',
    inactiveUnavailable: 'Bu yer artık aktif olmadığı için değerlendirmeler kullanılamıyor.',
  },
}
