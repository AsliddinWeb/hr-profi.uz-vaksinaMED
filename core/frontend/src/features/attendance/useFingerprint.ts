import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api, ApiError, send } from '../../lib/api'
import { errorText } from '../auth/errorText'
import { openAutoLetter } from '../letters/autoApi'
import type { PunchResult } from './api'
import { getPosition } from './geo'

/**
 * Barmoq izi bilan davomat (WebAuthn / passkey). Telefon yoki noutbukning o'z skaneri ishlatiladi:
 * barmoq izi qurilmadan chiqmaydi, serverga faqat qurilma imzosi boradi.
 */
const BASE = '/api/v1/attendance/fingerprint'

type Json = Record<string, unknown>
type Status = { credentials: { id: number; label: string | null; created_at: string; last_used_at: string | null }[] }

const b64urlToBuf = (s: string): ArrayBuffer => {
  const pad = '='.repeat((4 - (s.length % 4)) % 4)
  const bin = atob((s + pad).replace(/-/g, '+').replace(/_/g, '/'))
  const out = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i)
  return out.buffer
}

const bufToB64url = (b: ArrayBuffer | null): string | null => {
  if (!b) return null
  let bin = ''
  for (const x of new Uint8Array(b)) bin += String.fromCharCode(x)
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

const descriptors = (list: unknown) => ((list as { id: string; type: string; transports?: string[] }[] | undefined) ?? []).map((c) => ({ ...c, id: b64urlToBuf(c.id) }) as PublicKeyCredentialDescriptor)

function creationOptions(o: Json): PublicKeyCredentialCreationOptions {
  const user = o.user as { id: string; name: string; displayName: string }
  return { ...(o as object), challenge: b64urlToBuf(o.challenge as string), user: { ...user, id: b64urlToBuf(user.id) }, excludeCredentials: descriptors(o.excludeCredentials) } as PublicKeyCredentialCreationOptions
}

function requestOptions(o: Json): PublicKeyCredentialRequestOptions {
  return { ...(o as object), challenge: b64urlToBuf(o.challenge as string), allowCredentials: descriptors(o.allowCredentials) } as PublicKeyCredentialRequestOptions
}

function credentialJson(c: PublicKeyCredential): Json {
  const r = c.response as AuthenticatorAttestationResponse & AuthenticatorAssertionResponse
  const response: Json = { clientDataJSON: bufToB64url(r.clientDataJSON) }
  if ('attestationObject' in r && r.attestationObject) {
    response.attestationObject = bufToB64url(r.attestationObject)
    response.transports = typeof r.getTransports === 'function' ? r.getTransports() : []
  } else {
    response.authenticatorData = bufToB64url(r.authenticatorData)
    response.signature = bufToB64url(r.signature)
    response.userHandle = bufToB64url(r.userHandle)
  }
  return { id: c.id, rawId: bufToB64url(c.rawId), type: c.type, response, clientExtensionResults: c.getClientExtensionResults?.() ?? {}, authenticatorAttachment: c.authenticatorAttachment ?? null }
}

/** Qurilmada barmoq izi / Face ID skaneri bormi (WebAuthn platform authenticator). null = hali tekshirilmoqda. */
export function useFingerprintSupport(): boolean | null {
  const [ok, setOk] = useState<boolean | null>(null)
  useEffect(() => {
    const P = window.PublicKeyCredential
    if (!P || !window.isSecureContext || typeof P.isUserVerifyingPlatformAuthenticatorAvailable !== 'function') {
      setOk(false)
      return
    }
    P.isUserVerifyingPlatformAuthenticatorAvailable().then(setOk, () => setOk(false))
  }, [])
  return ok
}

class Cancelled extends Error {}

export function useFingerprint(enabled: boolean) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const status = useQuery({ queryKey: ['attendance', 'fingerprint'], queryFn: () => api<Status>(`${BASE}/status`), enabled, retry: false })
  const registered = (status.data?.credentials.length ?? 0) > 0

  const register = async () => {
    const opts = await send<Json>('POST', `${BASE}/register/options`)
    let cred: Credential | null
    try {
      cred = await navigator.credentials.create({ publicKey: creationOptions(opts) })
    } catch (e) {
      throw new Cancelled((e as Error).name)
    }
    if (!cred) throw new Cancelled('NotAllowedError')
    await send('POST', `${BASE}/register`, { credential: credentialJson(cred as PublicKeyCredential), label: navigator.platform || null })
  }

  const punch = useMutation({
    mutationFn: async () => {
      if (!registered) await register()
      const opts = await send<Json>('POST', `${BASE}/punch/options`)
      let cred: Credential | null
      try {
        cred = await navigator.credentials.get({ publicKey: requestOptions(opts) })
      } catch (e) {
        throw new Cancelled((e as Error).name)
      }
      if (!cred) throw new Cancelled('NotAllowedError')
      let pos = null
      try {
        pos = await getPosition()
      } catch {
        // filialda geozona bo'lmasa server joylashuvsiz ham qabul qiladi; bo'lsa aniq xato qaytaradi
      }
      return send<PunchResult>('POST', `${BASE}/punch`, { credential: credentialJson(cred as PublicKeyCredential), lat: pos?.lat ?? null, lng: pos?.lng ?? null, accuracy: pos?.accuracy ?? null })
    },
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ['attendance'] })
      if (r.letter_id) openAutoLetter()
    },
    onError: (e) => {
      void qc.invalidateQueries({ queryKey: ['attendance', 'fingerprint'] })
      if (e instanceof ApiError && e.code === 'letter_pending') openAutoLetter()
    },
  })

  const remove = useMutation({
    mutationFn: async () => {
      for (const c of status.data?.credentials ?? []) await send('DELETE', `${BASE}/credentials/${c.id}`)
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['attendance', 'fingerprint'] }),
  })

  const err = punch.error
  let message: string | null = null
  if (err instanceof Cancelled) message = t(err.message === 'InvalidStateError' ? 'attendance.finger.alreadyLinked' : 'attendance.finger.cancelled')
  else if (err instanceof ApiError) {
    message = errorText(t, err)
    if (err.code === 'outside_geofence') message = t('errors.outside_geofence', { distance: err.extra.distance, radius: err.extra.radius })
    if (err.code === 'accuracy_too_low') message = t('errors.accuracy_too_low', { accuracy: err.extra.accuracy, max: err.extra.max })
  } else if (err) message = errorText(t, err)

  return { registered, loading: status.isLoading, punch, remove, message }
}
