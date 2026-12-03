import { useMutation, useQueryClient } from '@tanstack/react-query'
import { MapPinned } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { Button } from '../../components/ui/Button'
import { ApiError, send } from '../../lib/api'
import { errorText } from '../auth/errorText'
import { getPosition } from './geo'

/**
 * Filial rahbari/koordinatori uchun: filial joylashuvi hali tasdiqlanmagan bo'lsa, filialda turib bir bosishda
 * aniq nuqtani belgilash (1000 ta filialni manzildan topishdan ko'ra eng aniq usul).
 */
export function SetBranchHere({ branchId, name, status }: { branchId: number; name: string; status: string | undefined }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const save = useMutation({
    mutationFn: async () => {
      const p = await getPosition()
      return send('POST', `/api/v1/branch-geo/${branchId}/here`, { latitude: p.lat, longitude: p.lng, accuracy: p.accuracy })
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['attendance'] }),
  })
  const err = save.error
  const message =
    err instanceof ApiError && err.code === 'accuracy_too_low'
      ? t('attendance.here.lowAccuracy', { accuracy: err.extra.accuracy, max: err.extra.max })
      : err instanceof ApiError
        ? errorText(t, err)
        : err
          ? t(`attendance.geo.${(err as Error).message}`, { defaultValue: errorText(t, err) })
          : null
  return (
    <div className="flex flex-col gap-2 rounded-card border border-warning/40 bg-warning/10 p-4">
      <div className="flex items-start gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-warning/20 text-warning">
          <MapPinned className="size-5" />
        </span>
        <div className="text-sm">
          <p className="font-semibold">{t(status === 'approx' ? 'attendance.here.titleApprox' : 'attendance.here.title', { name })}</p>
          <p className="text-muted">{t('attendance.here.hint')}</p>
        </div>
      </div>
      <Button onClick={() => save.mutate()} disabled={save.isPending}>
        <MapPinned className="size-4" />
        {save.isPending ? t('attendance.my.locating') : t('attendance.here.button')}
      </Button>
      {message && (
        <p role="alert" className="text-sm text-danger">
          {message}
        </p>
      )}
    </div>
  )
}
