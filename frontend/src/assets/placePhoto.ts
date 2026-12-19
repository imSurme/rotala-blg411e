import galata from '@/assets/galata.webp'
import mosque from '@/assets/sultanahmet.webp'
import sophia from '@/assets/sophia.webp'

/** Only illustrate identified visits. All other places use their database category (FR-55). */
export function placePhoto(name: string) {
  switch (name) {
    case 'Galata Kulesi':
    case 'Galata Tower':
      return galata
    case 'Ayasofya':
    case 'Hagia Sophia':
    case 'Ayasofya-i Kebir Câmi-i Şerifi':
      return sophia
    case 'Blue Mosque':
    case 'Sultan Ahmed Mosque':
    case 'Sultan Ahmet Camii':
    case 'Sultanahmet Camii':
      return mosque
  }
}
