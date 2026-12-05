import { useQuery } from '@tanstack/react-query'
import { CircleDashed, LogOut, MapPinned, ShieldAlert, ShieldCheck } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { PageHeader } from '../../components/layout/PageHeader'
import { Badge } from '../../components/ui/Badge'
import { Card } from '../../components/ui/Card'
import { Input } from '../../components/ui/Input'
import { Skeleton } from '../../components/ui/Skeleton'
import { api } from '../../lib/api'
import { cn } from '../../lib/cn'
import { fmtMin, fmtTime } from './api'

type State = 'inside' | 'outside' | 'unknown' | 'left'
type Row = {
  record_id: number
  employee_id: number
  name: string
  branch: string | null
  has_geo: boolean
  radius: number | null
  check_in_at: string
  check_out_at: string | null
  state: State
  last_seen_at: string | null
  distance_m: number | null
  exit_since: string | null
  out_minutes: number
  exits: number
}
type ZoneData = { date: string; now: string; stale_min: number; alert_after_min: number; summary: Record<State, number>; rows: Row[]; events: { id: number; name: string; kind: 'exit' | 'enter'; at: string; distance_m: number | null }[] }

const TONE: Record<State, 'success' | 'danger' | 'neutral' | 'info'> = { inside: 'success', outside: 'danger', unknown: 'neutral', left: 'info' }
const ICON: Record<State, ReactNode> = { inside: <ShieldCheck className="size-5" />, outside: <ShieldAlert className="size-5" />, unknown: <CircleDashed className="size-5" />, left: <LogOut className="size-5" /> }
const todayIso = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Tashkent' }).format(new Date())

/** /attendance/zone: rahbar uchun hudud nazorati — kim ish joyida, kim chiqib ketgan, kim haqida ma'lumot yo'q. */
export function ZonePage() {
  const { t } = useTranslation()
  const [date, setDate] = useState(todayIso)
  const q = useQuery({ queryKey: ['attendance', 'zone', date], queryFn: () => api<ZoneData>(`/api/v1/attendance/zone?date=${date}`), refetchInterval: 60_000 })
  const d = q.data
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-5">
      <PageHeader title={t('attendance.zone.pageTitle')} subtitle={t('attendance.zone.pageSubtitle', { stale: d?.stale_min ?? 15, alert: d?.alert_after_min ?? 10 })} icon={MapPinned} actions={<Input type="date" value={date} max={todayIso()} onChange={(e) => e.target.value && setDate(e.target.value)} aria-label={t('attendance.date')} className="w-44" />} />
      {!d ? (
        <Skeleton className="h-96" />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {(['inside', 'outside', 'unknown', 'left'] as State[]).map((s) => (
              <Card key={s} className={cn('flex items-center gap-3 p-4', s === 'outside' && d.summary.outside > 0 && 'border-danger/50 bg-danger/5')}>
                <span className={cn('grid size-10 place-items-center rounded-full', s === 'inside' && 'bg-success/10 text-success', s === 'outside' && 'bg-danger/10 text-danger', s === 'unknown' && 'bg-surface-2 text-muted', s === 'left' && 'bg-info/10 text-info')}>{ICON[s]}</span>
                <span>
                  <span className="block text-2xl font-semibold tabular-nums">{d.summary[s]}</span>
                  <span className="block text-xs text-muted">{t(`attendance.zone.state.${s}`)}</span>
                </span>
              </Card>
            ))}
          </div>

          <Card className="overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-border text-xs text-muted">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">{t('attendance.zone.col.employee')}</th>
                    <th className="px-4 py-2.5 font-medium">{t('attendance.zone.col.state')}</th>
                    <th className="px-4 py-2.5 font-medium">{t('attendance.in')}</th>
                    <th className="px-4 py-2.5 font-medium">{t('attendance.zone.col.lastSeen')}</th>
                    <th className="px-4 py-2.5 font-medium">{t('attendance.zone.col.distance')}</th>
                    <th className="px-4 py-2.5 font-medium">{t('attendance.zone.col.exits')}</th>
                    <th className="px-4 py-2.5 font-medium">{t('attendance.zone.col.outTime')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {d.rows.map((r) => (
                    <tr key={r.record_id} className={cn(r.state === 'outside' && 'bg-danger/5')}>
                      <td className="px-4 py-2.5">
                        <Link to={`/attendance/employee/${r.employee_id}`} className="font-medium hover:underline">
                          {r.name}
                        </Link>
                        <div className="text-xs text-muted">{r.branch ?? '—'}</div>
                      </td>
                      <td className="px-4 py-2.5">
                        <Badge tone={TONE[r.state]}>{t(`attendance.zone.state.${r.state}`)}</Badge>
                        {r.state === 'outside' && r.exit_since && <div className="mt-0.5 text-xs text-danger">{t('attendance.zone.since', { time: fmtTime(r.exit_since) })}</div>}
                        {!r.has_geo && <div className="mt-0.5 text-xs text-muted">{t('attendance.zone.noGeo')}</div>}
                      </td>
                      <td className="px-4 py-2.5 tabular-nums">{fmtTime(r.check_in_at)}</td>
                      <td className="px-4 py-2.5 tabular-nums">{r.last_seen_at ? fmtTime(r.last_seen_at) : '—'}</td>
                      <td className="px-4 py-2.5 tabular-nums">{r.distance_m != null ? `${r.distance_m} m` : '—'}</td>
                      <td className="px-4 py-2.5 tabular-nums">{r.exits}</td>
                      <td className={cn('px-4 py-2.5 tabular-nums', r.out_minutes > 0 && 'font-semibold text-danger')}>{r.out_minutes > 0 ? fmtMin(r.out_minutes) : '—'}</td>
                    </tr>
                  ))}
                  {d.rows.length === 0 && (
                    <tr>
                      <td colSpan={7} className="px-5 py-10 text-center text-muted">
                        {t('attendance.zone.empty')}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </Card>

          <Card className="flex flex-col gap-3 p-5">
            <h2 className="font-semibold">{t('attendance.zone.eventsTitle')}</h2>
            {d.events.length === 0 ? (
              <p className="text-sm text-muted">{t('attendance.zone.noEvents')}</p>
            ) : (
              <ol className="flex flex-col gap-2">
                {d.events.map((ev) => (
                  <li key={ev.id} className="flex items-center gap-3 text-sm">
                    <span className="w-12 shrink-0 tabular-nums text-muted">{fmtTime(ev.at)}</span>
                    <Badge tone={ev.kind === 'exit' ? 'danger' : 'success'}>{t(`attendance.zone.event.${ev.kind}`)}</Badge>
                    <span className="font-medium">{ev.name}</span>
                    {ev.distance_m != null && <span className="text-xs text-muted">{ev.distance_m} m</span>}
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </>
      )}
    </div>
  )
}
