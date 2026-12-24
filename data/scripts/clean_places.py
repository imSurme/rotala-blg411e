"""Place cleaning, deduplication, normalization, and verification pipeline.

Implements T-01 (WBS-1.2, WBS-1.3, D-01, FR-01, FR-02, FR-03, FR-04, FR-05) and R-07 mitigation
(DatabaseSchema.md §3.1). Transforms collected place records and verified manual data into
schema-compliant records ready for PostgreSQL/PostGIS loading.

Province Boundary (`data/scripts/istanbul_boundary.json`):
- Source: OpenStreetMap administrative boundary relation #223474
  (`name="İstanbul"`, `admin_level="4"`, `ISO3166-2="TR-34"`).
- Downloaded: 2026-11-07 via Nominatim/Overpass (`polygon_geojson=1`).
- License: Open Data Commons Open Database License (ODbL), © OpenStreetMap contributors.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from data.scripts.collect_places import ISTANBUL_BBOX

logger = logging.getLogger(__name__)

# Category defaults from DatabaseSchema.md v1.2 & Migration 0003
CATEGORY_DEFAULTS: dict[str, dict[str, Any]] = {
    "museum": {
        "default_visit_minutes": 90,
        "default_fee_try": None,
        "default_opening_hours": "Tu-Su 10:00-17:00",
    },
    "palace": {
        "default_visit_minutes": 120,
        "default_fee_try": None,
        "default_opening_hours": "Tu-Su 09:00-17:00",
    },
    "historic": {
        "default_visit_minutes": 30,
        "default_fee_try": None,
        "default_opening_hours": "Mo-Su 09:00-17:00",
    },
    "place_of_worship": {
        "default_visit_minutes": 30,
        "default_fee_try": 0.0,
        "default_opening_hours": "Mo-Su 09:00-17:00",
    },
    "viewpoint": {
        "default_visit_minutes": 30,
        "default_fee_try": 0.0,
        "default_opening_hours": "Mo-Su 09:00-22:00",
    },
    "park": {
        "default_visit_minutes": 60,
        "default_fee_try": 0.0,
        "default_opening_hours": "Mo-Su 09:00-22:00",
    },
    "market": {
        "default_visit_minutes": 60,
        "default_fee_try": 0.0,
        "default_opening_hours": None,
    },
    "attraction": {
        "default_visit_minutes": 60,
        "default_fee_try": None,
        "default_opening_hours": None,
    },
}

DAY_MAP = {
    "mo": 0,
    "tu": 1,
    "we": 2,
    "th": 3,
    "fr": 4,
    "sa": 5,
    "su": 6,
}

_FORBIDDEN_SCHEMES = ("javascript:", "data:", "vbscript:", "mailto:", "tel:", "file:", "ftp:")
_FEE_NUMERIC_RE = re.compile(
    r"^\s*(\d+(?:[.,]\d{1,2})?)\s*(try|tl|₺|eur|€)?\s*$",
    re.IGNORECASE,
)


# Known OSM Wikidata tag corrections identified during PR #17, WBS-1.3 (#55) & #33 P625 audits:
# - node/1620494633 ("Hatice Turhan Sultan Türbesi"): person Q621548 -> tomb Q66537010.
# - way/103953125 ("Sultan Ahmet Türbesi"): person Q114749 (Ahmed I) -> tomb Q55698720.
# - way/132277802 ("Firuz Ağa Camii", Fatih): Beyoğlu Firuz Ağa Mescidi Q127418248 -> Q2565317.
# - node/6271751254 ("Aziz Yahya Kilisesi"): mislinked Q25477759 -> None.
# - node/13313649957 ("Gezi Parkı olaylarının gerçekleştiği yer"): protests event Q13410316 -> None.
# - node/12002547773 ("File Market"): retail company Q112228237 -> None.
# - way/326372295 ("Yıldız Sarayı Müze Müdürlüğü"): government agency Q108564974 -> None.
# - way/498861682 ("Arnavutköy Aya Strati Taksiarhi Kilisesi"): Cunda Q25474782 -> None.
# - way/1184924695 ("Yerebatan Sarnıcı"): link cistern polygon to Q216511 with clean English name
#   and official KTB URL so `way > node` deduplication deactivates the exit pin
#   `node/11006008339` ("Basilica Cistern (Exit)") (#154).
# - node/4540946906 ("Eyüp Tepesi", OSM name:tr "مقهى بيرلوتي"): Pierre Loti Hill (Q6581129).
# - way/175523076 ("Milli Saraylar Resim Müzesi;Resim Müzesi"): strip OSM semicolon alt-name.
# - node/2246566959 & node/5108828689: clean EN/TR viewpoint names distinguishing observation deck
#   from Sapphire mall (`way/156828034`).
_WIKIDATA_OVERRIDES: dict[tuple[str, int], dict[str, Any]] = {
    ("node", 1620494633): {
        "wikidata_id": "Q66537010",
        "description": "Ottoman imperial tomb in Fatih, Istanbul",
        "wikidata_sitelinks": 4,
    },
    ("way", 103953125): {
        "wikidata_id": "Q55698720",
        "description": "Ottoman imperial tomb in Fatih, Istanbul",
        "wikidata_sitelinks": 8,
    },
    ("way", 132277802): {
        "wikidata_id": "Q2565317",
        "description": "Historic mosque in Fatih, Istanbul",
        "wikidata_sitelinks": 18,
    },
    ("node", 6271751254): {
        "wikidata_id": None,
        "description": "Turkish Orthodox church in Beyoğlu, Istanbul",
        "wikidata_sitelinks": None,
    },
    ("node", 13313649957): {
        "wikidata_id": None,
        "description": None,
        "wikidata_sitelinks": None,
    },
    ("node", 12002547773): {
        "wikidata_id": None,
        "description": None,
        "wikidata_sitelinks": None,
    },
    ("way", 326372295): {
        "wikidata_id": None,
        "description": None,
        "wikidata_sitelinks": None,
    },
    ("way", 498861682): {
        "wikidata_id": None,
        "description": "Greek Orthodox church in Arnavutköy, Beşiktaş, Istanbul",
        "wikidata_sitelinks": None,
    },
    ("way", 1184924695): {
        "wikidata_id": "Q216511",
        "name_en": "Basilica Cistern",
        "description": "cistern of Byzantine Constantinople",
        "wikidata_sitelinks": 41,
        "website": "https://yerebatansarnici.gov.tr/",
    },
    ("node", 4540946906): {
        "name": "Pierre Loti Tepesi",
        "name_en": "Pierre Loti Hill",
        "wikidata_id": "Q6581129",
        "description": "Hilltop viewpoint overlooking the Golden Horn in Eyüpsultan, Istanbul",
        "wikidata_sitelinks": 4,
    },
    ("way", 175523076): {
        "name": "Milli Saraylar Resim Müzesi",
        "name_en": "National Palaces Painting Museum",
    },
    ("node", 2246566959): {
        "name": "Istanbul Sapphire Seyir Terası",
        "name_en": "Istanbul Sapphire Observation Deck",
    },
    ("node", 5108828689): {
        "name_en": "Sarayburnu Viewpoint",
    },
}

# Known OSM category omissions identified in Issues #40, #44 & #154 (FR-04, FR-22, FR-35):
# - way/24826707 ("Dolmabahçe Sarayı") is tagged only `leisure=park` in OSM.
# - way/61736367 ("Beylerbeyi Sarayı") is tagged only `tourism=museum` in OSM.
# - node/4477143891 ("Yıldız Sarayı") is tagged only `tourism=attraction` in OSM.
# - relation/21597522 ("Tekfur Sarayı Müzesi") is a Byzantine palace museum missing `palace`.
# - relation/4742554 ("Aya İrini Kilisesi") is a ticketed museum in Topkapı's courtyard, not free.
# - way/23236783 ("Galata Kulesi") is operated as a DÖSİMM museum (`muze.gov.tr`), missing `museum`
#   and `viewpoint`.
# - way/1184924695 ("Yerebatan Sarnıcı") is a KTB MüzeKart museum (yerebatansarnici.gov.tr).
_CATEGORY_OVERRIDES: dict[tuple[str, int], dict[str, Any]] = {
    ("way", 23236783): {
        "category_code": "museum",
        "extra_categories": ["attraction", "historic", "viewpoint"],
    },
    ("way", 24826707): {
        "category_code": "palace",
        "extra_categories": ["museum", "park"],
    },
    ("way", 61736367): {
        "category_code": "palace",
        "extra_categories": ["museum"],
    },
    ("node", 4477143891): {
        "category_code": "palace",
        "extra_categories": ["attraction"],
    },
    ("relation", 21597522): {
        "category_code": "museum",
        "extra_categories": ["historic", "palace"],
    },
    ("relation", 4742554): {
        "category_code": "museum",
        "extra_categories": ["historic", "place_of_worship"],
    },
    ("way", 1184924695): {
        "category_code": "museum",
        "extra_categories": ["attraction", "historic"],
    },
}

# Additive extra categories for iconic Istanbul viewpoints whose OSM primary tag is tower, park,
# attraction, fortress, or museum (unioned onto OSM categories so existing extras are preserved).
_EXTRA_CATEGORY_OVERRIDES: dict[tuple[str, int], tuple[str, ...]] = {
    ("relation", 4429796): ("viewpoint",),  # Kız Kulesi (Maiden's Tower)
    ("relation", 9948513): ("viewpoint",),  # Büyük Çamlıca (Büyük Çamlıca Hill)
    ("way", 722961117): ("viewpoint",),  # Çamlıca Televizyon Kulesi (Camlica TV Tower)
    ("relation", 7318154): ("viewpoint",),  # Rumeli Hisarı (Rumeli Fortress)
    ("way", 403116670): ("viewpoint",),  # Yoros (Yoros Castle)
    ("way", 48962874): ("viewpoint",),  # Ulus Parkı (Ulus Park)
    ("way", 883967369): ("viewpoint",),  # Mihrabat Korusu (Mihrabat Nature Park)
    ("way", 412141123): ("viewpoint",),  # Aydos (Aetos) Kalesi (Aydos Castle)
}

# Interior venues inside Kapalıçarşı (`way/303807317`, OSM `Mo-Sa 9:00-19:00`, closed Sunday)
# whose OSM records omit opening hours so they would otherwise be suggested on Sundays.
_OPENING_HOURS_OVERRIDES: dict[tuple[str, int], str] = {
    ("way", 303803642): "Mo-Sa 09:00-19:00",  # Sandal Bedesten (inside Kapalıçarşı)
    ("way", 386900455): "Mo-Sa 09:00-19:00",  # Rubi Hanı / Rabia Hanı (inside Kapalıçarşı)
    ("way", 303803638): "Mo-Sa 09:00-19:00",  # Sepetçi Han (inside Kapalıçarşı)
    ("way", 1364844517): "Mo-Sa 09:00-19:00",  # Kapalıçarşı Çakır Ağa Camii (inside Kapalıçarşı)
}

# Paid or restricted viewpoints, parks, and tourist-ticketed mosques missing `fee=yes` in OSM
# (Issue #40, FR-04, FR-35). Setting `fee_status = 'unknown'` when OSM has no fee tag prevents them
# from inheriting a 0 TL (`fee_status = 'default'`) category default until verified fees are loaded.
_PAID_FEE_OVERRIDES: frozenset[tuple[str, int]] = frozenset(
    {
        # Viewpoints with admission or private/paid terrace access
        ("node", 2246566959),  # Istanbul Sapphire (observation deck)
        ("node", 5120269825),  # Agora hotel terrace
        ("node", 9217147447),  # Cam Teras
        ("node", 14333940201),  # Buyuk Valide Han (rooftop)
        # Paid nature parks, arboretums, and restricted botanical gardens
        ("way", 516901046),  # Atatürk Arboretumu
        ("node", 9062385906),  # Falih Rıfkı Atay Tabiat Parkı
        ("way", 883967369),  # Mihrabat Korusu
        ("node", 4763681623),  # Alfred Heilbronn Botanik Bahçesi
        # Mosques charging foreign-visitor gallery admission (verified per-visitor fees in WBS-1.3)
        ("way", 109862851),  # Ayasofya
        ("relation", 7614527),  # Kariye Camii
    }
)

# Open-air monuments without a gate or ticket office (CR-14, #195, FR-03, FR-04).
# `categories.default_fee_try` stays NULL for `historic` and `attraction` so gated cisterns,
# fortresses, and towers remain `unknown` unless verified; these pure OSM `historic=*` tags and
# the audited explicit overrides below are stored with `fee_status = 'default'` (0.00 TRY,
# `FEE_ASSUMED_FREE`) without a source URL.
_GATELESS_HISTORIC_TAGS: frozenset[str] = frozenset(
    {"aqueduct", "city_gate", "fountain", "column", "square"}
)

_GATELESS_MONUMENT_OVERRIDES: frozenset[tuple[str, int]] = frozenset(
    {
        # Attraction (5)
        ("relation", 4473230),
        ("relation", 151874),
        ("way", 319029239),
        ("node", 5244803053),
        ("node", 5108843098),
        # Historic monument (32)
        ("way", 1120852417),
        ("way", 1153684927),
        ("way", 1120852418),
        ("node", 1908677124),
        ("node", 4695996389),
        ("node", 5184094322),
        ("way", 936748766),
        ("way", 936365265),
        ("node", 8680809215),
        ("node", 4580125160),
        ("node", 10029601210),
        ("node", 10931260134),
        ("node", 5001163522),
        ("node", 4549090632),
        ("node", 14321353489),
        ("node", 2852238747),
        ("node", 2852239163),
        ("node", 2832656982),
        ("node", 1426032250),
        ("node", 4303108295),
        ("node", 4330819713),
        ("node", 10690434505),
        ("node", 9437906781),
        ("node", 14007467626),
        ("node", 7107675458),
        ("node", 6502395905),
        ("way", 252473066),
        ("node", 6502392074),
        ("node", 6171043314),
        ("node", 9166929212),
        ("node", 7651602485),
        ("node", 7651620473),
        # Archaeological site (2)
        ("way", 403116670),
        ("way", 1415337774),
        # Ruins (9)
        ("node", 12382547352),
        ("node", 2201717708),
        ("way", 1108097141),
        ("node", 10139098103),
        ("node", 10139098094),
        ("node", 10139098105),
        ("node", 13094040818),
        ("node", 6822252690),
        ("way", 1558498240),
        # Free public archaeoparks, tombs, churches, külliyes, passages, pavilions & open ruins (39)
        ("node", 4977947521),  # Ayios Polieuktos Kilisesi (İBB Saraçhane Archaeopark)
        ("way", 201822204),  # Saraçhane Arkeopark ve Ziyaretçi Alanı
        ("node", 14007018311),  # Sarayburnu Arkeopark
        ("way", 1550310353),  # Arkeopark
        ("way", 103953125),  # Sultan Ahmet Türbesi
        ("node", 1620494633),  # Hatice Turhan Sultan Türbesi
        ("way", 534108299),  # Muhammed El-Ensari Türbesi
        ("way", 936868781),  # Haşım Baba açık türbesi
        ("way", 1245464080),  # St. George's Anglikan Kilisesi
        ("way", 1015679704),  # Georgios Kilisesi
        ("way", 709297499),  # Khalkedon Kilisesi
        ("node", 3374678648),  # Kara Mustafa Paşa Külliyesi
        ("node", 3383039241),  # Bayram Paşa Külliyesi
        ("way", 112659195),  # Tahtakale Hamamı (free commercial bazaar)
        ("node", 11757911880),  # Hazzopulo Pasajı (free historic passage)
        ("way", 498879789),  # Malta Köşkü (İBB Beltur pavilion in public park)
        ("way", 48968788),  # Çadır Köşkü (İBB Beltur pavilion in public park)
        ("node", 2282062752),  # Büyükçekmece Kervansaray (Kurşunlu Han)
        ("way", 421469048),  # Viaport Outlet (open-air mall, free entry)
        ("way", 582310548),  # Riva Kalesi (open coastal castle)
        ("way", 643467902),  # Şile Kalesi (exterior harbor view)
        ("way", 31619713),  # Rumeli Feneri Kalesi (open coastal fortress)
        ("way", 487484996),  # İnceğiz Mağaraları (open-air rock-cut caves)
        ("way", 1184851395),  # Bukoleon Sarayı Kalıntıları (exterior along Kennedy Cd.)
        ("node", 13615790287),  # Lausos Sarayı'nın Kalıntıları (open-air park ruins)
        ("way", 1075801479),  # Antiochos Sarayı'nın Kalıntıları (exterior beside square)
        ("way", 23261483),  # Mermer Kule Burcu (exterior Byzantine wall tower)
        ("way", 23272340),  # Porta Aurea (exterior Golden Gate)
        ("way", 23272351),  # Tower of Cannon (exterior wall tower)
        ("node", 6373152085),  # Prison of Anemas (exterior land-wall view)
        ("way", 1564829862),  # Selymbria (coastal park wall traces)
        ("way", 882200685),  # Khalkenon Limanı (open Kadıköy waterfront)
        ("way", 237615662),  # Khalkedon Antik Şehri (open urban Kadıköy streets)
        ("node", 12001618898),  # Balıklı Havuz (free outdoor pool)
        ("node", 6861167471),  # Tarihi Sütun (open-air stone column)
        ("node", 9482768518),  # Jet Uçağı Anıtı (open-air monument)
        ("node", 4481332089),  # Alibeyköy Mısır Heykeli (open-air monument)
        ("node", 10285668491),  # İçerenköy Kavşağı Heykeli (open-air monument)
        ("way", 1080728907),  # İstanbul Kuş Cenneti (open-air lagoon shoreline)
        # Curated Kadıköy landmarks without OSM fee tags (#193)
        ("way", 473151877),  # Haydarpaşa Garı (exterior/curated, inactive during restoration)
        ("way", 66320564),  # Moda Sahili (open coastal park)
        ("way", 236502542),  # Kadıköy Çarşısı (open pedestrian market quarter)
        ("way", 549560880),  # Bağdat Caddesi (open public boulevard)
    }
)

# Non-public terraces, closed restoration venues, non-place nodes, unlinked duplicate/spam pins,
# palace sub-parts visited on the parent palace ticket, and palace gates that are not visits of
# their own (Issues #40, #44, #55, #154, #176; Q-54, FR-02, FR-22). Parent palaces, separately
# listed active museums (e.g. Milli Saraylar Resim Müzesi, Saray Koleksiyonları Müzesi, Aya İrini,
# İstanbul Arkeoloji Müzeleri), and OSM-named Yıldız museums not confirmed on the Yıldız Sarayı
# ticket (`millisaraylar.gov.tr/Lokasyon/5/Yildiz-Sarayi`) stay active.
_DEACTIVATED_OVERRIDES: frozenset[tuple[str, int]] = frozenset(
    {
        ("node", 5120269825),  # Agora hotel terrace (private hotel terrace)
        ("node", 14333940201),  # Buyuk Valide Han (rooftop without official visitor access)
        ("node", 13313649957),  # Gezi protests event marker node (park itself is way/4471925)
        ("node", 12002547773),  # File Market (retail grocery supermarket branch)
        ("way", 326372295),  # Yıldız Sarayı Müze Müdürlüğü (administrative office)
        ("way", 1153966162),  # Büyük Saray Mozaikleri Müzesi (closed for restoration)
        ("node", 1346157990),  # Askerî Müze, Harbiye (closed for restoration)
        ("node", 3254468506),  # Adam Mickiewicz Müzesi (listed KAPALI on DÖSİMM)
        ("node", 10032971940),  # "Müze Girişi" (gate pin, not a museum)
        ("node", 14038730202),  # "Сладости Baklavist" (sweet shop mistagged as museum)
        ("node", 14038557504),  # Russian duplicate POI pin of Ortaköy Mosque
        ("node", 14038557701),  # Russian duplicate POI pin of Topkapı Palace
        ("node", 14038557702),  # Russian duplicate POI pin of Taksim Square
        ("node", 14038557801),  # Russian duplicate POI pin of Dolmabahçe Palace
        ("node", 14038730201),  # Russian duplicate POI pin of Nişantaşı
        ("node", 14038730301),  # Russian duplicate POI pin of Church of St. Mary
        ("node", 4721808990),  # Unlinked duplicate node of Kapalı Çarşı
        ("relation", 1555271),  # Unlinked duplicate relation of Ayasofya (way/109862851)
        ("node", 12997285701),  # Unlinked duplicate node of Türk ve İslam Eserleri Müzesi
        ("way", 319020883),  # Unlinked duplicate way of İstanbul Arkeoloji Müzeleri
        ("way", 988346544),  # Unlinked duplicate way of Rahmi M. Koç Müzesi
        ("node", 3580821812),  # Unlinked duplicate node of Adam Mickiewicz Müzesi
        ("node", 9909824529),  # Unlinked duplicate node of Orhan Kemal Müzesi
        ("node", 5244801843),  # Unlinked duplicate node of Marmara Üniv. Cumhuriyet Müzesi
        ("node", 3400112453),  # Unlinked duplicate node of Yedikule Zindanları
        # Palace sub-parts visited on the parent ticket & palace gates (Q-54, #44)
        ("way", 175516451),  # Dolmabahçe Sarayı Selamlık Bölümü
        ("way", 263949137),  # Dolmabahçe Sarayı Harem Bölümü
        ("way", 263949162),  # Dolmabahçe Sarayı Muayede Salonu
        ("way", 914394417),  # Dolmabahçe Sarayı İç Hazine Dairesi
        ("node", 13084855510),  # Dolmabahçe Sarayı Deniz Kapısı (a gate, not a visit of its own)
        ("way", 1423624917),  # Camlı Köşk (inside Dolmabahçe Palace complex)
        ("way", 61736405),  # Beylerbeyi Sarayı Selamlık Sahil Köşkü
        ("way", 61736406),  # Beylerbeyi Sarayı Haremlik Sahil Köşkü
        ("way", 401282988),  # Sarı Köşk (Üsküdar, inside Beylerbeyi Palace garden)
        ("way", 1209843521),  # Mermer Köşk (inside Beylerbeyi Palace complex)
        ("way", 1209845848),  # Ahır Köşkü (inside Beylerbeyi Palace complex)
        ("way", 335364925),  # Bâb-ı Hümâyûn (a gate, not a visit of its own)
        ("way", 1272160893),  # Gülhane Kapısı (a gate, not a visit of its own)
        ("node", 13357454659),  # Hasbahçe Kapısı (a gate, not a visit of its own)
        ("way", 261826733),  # Beşir Ağa Camii (inside Topkapı Palace Second Courtyard)
        ("way", 261824325),  # Sofa-i Hümâyûn Camii (inside Topkapı Palace Fourth Courtyard)
        ("way", 1272157516),  # SARNIÇ CISTERN (inside Topkapı Palace Second/Third Courtyard)
        ("way", 324022454),  # Büyük Mabeyn Köşkü (inside Yıldız Palace complex)
        ("way", 324173876),  # Set Köşkü (inside Yıldız Palace complex)
        # Duplicate landmarks, closed venues, and non-public hotel/passage (#154)
        ("node", 11006008339),  # Basilica Cistern (Exit) pin (superseded by way/1184924695)
        ("relation", 8120955),  # İbrahim Paşa Sarayı (same building as node/5113500256 TİEM)
        ("way", 23272338),  # Porta Aurea / Golden Gate (duplicate OSM pylon way of way/23272340)
        ("node", 12243524937),  # Fethiye Müzesi (closed on muze.gov.tr FET01; Camii active)
        ("node", 3374678647),  # Koca Sinan Paşa Külliyesi (duplicate of relation/18146537)
        ("node", 2514747643),  # Turkuazoo Akvaryum (dup of node/4966376521; closed 2025-01-01)
        ("node", 4966376521),  # Turkuazoo / SEA LIFE Istanbul (permanently closed 2025-01-01)
        ("way", 498861861),  # Çırağan Sarayı (operates as Kempinski hotel, not a public sight)
        ("way", 895150392),  # Çırağan Sarayı Geçidi (`access=private` passage next to hotel)
        # Archaeology Museums sub-units on the same 15 EUR / MüzeKart ticket (Q-54, #167)
        ("way", 103339339),  # Çinili Köşk (unit of way/335374188 İstanbul Arkeoloji Müzeleri)
        ("way", 103339340),  # Eski Şark Eserleri Müzesi (unit of way/335374188)
        # Non-sightseeing commercial spa, spam, closed, relocated, military & private (#195)
        ("way", 151790453),  # Haseki Hürrem Hamamı (reservation-only luxury spa, no sightseeing)
        ("node", 14303821801),  # شغل (OSM spam node)
        ("node", 14255273701),  # girgir (OSM spam/test node)
        ("node", 13849430102),  # ev2 (OSM test node)
        ("node", 9708710318),  # tab ilaç (private pharma building mistagged historic)
        ("node", 7389731686),  # şişecam paşabahçe tuzla (private industrial glass factory)
        ("node", 13939188489),  # Vitasand Akvaryum Kumu (industrial sand/mineral supplier)
        ("node", 9833781318),  # Çözüm Noktasi (İBB municipal kiosk mistagged historic)
        ("node", 13828461502),  # Ekstrem akvaryum (retail pet shop)
        ("node", 6176125982),  # Albino Akvaryum (retail pet shop)
        ("node", 5257521054),  # Atılım Aquarium (retail pet shop)
        ("relation", 4297528),  # TCG Uluçalireis (relocated outside Istanbul to Çanakkale)
        ("way", 172372887),  # Endem TV Kulesi (abandoned unfinished construction site)
        ("node", 4763681623),  # Alfred Heilbronn Botanik Bahçesi (closed to public)
        ("way", 881000985),  # Trotsky House (private fenced collapse hazard)
        ("relation", 13864528),  # Kilyos Kalesi (inside active military compound)
        ("way", 1070946690),  # Sait Halim Paşa Yalısı (private event venue)
        ("way", 347505178),  # Palais Yeniköy (private gated diplomatic/event mansion)
        ("way", 1532879912),  # Otto Doğa Okulu (private children's forest school)
        ("way", 444944498),  # Eski Tekel Fabrikası (private gated development parcel)
        ("node", 4651286997),  # Kuzguncuk Gazhanesi (closed/fenced parcel)
        ("node", 14061510581),  # Wapiyon Parti Evi (children's birthday party house)
        ("node", 2517658756),  # St. George's Anglikan Kilisesi (duplicate of way/1245464080)
        # Closed restoration museums & noisy/spam/duplicate OSM viewpoint pins (pre-freeze cleanup)
        ("way", 110234148),  # Türk Vakıf Hat Sanatları Müzesi (OSM opening_hours="closed")
        ("node", 11108374405),  # "Nice wiew" (typo/spam OSM viewpoint pin)
        ("node", 9906506917),  # "Plaj" / "Beach" (beach mistagged as viewpoint)
        ("node", 4318815490),  # "McPro Productions" (production company mistagged as viewpoint)
        ("node", 6439176686),  # "Dolphins" (unlabeled coastal pin)
        ("node", 1697574719),  # "Petek" (unlabeled viewpoint pin)
        ("node", 11008622106),  # "Best view point" (generic OSM pin)
        ("node", 11143992097),  # "Terrace" (generic unnamed terrace pin)
        ("node", 4367630391),  # "Özgüt Sokagi" (residential street mistagged as viewpoint)
        ("node", 5111212264),  # "Cesme" (street pin on Bezciler Sk)
        ("node", 5678948221),  # "City Viewpoint" (generic unlabeled pin)
        ("node", 3658718390),  # "View of the Bosphorus" (generic unlabeled pin)
        ("node", 6697339286),  # "Bosphorus view" (generic duplicate near Boğaz Manzarası)
        ("node", 7737183091),  # "Overlook over the East" (generic unlabeled pin)
        ("node", 9366981517),  # "Cami Manzarası" (generic unlabeled pin)
        ("node", 2278292048),  # "Best Point for Sea&Lake Sunset View" (generic pin)
        ("node", 9111940917),  # "Kınalı Ada Gözlem Noktası (m&h)" (personal initials spam)
        ("node", 14122364086),  # "Eyüp B Fotoğraf Noktası" (YouTube meme pin)
        ("node", 13078428751),  # "Günbatımı İzleme Noktası" (generic unlabeled pin)
        ("node", 8088572819),  # "Taht Istanbul" (private commercial photo studio)
        ("node", 13895841501),  # "Mavramoloz Kadir Gölü" (remote forest pond)
        ("node", 9071551524),  # "Madentepe Manzarası" (generic suburban pin)
        ("node", 10111241217),  # "ŞahinTepesi" (unverified remote Silivri pin)
        ("node", 10111248217),  # "RumeliTepesi" (unverified remote Silivri pin)
        ("node", 14178514705),  # "Kadıköy Sunset spot" (generic informal pin)
        ("node", 14321353491),  # "Moda Sunset spot" (generic informal pin)
        ("node", 10899255501),  # "Yeniköy Seyir Terası" (duplicate of node/10899255500)
        ("node", 6715538421),  # "Camlica Hill" (unlinked duplicate of relation/9948513)
        # Closed for restoration on millisaraylar.gov.tr/Lokasyon/16 (#176, 2026-12-22)
        ("node", 12248507560),  # Dolmabahçe Saat Müzesi (closed for restoration)
        # Çatalca audit: WWII concrete pillboxes, duplicate aqueducts, village busts (#193)
        ("way", 916323320),  # Korugan (Çakmak Line concrete bunker)
        ("way", 1108090946),  # Korugan (unlinked concrete bunker)
        ("way", 1108090947),  # Korugan (unlinked concrete bunker)
        ("way", 1108090949),  # Korugan (unlinked concrete bunker)
        ("way", 1108090950),  # Korugan (unlinked concrete bunker)
        ("way", 1108090951),  # Korugan (unlinked concrete bunker)
        ("way", 1389560157),  # Korugan (unlinked concrete bunker)
        ("way", 1389560158),  # Korugan (unlinked concrete bunker)
        ("way", 1389560159),  # Korugan (unlinked concrete bunker)
        ("way", 1389560160),  # Korugan (unlinked concrete bunker)
        ("way", 1389560161),  # Korugan (unlinked concrete bunker)
        ("way", 1389560162),  # Korugan (unlinked concrete bunker)
        ("way", 1389560163),  # Korugan (unlinked concrete bunker)
        ("way", 1389560164),  # Korugan (unlinked concrete bunker)
        ("way", 1389560165),  # Korugan (unlinked concrete bunker)
        ("way", 1389560166),  # Korugan (unlinked concrete bunker)
        ("way", 1389560167),  # Korugan (unlinked concrete bunker)
        ("way", 1389560168),  # Korugan (unlinked concrete bunker)
        ("way", 1389560169),  # Korugan (unlinked concrete bunker)
        ("way", 1389560170),  # Korugan (unlinked concrete bunker)
        ("way", 1389560171),  # Korugan (unlinked concrete bunker)
        ("way", 1389560172),  # Korugan (unlinked concrete bunker)
        ("way", 1389560173),  # Korugan (unlinked concrete bunker)
        ("way", 1389560174),  # Korugan (unlinked concrete bunker)
        ("way", 1389560175),  # Korugan (unlinked concrete bunker)
        ("way", 1389560176),  # Korugan (unlinked concrete bunker)
        ("way", 1389560177),  # Korugan (unlinked concrete bunker)
        ("way", 1389560178),  # Korugan (unlinked concrete bunker)
        ("way", 1389560179),  # Korugan (unlinked concrete bunker)
        ("way", 1389564307),  # Korugan (unlinked concrete bunker)
        ("node", 10139098103),  # Ballıgerme Su kemer (duplicate of way/487484995)
        ("way", 1108097141),  # Kurşunlugerme Su Kemeri (duplicate of way/240067842)
        ("node", 7107675458),  # Atatürk Anıtı (Binkılıç rural village monument)
        ("node", 6502392074),  # Atatürk Anıtı (Akören rural village monument)
        # Closed for ongoing restoration, target opening 2027 (Gazete Oksijen, 2026-09-23, #193)
        ("way", 473151877),  # Haydarpaşa Garı
    }
)

# Curated Istanbul landmarks missing from the raw Overpass tourism query (Issue #193, FR-01, FR-02).
# Coordinates and OSM element IDs verified via OpenStreetMap Nominatim on 2026-12-24.
# None of the four OSM elements carry `opening_hours` or `fee` tags, so both stay `None`.
_CURATED_PLACES: tuple[dict[str, Any], ...] = (
    {
        "osm_type": "way",
        "osm_id": 473151877,
        "name": "Haydarpaşa Garı",
        "name_en": "Haydarpaşa Railway Station",
        "lat": 40.9962166,
        "lon": 29.0192616,
        "category_code": "historic",
        "extra_categories": ["attraction"],
        "wikidata_id": "Q800973",
        "wikidata_sitelinks": 29,
        "osm_tag_completeness": 0.7143,
        "description": (
            "Historic Ottoman-era railway terminal on the Bosphorus waterfront in Kadıköy, Istanbul"
        ),
        "address": "Rasimpaşa, Kadıköy, İstanbul",
        "opening_hours_raw": None,
        "fee_raw": None,
    },
    {
        "osm_type": "way",
        "osm_id": 66320564,
        "name": "Moda Sahili",
        "name_en": "Moda Coast",
        "lat": 40.9801974,
        "lon": 29.0292162,
        "category_code": "park",
        "extra_categories": ["viewpoint", "attraction"],
        "wikidata_id": "Q2700998",
        "wikidata_sitelinks": 12,
        "osm_tag_completeness": 0.7143,
        "description": (
            "Waterfront coastal park and promenade along the Sea of Marmara"
            " in Moda, Kadıköy, Istanbul"
        ),
        "address": "Caferağa, Moda, Kadıköy, İstanbul",
        "opening_hours_raw": None,
        "fee_raw": None,
    },
    {
        "osm_type": "way",
        "osm_id": 236502542,
        "name": "Kadıköy Çarşısı",
        "name_en": "Kadıköy Market",
        "lat": 40.9901007,
        "lon": 29.0233545,
        "category_code": "market",
        "extra_categories": ["attraction"],
        "wikidata_id": None,
        "wikidata_sitelinks": None,
        "osm_tag_completeness": 0.7143,
        "description": (
            "Historic pedestrian market quarter with food stalls, bakeries, and shops"
            " in central Kadıköy, Istanbul"
        ),
        "address": "Caferağa, Kadıköy, İstanbul",
        "opening_hours_raw": None,
        "fee_raw": None,
    },
    {
        "osm_type": "way",
        "osm_id": 549560880,
        "name": "Bağdat Caddesi",
        "name_en": "Bağdat Avenue",
        "lat": 40.9612496,
        "lon": 29.0786459,
        "category_code": "attraction",
        "extra_categories": [],
        "wikidata_id": "Q2873544",
        "wikidata_sitelinks": 14,
        "osm_tag_completeness": 0.7143,
        "description": (
            "Tree-lined shopping and promenade boulevard stretching along"
            " Istanbul's Anatolian coast in Kadıköy"
        ),
        "address": "Caddebostan, Kadıköy, İstanbul",
        "opening_hours_raw": None,
        "fee_raw": None,
    },
)

DEFAULT_RAW_PLACES_PATH = Path(__file__).resolve().parents[1] / "raw" / "collected_places.json"
DEFAULT_VERIFIED_PLACES_PATH = (
    Path(__file__).resolve().parents[1] / "manual" / "verified_places.json"
)

_ISTANBUL_BOUNDARY_PATH = Path(__file__).resolve().parent / "istanbul_boundary.json"
_ISTANBUL_POLYGON: list[tuple[float, float]] | None = None


def point_in_polygon(x: float, y: float, poly: Sequence[tuple[float, float]]) -> bool:
    """Ray-casting algorithm to test if point (x, y) is inside polygon."""
    n = len(poly)
    inside = False
    p1x, p1y = poly[0]
    for i in range(n + 1):
        p2x, p2y = poly[i % n]
        if y > min(p1y, p2y) and y <= max(p1y, p2y) and x <= max(p1x, p2x):
            if p1y != p2y:
                xints = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
            if p1x == p2x or x <= xints:
                inside = not inside
        p1x, p1y = p2x, p2y
    return inside


def _get_istanbul_polygon(
    boundary_path: Path = _ISTANBUL_BOUNDARY_PATH,
) -> list[tuple[float, float]]:
    """Load and cache the Istanbul province outer ring polygon from GeoJSON.

    Raises `FileNotFoundError` or `ValueError` if the boundary file is missing or invalid
    so out-of-province places can never silently pass via bounding-box fallback.
    """
    global _ISTANBUL_POLYGON
    if boundary_path == _ISTANBUL_BOUNDARY_PATH and _ISTANBUL_POLYGON is not None:
        return _ISTANBUL_POLYGON
    if not boundary_path.is_file():
        raise FileNotFoundError(f"Istanbul boundary file not found: {boundary_path}")
    with open(boundary_path, encoding="utf-8") as f:
        geom = json.load(f)
    coords = geom.get("coordinates", [[]])[0]
    if not coords:
        raise ValueError(f"Istanbul boundary polygon has no coordinates: {boundary_path}")
    polygon = [(float(pt[0]), float(pt[1])) for pt in coords]
    if boundary_path == _ISTANBUL_BOUNDARY_PATH:
        _ISTANBUL_POLYGON = polygon
    return polygon


def is_within_istanbul_province(
    lon: float,
    lat: float,
    *,
    boundary_path: Path = _ISTANBUL_BOUNDARY_PATH,
) -> bool:
    """Check if `(lon, lat)` is within the Istanbul province boundary polygon (FR-01)."""
    if not ISTANBUL_BBOX.contains(lat, lon):
        return False
    poly = _get_istanbul_polygon(boundary_path)
    return point_in_polygon(lon, lat, poly)


def should_keep_place(place: dict[str, Any]) -> bool:
    """Filter out noisy or unwanted places (Implements T-01, WBS-1.2, FR-01).

    Drops neighborhood street markets (`amenity=marketplace`) lacking a Wikidata ID,
    records with empty names, or coordinates outside the Istanbul province boundary.
    """
    name = normalize_text(place.get("name"), max_length=200)
    if not name:
        return False

    lat = place.get("lat")
    lon = place.get("lon")
    if (
        not isinstance(lat, (int, float))
        or not isinstance(lon, (int, float))
        or not is_within_istanbul_province(float(lon), float(lat))
    ):
        return False

    category = place.get("category_code")
    wikidata_id = place.get("wikidata_id")
    raw_tags = place.get("raw_tags") or {}

    # Drop amenity=marketplace lacking a Wikidata ID (neighborhood street/livestock markets)
    return not (
        category == "market" and not wikidata_id and raw_tags.get("amenity") == "marketplace"
    )


def normalize_text(text: str | None, max_length: int | None = None) -> str | None:
    """Strip text, convert empty strings to None, and cap length (DatabaseSchema.md §2)."""
    if not text or not isinstance(text, str):
        return None
    cleaned = text.strip()
    if not cleaned:
        return None
    if max_length is not None:
        return cleaned[:max_length]
    return cleaned


def normalize_address(address: str | None, max_length: int = 200) -> str | None:
    """Normalize and cap address length to comply with DatabaseSchema.md <= 200."""
    return normalize_text(address, max_length=max_length)


def normalize_url(url: str | None, max_length: int = 2000) -> str | None:
    """Ensure URLs use http(s):// and do not exceed max_length (DatabaseSchema.md §3.1 Rule 4)."""
    if not url or not isinstance(url, str):
        return None
    candidate = url.strip()
    if not candidate or " " in candidate:
        return None
    lower = candidate.lower()
    if lower.startswith(_FORBIDDEN_SCHEMES):
        return None
    if not lower.startswith(("http://", "https://")):
        if "://" in lower:
            return None
        candidate = f"https://{candidate}"
    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    if len(candidate) > max_length:
        return None
    return candidate


def compute_popularity_score(
    sitelinks: int | None,
    osm_tag_completeness: float = 0.0,
    max_sitelinks: int = 150,
) -> float:
    """Calculate normalized popularity_score in [0.0, 1.0] (Implements T-01, WBS-1.2)."""
    sl = sitelinks if (sitelinks is not None and sitelinks > 0) else 0
    # Log-scaled sitelinks so major landmarks scale smoothly
    sitelink_score = math.log1p(sl) / math.log1p(max_sitelinks)
    sitelink_score = min(max(sitelink_score, 0.0), 1.0)

    otc = min(max(osm_tag_completeness, 0.0), 1.0)

    # 85% Wikidata popularity weight, 15% OSM tag completeness
    score = (0.85 * sitelink_score) + (0.15 * otc)
    return round(min(max(score, 0.0), 1.0), 4)


def parse_time_to_minutes(time_str: str) -> int:
    """Parse 'HH:MM' or 'HH.MM' string to minutes after midnight."""
    parts = re.split(r"[:.]", time_str.strip())
    hours = int(parts[0])
    mins = int(parts[1]) if len(parts) > 1 else 0
    return hours * 60 + mins


def expand_days_range(days_str: str) -> list[int]:
    """Parse day ranges like 'Mo-Su', 'Tu, Th, Fr', 'Sa-Su' into weekday integers (0=Monday)."""
    days_str = days_str.strip().lower()
    if days_str in ("mo-su", "daily"):
        return list(range(7))

    result: set[int] = set()
    parts = [p.strip() for p in days_str.split(",") if p.strip()]
    for part in parts:
        if part == "ph":
            # OSM public-holiday selector (`PH`): schema stores Mon-Sun weekdays only
            continue
        if "-" in part:
            start_str, end_str = part.split("-", 1)
            start_day = DAY_MAP.get(start_str.strip()[:2])
            end_day = DAY_MAP.get(end_str.strip()[:2])
            if start_day is None or end_day is None:
                return []
            if start_day <= end_day:
                result.update(range(start_day, end_day + 1))
            else:  # e.g. Fr-Mo wraps around
                result.update(range(start_day, 7))
                result.update(range(0, end_day + 1))
        else:
            day = DAY_MAP.get(part[:2])
            if day is None:
                return []
            result.add(day)

    return sorted(result)


def parse_opening_hours_to_intervals(raw_hours: str | None) -> list[dict[str, Any]]:
    """Parse OSM opening_hours syntax into non-overlapping weekday/minute intervals.

    Implements T-01 (WBS-1.2) and R-07 mitigation.
    Guarantees compliance with PlaceOpeningHours check constraints and
    `ex_place_opening_hours_overlap` (no overlapping intervals on the same weekday).
    """
    if not raw_hours or not isinstance(raw_hours, str):
        return []

    text_clean = raw_hours.strip()
    if not text_clean or text_clean.lower() in ("closed", "off"):
        return []

    if text_clean == "24/7":
        return [
            {
                "weekday": day,
                "opens_minute": 0,
                "closes_minute": 1440,
                "last_entry_minute": None,
                "valid_from": None,
                "valid_to": None,
            }
            for day in range(7)
        ]

    # Normalize comma-separated day-override rules like 'Tu-Su 10:00-19:00, Su 12:00-18:00'
    normalized = re.sub(r"(\d)\s*,\s*([A-Za-z])", r"\1; \2", text_clean)
    rule_sections = [s.strip() for s in normalized.split(";") if s.strip()]

    off_re = re.compile(r"^([A-Za-z,\-\s]+?)\s+(?:off|closed)$", re.IGNORECASE)
    times_re = re.compile(
        r"^(?:([A-Za-z,\-\s]+?)\s+)?"
        r"(\d{1,2}[:.]\d{2}\s*-\s*\d{1,2}[:.]\d{2}"
        r"(?:\s*,\s*\d{1,2}[:.]\d{2}\s*-\s*\d{1,2}[:.]\d{2})*)$"
    )
    single_time_re = re.compile(r"(\d{1,2}[:.]\d{2})\s*-\s*(\d{1,2}[:.]\d{2})")

    by_day: dict[int, list[tuple[int, int]]] = {}

    for section in rule_sections:
        m_off = off_re.match(section)
        if m_off:
            off_tokens = [tok.strip().lower() for tok in m_off.group(1).split(",") if tok.strip()]
            if off_tokens and all(tok == "ph" for tok in off_tokens):
                continue
            off_days = expand_days_range(m_off.group(1))
            if not off_days:
                return []
            for d in off_days:
                by_day.pop(d, None)
            continue

        m = times_re.match(section)
        if not m:
            return []
        days_part, times_part = m.groups()
        days = expand_days_range(days_part) if days_part else list(range(7))
        if not days:
            return []

        day_intervals: list[tuple[int, int]] = []
        for tm in single_time_re.finditer(times_part):
            opens = parse_time_to_minutes(tm.group(1))
            closes = parse_time_to_minutes(tm.group(2))
            if closes <= opens:
                closes += 1440
            if not (0 <= opens < 1440 and opens < closes <= 2880):
                return []
            day_intervals.append((opens, closes))

        # Sort and merge any overlapping intervals within the same rule section
        day_intervals.sort()
        merged: list[tuple[int, int]] = []
        for o, c in day_intervals:
            if merged and o < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], c))
            else:
                merged.append((o, c))

        for day in days:
            by_day[day] = list(merged)

    intervals: list[dict[str, Any]] = []
    for day in sorted(by_day):
        for opens, closes in by_day[day]:
            intervals.append(
                {
                    "weekday": day,
                    "opens_minute": opens,
                    "closes_minute": closes,
                    "last_entry_minute": None,
                    "valid_from": None,
                    "valid_to": None,
                }
            )

    return intervals


def parse_fee_raw(
    raw_fee: str | None,
    category_code: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Determine `(fee_status, fees)` according to DatabaseSchema.md v1.2 §3.1."""
    defaults = CATEGORY_DEFAULTS.get(category_code, {})

    if raw_fee and isinstance(raw_fee, str) and raw_fee.strip():
        cleaned = raw_fee.strip()
        if cleaned.lower() in ("no", "0", "free", "false"):
            return (
                "osm",
                [{"visitor_type": "standard", "amount": 0.0, "currency": "TRY"}],
            )
        m = _FEE_NUMERIC_RE.match(cleaned)
        if m:
            amount = round(float(m.group(1).replace(",", ".")), 2)
            curr_raw = (m.group(2) or "TRY").upper()
            currency = "EUR" if curr_raw in ("EUR", "€") else "TRY"
            return (
                "osm",
                [{"visitor_type": "standard", "amount": amount, "currency": currency}],
            )
        # e.g. fee_raw == 'yes' (OSM reports a fee exists, but amount is unknown)
        return ("unknown", [])

    # No OSM fee tag: fall back to category default_fee_try (DatabaseSchema.md §3.1)
    if defaults.get("default_fee_try") is not None:
        return ("default", [])

    return ("unknown", [])


def resolve_duplicate_wikidata_places(places: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate places that share the same wikidata_id.

    Implements DatabaseSchema.md §3.1 (`uq_places_wikidata_active`).
    Keeps the canonical place (preferring polygon relation/way over point node) active,
    merges missing metadata and secondary categories from duplicates into the canonical
    place, and sets `is_active = False` on duplicates.
    """
    by_qid: dict[str, list[dict[str, Any]]] = {}
    for p in places:
        qid = p.get("wikidata_id")
        if qid:
            by_qid.setdefault(qid, []).append(p)
        else:
            p["is_active"] = True

    for _qid, group in by_qid.items():
        if len(group) == 1:
            group[0]["is_active"] = True
            continue

        # Multiple OSM elements share this QID: rank by type (relation > way > node)
        type_rank = {"relation": 3, "way": 2, "node": 1}
        sorted_group = sorted(
            group,
            key=lambda x: (
                type_rank.get(x.get("osm_type", ""), 0),
                x.get("wikidata_sitelinks") or 0,
                x.get("osm_tag_completeness") or 0.0,
            ),
            reverse=True,
        )

        canonical = sorted_group[0]
        canonical["is_active"] = True

        # Collect secondary categories and fill missing metadata from duplicates
        merged_extras = set(canonical.get("extra_categories") or [])
        main_cat = canonical.get("category_code")

        for dup in sorted_group[1:]:
            dup["is_active"] = False
            dup_cat = dup.get("category_code")
            if dup_cat and dup_cat != main_cat and dup_cat in CATEGORY_DEFAULTS:
                merged_extras.add(dup_cat)
            for ec in dup.get("extra_categories") or []:
                if ec != main_cat and ec in CATEGORY_DEFAULTS:
                    merged_extras.add(ec)

            for field in (
                "opening_hours_raw",
                "fee_raw",
                "website",
                "address",
                "description",
                "name_en",
                "wikidata_sitelinks",
            ):
                if not canonical.get(field) and dup.get(field):
                    canonical[field] = dup[field]

        canonical["extra_categories"] = sorted(merged_extras)

    return places


def clean_places_dataset(
    raw_places: list[dict[str, Any]],
    *,
    include_curated: bool = False,
) -> list[dict[str, Any]]:
    """Clean, filter, deduplicate, normalize, and enrich the raw places collection.

    Implements T-01 (WBS-1.2, D-01).
    """
    source_places = list(raw_places)
    if include_curated:
        existing_keys = {
            (str(r.get("osm_type", "")), int(r.get("osm_id", 0))) for r in source_places
        }
        for curated in _CURATED_PLACES:
            curated_key = (str(curated["osm_type"]), int(curated["osm_id"]))
            if curated_key not in existing_keys:
                source_places.append(dict(curated))

    # Deep-copy dicts so caller input is not mutated in-place unexpectedly
    filtered: list[dict[str, Any]] = []
    for raw in source_places:
        if not should_keep_place(raw):
            continue
        rec = dict(raw)
        key = (str(rec.get("osm_type", "")), int(rec.get("osm_id", 0)))
        if key in _WIKIDATA_OVERRIDES:
            rec.update(_WIKIDATA_OVERRIDES[key])
        if key in _CATEGORY_OVERRIDES:
            override = _CATEGORY_OVERRIDES[key]
            rec["category_code"] = override["category_code"]
            rec["extra_categories"] = list(override.get("extra_categories", []))
        filtered.append(rec)

    # 1. Deduplicate shared Wikidata Q-IDs first so canonical records inherit missing tags
    deduped = resolve_duplicate_wikidata_places(filtered)

    # Compute max sitelinks for relative normalization
    max_sl = max((p.get("wikidata_sitelinks") or 0 for p in deduped), default=100)
    max_sl = max(max_sl, 50)

    for p in deduped:
        osm_key = (str(p.get("osm_type", "")), int(p.get("osm_id", 0)))
        if osm_key in _DEACTIVATED_OVERRIDES:
            p["is_active"] = False
        # 2. Text & URL normalization (DatabaseSchema.md §2 & §3.1 Rule 4)
        p["name"] = normalize_text(p.get("name"), max_length=200) or "Unnamed"
        p["name_en"] = normalize_text(p.get("name_en"), max_length=200)
        p["description"] = normalize_text(p.get("description"), max_length=1000)
        p["address"] = normalize_address(p.get("address"), max_length=200)
        p["website"] = normalize_url(p.get("website"))
        p["opening_hours_raw"] = normalize_text(p.get("opening_hours_raw"))
        if not p["opening_hours_raw"] and osm_key in _OPENING_HOURS_OVERRIDES:
            p["opening_hours_raw"] = _OPENING_HOURS_OVERRIDES[osm_key]
        p["hours_source_url"] = normalize_url(p.get("hours_source_url"))

        cat = p.get("category_code", "")
        raw_extras = list(p.get("extra_categories") or [])
        if osm_key in _EXTRA_CATEGORY_OVERRIDES:
            raw_extras.extend(_EXTRA_CATEGORY_OVERRIDES[osm_key])
        p["extra_categories"] = sorted(
            {ec for ec in raw_extras if ec in CATEGORY_DEFAULTS and ec != cat}
        )

        # 3. Popularity score calculation
        p["popularity_score"] = compute_popularity_score(
            sitelinks=p.get("wikidata_sitelinks"),
            osm_tag_completeness=p.get("osm_tag_completeness") or 0.0,
            max_sitelinks=max_sl,
        )

        # 4. Hours and hours_status (DatabaseSchema.md §3.1)
        raw_hours = p.get("opening_hours_raw")
        defaults = CATEGORY_DEFAULTS.get(cat, {})

        if raw_hours:
            intervals = parse_opening_hours_to_intervals(raw_hours)
            if intervals:
                p["hours_status"] = "osm"
                p["opening_hours_intervals"] = intervals
            else:
                p["hours_status"] = "unknown"
                p["opening_hours_intervals"] = []
        elif defaults.get("default_opening_hours"):
            p["hours_status"] = "default"
            p["opening_hours_intervals"] = parse_opening_hours_to_intervals(
                defaults["default_opening_hours"]
            )
        else:
            p["hours_status"] = "unknown"
            p["opening_hours_intervals"] = []

        # 5. Fees and fee_status (DatabaseSchema.md §3.1, Issue #40, CR-14 #195)
        raw_tags = p.get("raw_tags") or {}
        if not p.get("fee_raw") and osm_key in _PAID_FEE_OVERRIDES:
            fee_status, fees = "unknown", []
        else:
            fee_status, fees = parse_fee_raw(p.get("fee_raw"), cat)
            if (
                fee_status == "unknown"
                and not p.get("fee_raw")
                and (
                    raw_tags.get("historic") in _GATELESS_HISTORIC_TAGS
                    or osm_key in _GATELESS_MONUMENT_OVERRIDES
                )
            ):
                fee_status = "default"
        p["fee_status"] = fee_status
        p["fees"] = fees

        # Omit raw_tags from cleaned output to keep file/diff size small and avoid PII (phone/email)
        p.pop("raw_tags", None)

    return deduped


def rank_top_places(
    places: Sequence[dict[str, Any]],
    *,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return the top active places ranked by popularity_score (Implements FR-03, WBS-1.3)."""
    active = [p for p in places if p.get("is_active") is True]
    return sorted(
        active,
        key=lambda p: (
            -float(p.get("popularity_score") or 0.0),
            -int(p.get("wikidata_sitelinks") or 0),
            -float(p.get("osm_tag_completeness") or 0.0),
            str(p.get("osm_type", "")),
            int(p.get("osm_id", 0)),
        ),
    )[:limit]


def apply_verified_and_museum_data(
    places: list[dict[str, Any]],
    verified_places: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Overlay verified Top-100 hours/fees and ensure museum visitor fees (FR-03, FR-05, WBS-1.3).

    Enforces @SC-06 and DatabaseSchema.md §3.1 invariants:
    - Verified hours require a valid `http(s)://` `hours_source_url` (never Google Places, NFR-30),
      an ISO `hours_checked_at` date, and non-empty intervals.
    - No fee marked `synthetic` or `unknown` may be marked `verified`; synthetic fees never carry
      a `source_url` or `checked_at` (`FR-03`, `FR-05`).
    - Every active place whose main or extra category is `museum` receives both `foreign` and
      `citizen` fee rows, marked `synthetic` when unpublished (`FR-05`, Customer Meeting 1 R3).
    """
    for p in places:
        osm_key_str = f"{p['osm_type']}/{int(p['osm_id'])}"
        is_museum = p.get("category_code") == "museum" or "museum" in (
            p.get("extra_categories") or []
        )
        entry = verified_places.get(osm_key_str)
        if entry is not None:
            visit_minutes_raw = entry.get("visit_minutes")
            if visit_minutes_raw is not None:
                if isinstance(visit_minutes_raw, bool) or not isinstance(visit_minutes_raw, int):
                    raise ValueError(f"Invalid visit_minutes on {osm_key_str}")
                if visit_minutes_raw <= 0 or visit_minutes_raw > 32767:
                    raise ValueError(f"visit_minutes must be in 1..32767 on {osm_key_str}")
                p["visit_minutes"] = visit_minutes_raw

            has_hours_override = any(
                entry.get(field) is not None
                for field in ("opening_hours", "hours_source_url", "hours_checked_at")
            )
            if has_hours_override:
                hours_url = normalize_url(entry.get("hours_source_url"))
                if not hours_url or "google." in hours_url.lower():
                    raise ValueError(f"Invalid or forbidden hours_source_url on {osm_key_str}")
                hours_date = str(entry.get("hours_checked_at") or "").strip()
                date.fromisoformat(hours_date)

                hours_expr = str(entry.get("opening_hours") or "").strip()
                intervals = parse_opening_hours_to_intervals(hours_expr)
                if not intervals:
                    raise ValueError(
                        f"Verified opening_hours produced no intervals on {osm_key_str}"
                    )

                le_fixed = entry.get("last_entry_minute")
                le_offset = entry.get("last_entry_offset_minutes")
                for iv in intervals:
                    if le_fixed is not None:
                        iv["last_entry_minute"] = int(le_fixed)
                    elif le_offset is not None:
                        iv["last_entry_minute"] = int(iv["closes_minute"]) - int(le_offset)
                    le_val = iv.get("last_entry_minute")
                    if le_val is not None and not (
                        iv["opens_minute"] <= le_val < iv["closes_minute"]
                    ):
                        raise ValueError(f"Invalid last_entry_minute on {osm_key_str}")

                p["opening_hours_raw"] = hours_expr
                p["hours_status"] = "verified"
                p["hours_source_url"] = hours_url
                p["hours_checked_at"] = hours_date
                p["opening_hours_intervals"] = intervals

            fee_status_raw = entry.get("fee_status")
            if fee_status_raw is not None:
                fee_status = str(fee_status_raw)
                raw_fees = list(entry.get("fees") or [])
                if fee_status not in ("verified", "synthetic", "unknown", "default"):
                    raise ValueError(f"Invalid verified fee_status '{fee_status}' on {osm_key_str}")
                if fee_status == "synthetic" and not is_museum:
                    raise ValueError(
                        f"Synthetic fee_status on non-museum {osm_key_str} (FR-03, FR-05)"
                    )

                normalized_fees: list[dict[str, Any]] = []
                for rf in raw_fees:
                    is_syn = bool(rf.get("is_synthetic", False))
                    f_url = normalize_url(rf.get("source_url"))
                    f_date = rf.get("checked_at")
                    if is_syn:
                        if not is_museum:
                            raise ValueError(f"Synthetic fee on non-museum {osm_key_str} (FR-05)")
                        if float(rf["amount"]) <= 0:
                            raise ValueError(f"Synthetic fee on {osm_key_str} must be positive")
                        if fee_status == "verified" or f_url is not None or f_date is not None:
                            raise ValueError(
                                f"Synthetic fee on {osm_key_str} cannot be verified or sourced"
                            )
                    else:
                        if not f_url or "google." in f_url.lower() or not f_date:
                            raise ValueError(
                                f"Non-synthetic fee on {osm_key_str} requires source+date"
                            )
                        date.fromisoformat(str(f_date))
                    normalized_fees.append(
                        {
                            "visitor_type": str(rf["visitor_type"]),
                            "amount": float(rf["amount"]),
                            "currency": str(rf.get("currency", "TRY")),
                            "is_synthetic": is_syn,
                            "source_url": f_url if not is_syn else None,
                            "checked_at": str(f_date) if (not is_syn and f_date) else None,
                        }
                    )

                if fee_status == "verified" and not normalized_fees:
                    raise ValueError(f"Verified fee_status on {osm_key_str} requires fee rows")
                if fee_status in ("unknown", "default") and normalized_fees:
                    raise ValueError(
                        f"{fee_status} fee_status on {osm_key_str} cannot have fee rows"
                    )
                if fee_status == "synthetic" and not any(
                    f["is_synthetic"] for f in normalized_fees
                ):
                    raise ValueError(
                        f"Synthetic fee_status on {osm_key_str} requires synthetic rows"
                    )

                p["fee_status"] = fee_status
                p["fees"] = normalized_fees

        # FR-05: Every active museum (main or extra category) must have foreign and citizen fees
        if p.get("is_active") is True and is_museum:
            existing_sourced = {
                f["visitor_type"]: f
                for f in (p.get("fees") or [])
                if not f.get("is_synthetic") and f.get("source_url") and f.get("checked_at")
            }
            existing_syn = {
                f["visitor_type"]: f for f in (p.get("fees") or []) if f.get("is_synthetic")
            }
            by_vtype = {**existing_syn, **existing_sourced}

            if "foreign" not in by_vtype or "citizen" not in by_vtype:
                name_lower = str(p.get("name") or "").lower()
                if any(k in name_lower for k in ("saray", "kasr", "köşk", "harem", "selamlık")):
                    default_foreign, default_citizen = 300.0, 120.0
                else:
                    default_foreign, default_citizen = 250.0, 100.0

                if "foreign" not in by_vtype:
                    by_vtype["foreign"] = {
                        "visitor_type": "foreign",
                        "amount": default_foreign,
                        "currency": "TRY",
                        "is_synthetic": True,
                        "source_url": None,
                        "checked_at": None,
                    }
                if "citizen" not in by_vtype:
                    by_vtype["citizen"] = {
                        "visitor_type": "citizen",
                        "amount": default_citizen,
                        "currency": "TRY",
                        "is_synthetic": True,
                        "source_url": None,
                        "checked_at": None,
                    }

            museum_fees = [by_vtype["foreign"], by_vtype["citizen"]]
            p["fees"] = museum_fees
            p["fee_status"] = (
                "synthetic" if any(f["is_synthetic"] for f in museum_fees) else "verified"
            )

    return places


def run_clean_pipeline(
    input_path: Path = Path("data/raw/collected_places.json"),
    output_path: Path = Path("data/processed/cleaned_places.json"),
    *,
    verified_path: Path | None = DEFAULT_VERIFIED_PLACES_PATH,
    include_curated: bool | None = None,
) -> list[dict[str, Any]]:
    """Read raw places JSON, clean, apply verified Top-100 & museum fees, and write output."""
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    with open(input_path, encoding="utf-8") as f:
        raw_data = json.load(f)

    use_curated = (
        input_path.resolve() == DEFAULT_RAW_PLACES_PATH.resolve()
        if include_curated is None
        else include_curated
    )
    existing_keys = {(str(r.get("osm_type", "")), int(r.get("osm_id", 0))) for r in raw_data}
    added_curated = (
        sum(
            1
            for curated in _CURATED_PLACES
            if (str(curated["osm_type"]), int(curated["osm_id"])) not in existing_keys
        )
        if use_curated
        else 0
    )
    logger.info("Cleaning %d raw places from %s", len(raw_data), input_path)
    cleaned = clean_places_dataset(raw_data, include_curated=use_curated)

    if verified_path is not None and verified_path.is_file():
        verified_payload = json.loads(verified_path.read_text(encoding="utf-8"))
        verified_map = (
            verified_payload.get("places", verified_payload)
            if isinstance(verified_payload, Mapping)
            else {}
        )
        apply_verified_and_museum_data(cleaned, verified_map)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, ensure_ascii=False, indent=2)

    logger.info(
        "Successfully wrote %d cleaned places to %s (dropped %d noisy places)",
        len(cleaned),
        output_path,
        len(raw_data) + added_curated - len(cleaned),
    )
    return cleaned


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    run_clean_pipeline()
