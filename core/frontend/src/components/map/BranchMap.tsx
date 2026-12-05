import type { GeoJSONSource, Map as MapLibreMap, Marker } from 'maplibre-gl'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useMeta } from '../../features/meta/useMeta'

export interface MapPoint {
  id: number
  lat: number
  lng: number
  label: string
  popup?: string
  inactive?: boolean
  /** Belgi rangi (masalan holat bo'yicha); berilmasa brend rangi */
  color?: string
}

const DEFAULT_TILES = ['https://tile.openstreetmap.org/{z}/{x}/{y}.png']
// Sputnik qatlami: ofis binosi va hovlisini ko'rib, nuqtani aniq qo'yish uchun
const SATELLITE_TILES = ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}']
const TASHKENT: [number, number] = [69.2797, 41.3111]

/**
 * Uslub tayyor bo'lgach `fn` ni chaqiradi. `isStyleLoaded()` plitkalar yuklanayotganda ham false qaytaradi,
 * bir martalik `load` esa allaqachon o'tgan bo'lishi mumkin: shuning uchun asosiy qatlam bor-yo'qligiga qaraymiz.
 */
function whenStyle(m: MapLibreMap, fn: () => void) {
  if (m.getLayer('base')) fn()
  else m.once('styledata', () => whenStyle(m, fn))
}

/** Radius doirasi (metr) uchun GeoJSON ko'pburchak */
function circle(lat: number, lng: number, radiusM: number, n = 64) {
  const dLat = radiusM / 111_320
  const dLng = radiusM / (111_320 * Math.cos((lat * Math.PI) / 180))
  const ring = Array.from({ length: n + 1 }, (_, i) => {
    const a = (i / n) * 2 * Math.PI
    return [lng + dLng * Math.cos(a), lat + dLat * Math.sin(a)]
  })
  return { type: 'Feature' as const, properties: {}, geometry: { type: 'Polygon' as const, coordinates: [ring] } }
}

/**
 * MapLibre xaritasi (lazy yuklanadi). `points` - belgilar; `onPick` berilsa xaritani bosib nuqta tanlanadi;
 * `picked` - tanlangan nuqta (surish mumkin). Tile manbasi mijoz sozlamasidan (`settings.map.tiles`).
 */
export function BranchMap({
  points = [],
  picked,
  onPick,
  onSelect,
  path,
  fit = true,
  height = 420,
  radius,
  pickZoom = 15,
  satelliteToggle = false,
  defaultSatellite = false,
}: {
  /** Tanlangan nuqta atrofida geozona doirasi (metr) */
  radius?: number | null
  /** Nuqta tanlanganda shu zoomgacha yaqinlashadi (ofisni ko'rish uchun 18) */
  pickZoom?: number
  /** Xarita / Sputnik almashtirgichi */
  defaultSatellite?: boolean
  satelliteToggle?: boolean
  points?: MapPoint[]
  picked?: { lat: number; lng: number } | null
  onPick?: (p: { lat: number; lng: number }) => void
  /** Belgi bosilganda (id bilan) */
  onSelect?: (id: number) => void
  /** Chiziq (masalan reys treki) */
  path?: { lat: number; lng: number }[]
  /** Belgilar o'zgarganda xaritani ularga moslash (jonli xaritada o'chiriladi) */
  fit?: boolean
  height?: number
}) {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const markers = useRef<Marker[]>([])
  const pickMarker = useRef<Marker | null>(null)
  const lib = useRef<typeof import('maplibre-gl') | null>(null)
  const [ready, setReady] = useState(false)
  const { t } = useTranslation()
  const [satellite, setSatellite] = useState(defaultSatellite)
  const onPickRef = useRef(onPick)
  const onSelectRef = useRef(onSelect)
  const { data: meta } = useMeta()
  const tiles = meta?.map?.tiles ?? DEFAULT_TILES
  const attribution = meta?.map?.attribution ?? '© OpenStreetMap contributors'

  useEffect(() => {
    onPickRef.current = onPick
    onSelectRef.current = onSelect
  })

  // Xaritani yaratish (bir marta)
  useEffect(() => {
    let cancelled = false
    void (async () => {
      const ml = await import('maplibre-gl')
      await import('maplibre-gl/dist/maplibre-gl.css')
      if (cancelled || !el.current) return
      lib.current = ml
      const m = new ml.Map({
        container: el.current,
        style: {
          version: 8,
          sources: {
            base: { type: 'raster', tiles, tileSize: 256, attribution },
            ...(satelliteToggle ? { sat: { type: 'raster' as const, tiles: SATELLITE_TILES, tileSize: 256, maxzoom: 19, attribution: 'Imagery © Esri' } } : {}),
          },
          layers: [{ id: 'base', type: 'raster', source: 'base' }, ...(satelliteToggle ? [{ id: 'sat', type: 'raster' as const, source: 'sat', layout: { visibility: 'none' as const } }] : [])],
        },
        maxZoom: 19,
        center: TASHKENT,
        zoom: 10,
        attributionControl: { compact: true },
      })
      m.addControl(new ml.NavigationControl({ showCompass: false }), 'top-right')
      m.on('click', (e) => onPickRef.current?.({ lat: e.lngLat.lat, lng: e.lngLat.lng }))
      map.current = m
      setReady(true)
    })()
    return () => {
      cancelled = true
      map.current?.remove()
      map.current = null
      setReady(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Belgilar
  useEffect(() => {
    const draw = () => {
      const m = map.current
      const ml = lib.current
      if (!m || !ml) return
      markers.current.forEach((x) => x.remove())
      markers.current = points.map((p) => {
        const node = document.createElement('div')
        node.className = 'size-3.5 rounded-full border-2 border-white shadow'
        node.style.background = p.color ?? (p.inactive ? '#9ca3af' : 'var(--primary)')
        node.title = p.label
        node.style.cursor = onSelectRef.current ? 'pointer' : ''
        node.addEventListener('click', (ev) => {
          if (onSelectRef.current) {
            ev.stopPropagation()
            onSelectRef.current(p.id)
          }
        })
        const marker = new ml.Marker({ element: node }).setLngLat([p.lng, p.lat])
        if (p.popup) marker.setPopup(new ml.Popup({ offset: 12 }).setText(p.popup))
        return marker.addTo(m)
      })
      if (points.length && !picked && fit) {
        const b = new ml.LngLatBounds()
        points.forEach((p) => b.extend([p.lng, p.lat]))
        m.fitBounds(b, { padding: 48, maxZoom: 14, duration: 0 })
      }
    }
    draw()
  }, [points, picked, ready, fit])

  // Chiziq
  useEffect(() => {
    const m = map.current
    if (!m) return
    const apply = () => {
      const data = { type: 'Feature' as const, properties: {}, geometry: { type: 'LineString' as const, coordinates: (path ?? []).map((p) => [p.lng, p.lat]) } }
      const src = m.getSource('path') as GeoJSONSource | undefined
      if (src) src.setData(data)
      else {
        m.addSource('path', { type: 'geojson', data })
        m.addLayer({ id: 'path', type: 'line', source: 'path', paint: { 'line-color': '#2563eb', 'line-width': 4 } })
      }
      if (path && path.length > 1 && lib.current) {
        const b = new lib.current.LngLatBounds()
        path.forEach((p) => b.extend([p.lng, p.lat]))
        m.fitBounds(b, { padding: 48, maxZoom: 16, duration: 0 })
      }
    }
    whenStyle(m, apply)
  }, [path, ready])

  // Tanlangan nuqta
  useEffect(() => {
    const place = () => {
      const m = map.current
      const ml = lib.current
      if (!m || !ml) return
      pickMarker.current?.remove()
      pickMarker.current = null
      if (picked) {
        pickMarker.current = new ml.Marker({ color: '#e11d48', draggable: !!onPickRef.current })
          .setLngLat([picked.lng, picked.lat])
          .addTo(m)
        pickMarker.current.on('dragend', () => {
          const ll = pickMarker.current?.getLngLat()
          if (ll) onPickRef.current?.({ lat: ll.lat, lng: ll.lng })
        })
        m.easeTo({ center: [picked.lng, picked.lat], zoom: Math.max(m.getZoom(), pickZoom), duration: 300 })
      }
    }
    place()
  }, [picked, ready, pickZoom])

  // Geozona doirasi
  useEffect(() => {
    const m = map.current
    if (!m) return
    const apply = () => {
      const empty = { type: 'FeatureCollection' as const, features: [] }
      const data = picked && radius && radius > 0 ? circle(picked.lat, picked.lng, radius) : empty
      const src = m.getSource('zone') as GeoJSONSource | undefined
      if (src) src.setData(data)
      else {
        m.addSource('zone', { type: 'geojson', data })
        m.addLayer({ id: 'zone-fill', type: 'fill', source: 'zone', paint: { 'fill-color': '#7c3aed', 'fill-opacity': 0.15 } })
        m.addLayer({ id: 'zone-line', type: 'line', source: 'zone', paint: { 'line-color': '#7c3aed', 'line-width': 2, 'line-dasharray': [2, 1] } })
      }
    }
    whenStyle(m, apply)
  }, [picked, radius, ready])

  // Xarita / Sputnik
  useEffect(() => {
    const m = map.current
    if (!m || !satelliteToggle) return
    const apply = () => m.getLayer('sat') && m.setLayoutProperty('sat', 'visibility', satellite ? 'visible' : 'none')
    whenStyle(m, apply)
  }, [satellite, ready, satelliteToggle])

  return (
    <div className="relative">
      <div ref={el} style={{ height }} className="w-full overflow-hidden rounded-card border border-border" />
      {satelliteToggle && (
        <div className="absolute left-2 top-2 flex overflow-hidden rounded-control border border-border bg-surface text-xs font-medium shadow">
          {([false, true] as const).map((s) => (
            <button key={String(s)} type="button" onClick={() => setSatellite(s)} className={s === satellite ? 'bg-primary px-2.5 py-1.5 text-primary-fg' : 'px-2.5 py-1.5 hover:bg-surface-2'}>
              {t(s ? 'map.satellite' : 'map.street')}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
