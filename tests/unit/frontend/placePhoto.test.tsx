/**
 * Verified local landmark photography (#169, FR-55, FR-57, NFR-30):
 * - Every audited entry has a real local WebP under 100 KiB and a traced open license.
 * - Table-driven alias checks across Turkish and English names.
 * - Ambiguous aliases, similar names, excluded records, unknown names and meals never get a photo.
 * - Image load errors cleanly restore the category fallback without broken icons or blocked editing.
 */
import { existsSync, readFileSync, statSync } from 'node:fs'
import { resolve } from 'node:path'

import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  AUDITED_PLACE_PHOTOS,
  placePhoto,
  placePhotoInfo,
  routeCoverPhoto,
} from '@/assets/placePhoto'
import { Cover } from '@/components/layout/Destination'
import { chooseLanguage } from '@/i18n'
import { MyRoutesPage } from '@/routes/MyRoutesPage'
import { PlaceThumb } from '@/routes/PlaceThumb'
import { RouteView } from '@/routes/RouteView'
import { VisitDialog } from '@/routes/VisitDialogs'
import { STORED } from './storedRoute'

const FRONTEND_ROOT = resolve(process.cwd())
const REPO_ROOT = resolve(FRONTEND_ROOT, '..')
const MAX_WEBP_BYTES = 100 * 1024

afterEach(() => {
  vi.unstubAllGlobals()
  act(() => chooseLanguage('en'))
})

describe('audited place photos (#169)', () => {
  it('includes at least 20 distinct active landmarks, each under 100 KiB and non-Google', () => {
    expect(AUDITED_PLACE_PHOTOS.length).toBeGreaterThanOrEqual(20)
    const uniqueSrcs = new Set(AUDITED_PLACE_PHOTOS.map((entry) => entry.src))
    expect(uniqueSrcs.size).toBe(AUDITED_PLACE_PHOTOS.length)

    // Check every public/photos WebP exists on disk and stays under 100 KiB.
    for (const entry of AUDITED_PLACE_PHOTOS) {
      expect(entry.sourceUrl).not.toMatch(/google/i)
      expect(entry.license.trim().length).toBeGreaterThan(0)
      if (entry.src.includes('/photos/')) {
        const filename = entry.src.split('/photos/')[1]
        const full = resolve(FRONTEND_ROOT, 'public/photos', filename)
        expect(existsSync(full), `missing ${filename}`).toBe(true)
        expect(statSync(full).size, `${filename} exceeds 100 KiB`).toBeLessThanOrEqual(
          MAX_WEBP_BYTES,
        )
      }
    }

    // Check the 4 bundled Unsplash WebPs (including decorative city cover) are all under 100 KiB.
    for (const file of ['istanbul.webp', 'galata.webp', 'sophia.webp', 'sultanahmet.webp']) {
      const full = resolve(FRONTEND_ROOT, 'src/assets', file)
      expect(existsSync(full), `missing ${file}`).toBe(true)
      expect(statSync(full).size, `${file} exceeds 100 KiB`).toBeLessThanOrEqual(MAX_WEBP_BYTES)
    }
  })

  it('resolves every verified alias in both languages to its own landmark photo', () => {
    for (const entry of AUDITED_PLACE_PHOTOS) {
      expect(entry.aliases.length).toBeGreaterThan(0)
      for (const alias of entry.aliases) {
        expect(placePhoto(alias), alias).toBe(entry.src)
        expect(placePhotoInfo(alias)?.subject, alias).toBe(entry.subject)
      }
    }
  })

  it.each([
    // Ambiguous aliases shared by two distinct landmarks in cleaned_places.json
    'Mihrimah Sultan Camii',
    'Fatih Camii',
    'Fatih Mosque',
    'Bezmialem Valide Sultan Camii',
    'Aya Triada Rum Ortodoks Kilisesi',
    'Hagia Triada Greek Orthodox Church',
    'Firuz Ağa Mosque',
    // Excluded exit node and inactive records (#169 audit)
    'Basilica Cistern (Exit)',
    'Haseki Hürrem Hamamı',
    'Haseki Hürrem Hammam',
    'Kapali Carsi',
    // Similar names that must never fuzzy-match
    'Galata Bridge',
    'Galata Köprüsü',
    'Topkapı Bus Station',
    'Ayasofya Kebab',
    'Blue Mosque Square',
    // Unknown names and meals
    'Unknown Monument',
    'Lunch',
    'Dinner',
    'Öğle yemeği',
    'Akşam yemeği',
    '',
  ])('never assigns a photo to "%s"', (name) => {
    expect(placePhoto(name)).toBeUndefined()
    expect(placePhotoInfo(name)).toBeUndefined()
  })

  it('maps active Grand Bazaar and Basilica Cistern consistently in Turkish and English', () => {
    expect(placePhoto('Kapalı Çarşı')).toBe(placePhoto('Grand Bazaar'))
    expect(placePhoto('Kapalı Çarşı')).toContain('grand-bazaar.webp')
    expect(placePhoto('Yerebatan Sarnıcı')).toBe(placePhoto('Basilica Cistern'))
    expect(placePhoto('Yerebatan Sarnıcı')).toContain('basilica-cistern.webp')
  })

  it('has no alias colliding across two distinct landmarks in cleaned_places.json', () => {
    const raw = JSON.parse(
      readFileSync(resolve(REPO_ROOT, 'data/processed/cleaned_places.json'), 'utf8'),
    ) as { places?: Record<string, unknown>[] } | Record<string, unknown>[]
    const rows = Array.isArray(raw) ? raw : (raw.places ?? [])
    const sameLandmark: Record<string, string> = {
      'node/4721808990': 'Q505954',
      'way/988346544': 'Q3404565',
    }
    const subjectsByName = new Map<string, Set<string>>()
    for (const row of rows) {
      const osmKey = `${String(row.osm_type)}/${String(row.osm_id)}`
      const subj = (row.wikidata_id as string | null) || sameLandmark[osmKey] || osmKey
      for (const field of ['name', 'name_en'] as const) {
        const value = typeof row[field] === 'string' ? row[field].trim() : ''
        if (!value) continue
        const set = subjectsByName.get(value) ?? new Set<string>()
        set.add(subj)
        subjectsByName.set(value, set)
      }
    }
    for (const entry of AUDITED_PLACE_PHOTOS) {
      for (const alias of entry.aliases) {
        const matched = subjectsByName.get(alias)
        if (matched) {
          expect(matched.size, `ambiguous alias "${alias}"`).toBe(1)
        }
      }
    }
  })
})

describe('PlaceThumb fallback (#169)', () => {
  it('renders a lazy 36x36 decorative thumbnail and restores the category icon on error', () => {
    const { container } = render(
      <PlaceThumb src="/photos/topkapi-palace.webp" category="palace" />,
    )
    const img = container.querySelector('img')
    expect(img).not.toBeNull()
    expect(img).toHaveAttribute('loading', 'lazy')
    expect(img).toHaveAttribute('alt', '')
    expect(img).toHaveAttribute('width', '36')
    expect(img).toHaveAttribute('height', '36')
    expect(container.querySelector('svg')).toBeNull()

    fireEvent.error(img!)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('svg')).not.toBeNull()
  })

  it('renders the category icon when no photo exists', () => {
    const { container } = render(<PlaceThumb src={undefined} category="museum" />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('svg')).not.toBeNull()
  })
})

describe('VisitDialog photo credit and error recovery (#169)', () => {
  it('shows the same photo across EN/TR with attribution credit and recovers cleanly on load error', () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))
    // Place 12 in STORED is Topkapı Sarayı / Topkapı Palace (CC BY-SA 3.0 -> requiresCredit: true).
    const { container, rerender } = render(
      <VisitDialog route={STORED} id={12} close={vi.fn()} reload={vi.fn()} />,
    )
    const imgEn = container.querySelector<HTMLImageElement>('img.detail-photo')
    expect(imgEn).not.toBeNull()
    expect(imgEn!.getAttribute('src')).toContain('topkapi-palace.webp')
    expect(screen.getByRole('link', { name: 'Source' })).toHaveAttribute(
      'href',
      expect.stringContaining('commons.wikimedia.org'),
    )

    // Switching language keeps the exact same photo and translates the credit label.
    act(() => chooseLanguage('tr'))
    rerender(<VisitDialog route={STORED} id={12} close={vi.fn()} reload={vi.fn()} />)
    const imgTr = container.querySelector<HTMLImageElement>('img.detail-photo')
    expect(imgTr).not.toBeNull()
    expect(imgTr!.getAttribute('src')).toBe(imgEn!.getAttribute('src'))
    expect(screen.getByRole('link', { name: 'Kaynak' })).toBeInTheDocument()

    // Failing image hides the photo and credit without breaking the dialog.
    fireEvent.error(imgTr!)
    expect(container.querySelector('img.detail-photo')).toBeNull()
    expect(screen.queryByRole('link', { name: 'Kaynak' })).toBeNull()
    expect(screen.getByRole('heading', { name: 'Topkapı Sarayı' })).toBeInTheDocument()
  })
})

describe('route cover photo matching (#169)', () => {
  it('picks the first audited landmark photo from ordered route visit names', () => {
    const info = routeCoverPhoto(['Unknown Place', 'Lunch', 'Topkapı Sarayı', 'Galata Kulesi'])
    expect(info?.src).toContain('topkapi-palace.webp')
    expect(routeCoverPhoto(['Unknown Place', 'Fatih Camii'])).toBeUndefined()
    expect(routeCoverPhoto(undefined)).toBeUndefined()
  })

  it('renders the matched route photo in Cover and falls back to the city cover on error', () => {
    const topkapi = placePhotoInfo('Topkapı Sarayı')!
    const { container } = render(<Cover routeId="r1" photo={topkapi} />)
    const img = container.querySelector<HTMLImageElement>('img.cover')
    expect(img).not.toBeNull()
    expect(img!.getAttribute('src')).toContain('topkapi-palace.webp')

    fireEvent.error(img!)
    expect(img!.getAttribute('src')).not.toContain('topkapi-palace.webp')
  })

  it('uses cover_places on MyRoutesPage cards and falls back when none match', async () => {
    render(
      <MyRoutesPage
        load={async () => ({
          ok: true,
          routes: {
            saved: [
              {
                id: 'r-saved',
                title: 'Palace Day',
                start_date: '2026-12-26',
                day_count: 1,
                updated_at: '2026-12-20T12:00:00Z',
                version: 1,
                cover_places: ['Dolmabahçe Sarayı', 'Dolmabahçe Palace'],
              },
            ],
            drafts: [
              {
                id: 'r-draft',
                title: null,
                start_date: '2026-12-27',
                day_count: 1,
                updated_at: '2026-12-20T12:00:00Z',
                version: 1,
                cover_places: ['Unknown Spot'],
              },
            ],
          },
        })}
        rename={vi.fn()}
        remove={vi.fn()}
        onOpen={vi.fn()}
        onPlanTrip={vi.fn()}
      />,
    )
    const imgs = await screen.findAllByRole('presentation')
    const covers = imgs.filter((el) => el.classList.contains('cover'))
    expect(covers).toHaveLength(2)
    expect(covers[0].getAttribute('src')).toContain('dolmabahce-palace.webp')
    expect(covers[1].getAttribute('src')).not.toContain('/photos/')
  })

  it('uses the first photographed stop as the RouteView header cover', async () => {
    const { container } = render(
      <RouteView
        load={async () => ({ ok: true, route: STORED })}
        save={vi.fn()}
        loadTransit={async () => ({ ok: true, data: { version: 1, available: false, legs: [] } })}
        onBack={vi.fn()}
      />,
    )
    await screen.findByRole('heading', { name: STORED.title ?? 'Draft' })
    const cover = container.querySelector<HTMLImageElement>('.route-header img.cover')
    expect(cover).not.toBeNull()
    // Stop 1 in STORED is Blue Mosque (sultanahmet.webp).
    expect(cover!.getAttribute('src')).toContain('sultanahmet.webp')
  })
})
