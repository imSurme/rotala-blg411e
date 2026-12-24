/** A place most visitors look for. */
interface Landmark {
  name: string
  en: string
  /** Longitude and latitude. */
  at: [number, number]
  /** Its sign (mapSigns.ts). */
  sign: string
}

/**
 * The names a visitor looks for first, the most famous one first: where two do not fit, that one
 * stays. OpenFreeMap's data has them only from close in, one of them twice (Topkapı) and one as a
 * park (Dolmabahçe). Names and positions as in our place table (OpenStreetMap data), but some
 * English names are shorter, and Taksim's sign is in the middle of the square, not on its metro.
 */
export const LANDMARKS: Landmark[] = [
  { name: 'Ayasofya', en: 'Hagia Sophia', at: [28.98, 41.0085], sign: 'sign-mosque' },
  { name: 'Topkapı Sarayı', en: 'Topkapı Palace', at: [28.984, 41.0128], sign: 'sign-sight' },
  { name: 'Sultanahmet Camii', en: 'Blue Mosque', at: [28.9766, 41.0054], sign: 'sign-mosque' },
  { name: 'Galata Kulesi', en: 'Galata Tower', at: [28.9742, 41.0256], sign: 'sign-sight' },
  { name: 'Kapalı Çarşı', en: 'Grand Bazaar', at: [28.9683, 41.011], sign: 'sign-sight' },
  { name: 'Dolmabahçe Sarayı', en: 'Dolmabahçe Palace', at: [28.9996, 41.039], sign: 'sign-sight' },
  { name: 'Kız Kulesi', en: "Maiden's Tower", at: [29.0041, 41.0211], sign: 'sign-sight' },
  {
    name: 'Süleymaniye Camii',
    en: 'Süleymaniye Mosque',
    at: [28.9638, 41.0162],
    sign: 'sign-mosque',
  },
  { name: 'Taksim Meydanı', en: 'Taksim Square', at: [28.9852, 41.037], sign: 'sign-sight' },
  { name: 'Yerebatan Sarnıcı', en: 'Basilica Cistern', at: [28.9776, 41.0089], sign: 'sign-sight' },
  { name: 'Mısır Çarşısı', en: 'Spice Bazaar', at: [28.9711, 41.0165], sign: 'sign-sight' },
  { name: 'Büyük Mecidiye Camii', en: 'Ortaköy Mosque', at: [29.0268, 41.0473], sign: 'sign-mosque' },
  { name: 'Rumeli Hisarı', en: 'Rumeli Fortress', at: [29.0561, 41.0849], sign: 'sign-sight' },
  { name: 'Beylerbeyi Sarayı', en: 'Beylerbeyi Palace', at: [29.04, 41.0427], sign: 'sign-sight' },
  { name: 'Kariye Camii', en: 'Chora Mosque', at: [28.939, 41.0312], sign: 'sign-mosque' },
  { name: 'Eyüp Sultan Camii', en: 'Eyüp Sultan Mosque', at: [28.9337, 41.048], sign: 'sign-mosque' },
  { name: 'Pierre Loti Tepesi', en: 'Pierre Loti Hill', at: [28.9336, 41.0536], sign: 'sign-sight' },
  {
    name: 'Büyük Çamlıca Camii',
    en: 'Grand Çamlıca Mosque',
    at: [29.0703, 41.0344],
    sign: 'sign-mosque',
  },
  { name: 'Yedikule Zindanları', en: 'Yedikule Fortress', at: [28.9232, 40.993], sign: 'sign-sight' },
  { name: 'Yıldız Sarayı', en: 'Yıldız Palace', at: [29.0117, 41.0507], sign: 'sign-sight' },
  { name: 'Anadolu Hisarı', en: 'Anadoluhisarı', at: [29.067, 41.0821], sign: 'sign-sight' },
]

/** The street every visitor walks along; its name comes before those of the sights on it. */
export const LANDMARK_STREET = 'İstiklal Caddesi'
