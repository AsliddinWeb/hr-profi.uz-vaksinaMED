import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, MapPinned, Search, SkipForward, Wand2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { BranchMap } from '../../components/map/BranchMap'
import { PageHeader } from '../../components/layout/PageHeader'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Input } from '../../components/ui/Input'
import { Skeleton } from '../../components/ui/Skeleton'
import { useToast } from '../../components/ui/toastContext'
import { api, send } from '../../lib/api'
import { cn } from '../../lib/cn'
import { errorText } from '../auth/errorText'

type GeoStatus = 'approx' | 'missing' | 'notfound' | 'confirmed'
type Row = { id: number; number: number | null; name: string; address: string | null; district: string | null; latitude: number | null; longitude: number | null; geofence_radius_m: number; geo_status: GeoStatus }
type Summary = { confirmed: number; approx: number; notfound: number; missing: number; total: number; pending: number; job: { running: boolean; done?: number; total?: number; found?: number; notfound?: number; errors?: number } | null }

const BASE = '/api/v1/branch-geo'
const TABS: GeoStatus[] = ['approx', 'notfound', 'missing', 'confirmed']
const TONE: Record<GeoStatus, 'warning' | 'danger' | 'neutral' | 'success'> = { approx: 'warning', notfound: 'danger', missing: 'neutral', confirmed: 'success' }

/** /branches/locations: ko'p filial joylashuvini manzildan avtomatik topish va bittalab tez tasdiqlash. */
export function BranchLocationsPage() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const toast = useToast()
  const [tab, setTab] = useState<GeoStatus>('approx')
  const [q, setQ] = useState('')
  const summary = useQuery({
    queryKey: ['branch-geo', 'summary'],
    queryFn: () => api<Summary>(`${BASE}/summary`),
    refetchInterval: (query) => (query.state.data?.job?.running ? 3000 : false),
  })
  const queue = useQuery({ queryKey: ['branch-geo', 'queue', tab, q], queryFn: () => api<{ total: number; items: Row[] }>(`${BASE}/queue?status=${tab}&limit=200${q ? `&q=${encodeURIComponent(q)}` : ''}`) })
  const running = !!summary.data?.job?.running
  useEffect(() => {
    if (!running) void qc.invalidateQueries({ queryKey: ['branch-geo', 'queue'] })
  }, [running, qc])

  const geocode = useMutation({
    mutationFn: () => send<{ queued: number; eta_s?: number }>('POST', `${BASE}/geocode`),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ['branch-geo'] })
      toast.push({ title: r.queued ? t('branches.geo.started', { n: r.queued, min: Math.max(1, Math.ceil((r.eta_s ?? 0) / 60)) }) : t('branches.geo.nothing'), tone: 'success' })
    },
    onError: (e) => toast.push({ title: errorText(t, e), tone: 'danger' }),
  })

  const items = queue.data?.items ?? []
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const current = useMemo(() => items.find((r) => r.id === selectedId) ?? items[0] ?? null, [items, selectedId])
  const s = summary.data
  const job = s?.job

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5">
      <PageHeader title={t('branches.locationsTitle')} subtitle={t('branches.geo.subtitle')} icon={MapPinned} backTo="/branches" backLabel={t('branches.title')} />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {TABS.map((k) => (
          <button key={k} type="button" onClick={() => (setTab(k), setSelectedId(null))} className={cn('rounded-card border bg-surface p-4 text-left shadow-card transition hover:bg-surface-2', tab === k ? 'border-primary' : 'border-border')}>
            <span className="block text-2xl font-semibold tabular-nums">{s ? s[k] : '—'}</span>
            <span className="block text-xs text-muted">{t(`branches.geo.status.${k}`)}</span>
          </button>
        ))}
      </div>

      <Card className="flex flex-wrap items-center gap-3 p-4">
        <Button onClick={() => geocode.mutate()} disabled={running || geocode.isPending || !s?.pending}>
          <Wand2 className="size-4" />
          {t('branches.geo.auto', { n: s?.pending ?? 0 })}
        </Button>
        {job && (job.running || job.done != null) && (
          <div className="flex min-w-60 flex-1 items-center gap-3 text-sm">
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-2">
              <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${job.total ? Math.round(((job.done ?? 0) / job.total) * 100) : 100}%` }} />
            </div>
            <span className="whitespace-nowrap text-muted">
              {job.running ? t('branches.geo.progress', { done: job.done ?? 0, total: job.total ?? 0 }) : t('branches.geo.finished')} · {t('branches.geo.found', { n: job.found ?? 0 })} · {t('branches.geo.notfoundN', { n: job.notfound ?? 0 })}
            </span>
          </div>
        )}
        <p className="w-full text-xs text-muted">{t('branches.geo.autoHint')}</p>
      </Card>

      <div className="grid items-start gap-5 lg:grid-cols-[20rem_minmax(0,1fr)]">
        <Card className="flex max-h-[42rem] flex-col overflow-hidden">
          <div className="relative border-b border-border p-3">
            <Search className="pointer-events-none absolute left-5 top-1/2 size-4 -translate-y-1/2 text-muted" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('common.search')} aria-label={t('common.search')} className="pl-8" />
          </div>
          <ul className="flex-1 divide-y divide-border overflow-y-auto">
            {queue.isLoading && <Skeleton className="m-3 h-40" />}
            {items.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => setSelectedId(r.id)} className={cn('w-full px-3 py-2.5 text-left text-sm hover:bg-surface-2', current?.id === r.id && 'bg-primary/10')}>
                  <span className="block font-medium">
                    {r.number ? `№${r.number} · ` : ''}
                    {r.name}
                  </span>
                  <span className="block truncate text-xs text-muted">{[r.address, r.district].filter(Boolean).join(', ') || t('branches.geo.noAddress')}</span>
                </button>
              </li>
            ))}
            {!queue.isLoading && items.length === 0 && <li className="p-6 text-center text-sm text-muted">{t('branches.geo.emptyTab')}</li>}
          </ul>
          {queue.data && queue.data.total > items.length && <p className="border-t border-border p-2 text-center text-xs text-muted">{t('branches.geo.more', { n: queue.data.total - items.length })}</p>}
        </Card>

        {current ? (
          <Reviewer
            key={current.id}
            row={current}
            onDone={(next) => {
              void qc.invalidateQueries({ queryKey: ['branch-geo'] })
              const idx = items.findIndex((r) => r.id === current.id)
              setSelectedId(next === 'skip' ? (items[idx + 1]?.id ?? null) : (items[idx + 1]?.id ?? items[idx - 1]?.id ?? null))
            }}
          />
        ) : (
          <Card className="grid min-h-64 place-items-center p-8 text-center text-sm text-muted">{t('branches.geo.pick')}</Card>
        )}
      </div>
    </div>
  )
}

function Reviewer({ row, onDone }: { row: Row; onDone: (next: 'saved' | 'skip') => void }) {
  const { t } = useTranslation()
  const toast = useToast()
  const [point, setPoint] = useState<{ lat: number; lng: number } | null>(row.latitude != null && row.longitude != null ? { lat: row.latitude, lng: row.longitude } : null)
  const [radius, setRadius] = useState(String(row.geofence_radius_m || 100))
  const [query, setQuery] = useState([row.address, row.district].filter(Boolean).join(', '))
  const [results, setResults] = useState<{ display_name: string; lat: string; lon: string }[] | null>(null)
  const [searching, setSearching] = useState(false)

  const save = useMutation({
    mutationFn: () => send('PUT', `${BASE}/${row.id}`, { latitude: point!.lat, longitude: point!.lng, geofence_radius_m: Number(radius) || null }),
    onSuccess: () => {
      toast.push({ title: t('branches.geo.confirmed', { name: row.name }), tone: 'success' })
      onDone('saved')
    },
    onError: (e) => toast.push({ title: errorText(t, e), tone: 'danger' }),
  })

  const search = async () => {
    const qq = query.trim().slice(0, 200)
    if (!qq) return
    setSearching(true)
    try {
      const r = await fetch(`https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&countrycodes=uz&accept-language=uz&q=${encodeURIComponent(qq)}`)
      setResults(r.ok ? await r.json() : [])
    } catch {
      setResults([])
    } finally {
      setSearching(false)
    }
  }

  return (
    <Card className="flex flex-col gap-3 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-semibold">
            {row.number ? `№${row.number} · ` : ''}
            {row.name}
          </h2>
          <p className="text-sm text-muted">{[row.address, row.district].filter(Boolean).join(', ') || t('branches.geo.noAddress')}</p>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={TONE[row.geo_status]}>{t(`branches.geo.status.${row.geo_status}`)}</Badge>
          <Link to={`/branches/${row.id}/edit`} className="text-xs font-medium text-primary hover:underline">
            {t('branches.geo.openForm')}
          </Link>
        </div>
      </div>
      {row.geo_status === 'approx' && <p className="rounded-control bg-warning/10 px-3 py-2 text-xs">{t('branches.geo.approxHint')}</p>}
      <div className="flex gap-2">
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              void search()
            }
          }}
          aria-label={t('branches.searchPlaceholder')}
          placeholder={t('branches.searchPlaceholder')}
          maxLength={200}
        />
        <Button variant="outline" onClick={() => void search()} disabled={searching}>
          <Search className="size-4" />
          {t('branches.search')}
        </Button>
      </div>
      {results && (
        <ul className="flex flex-col overflow-hidden rounded-control border border-border text-sm">
          {results.length === 0 && <li className="px-3 py-2 text-muted">{t('branches.searchEmpty')}</li>}
          {results.map((r) => (
            <li key={`${r.lat},${r.lon}`}>
              <button type="button" className="w-full px-3 py-2 text-left hover:bg-surface-2" onClick={() => (setPoint({ lat: Number(r.lat), lng: Number(r.lon) }), setResults(null))}>
                {r.display_name}
              </button>
            </li>
          ))}
        </ul>
      )}
      <BranchMap height={420} picked={point} radius={Number(radius) || null} pickZoom={18} satelliteToggle defaultSatellite onPick={setPoint} />
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-xs text-muted">
          {t('branches.radius')}
          <Input value={radius} onChange={(e) => setRadius(e.target.value)} inputMode="numeric" className="w-28" />
        </label>
        <span className="text-xs text-muted">{point ? `${point.lat.toFixed(6)}, ${point.lng.toFixed(6)}` : t('branches.geo.clickMap')}</span>
        <div className="ml-auto flex gap-2">
          <Button variant="ghost" onClick={() => onDone('skip')}>
            <SkipForward className="size-4" />
            {t('branches.geo.skip')}
          </Button>
          <Button variant="success" disabled={!point || save.isPending} onClick={() => save.mutate()}>
            <Check className="size-4" />
            {t('branches.geo.confirmNext')}
          </Button>
        </div>
      </div>
    </Card>
  )
}
