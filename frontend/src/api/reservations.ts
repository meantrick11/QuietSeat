import { apiRequest } from './client'
import { fetchConsistentPages } from '../lib/dataFlow'
import type { ReservationListResponse, ReservationSummary } from './types'

export interface CreateReservationPayload {
  seat_id: number
  start_time: string
  end_time: string
}

export async function fetchOwnReservations(
  signal?: AbortSignal,
): Promise<{ items: ReservationSummary[]; total: number }> {
  const result = await fetchConsistentPages<ReservationSummary>(async (page, pageSize) => {
    const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
    return apiRequest<ReservationListResponse>(`/api/reservations?${query.toString()}`, { signal })
  }, {
    pageSize: 100,
    maxAttempts: 2,
    getId: (item) => {
      if (!item || typeof item !== 'object') return Number.NaN
      return Number((item as { id?: unknown }).id)
    },
  })
  return { items: result.items, total: result.total }
}

export function createReservation(
  payload: CreateReservationPayload,
  signal?: AbortSignal,
): Promise<ReservationSummary> {
  return apiRequest<ReservationSummary>('/api/reservations', {
    method: 'POST',
    body: JSON.stringify(payload),
    signal,
  })
}

export function fetchReservation(id: number, signal?: AbortSignal): Promise<ReservationSummary> {
  return apiRequest<ReservationSummary>(`/api/reservations/${id}`, { signal })
}

export function cancelReservation(id: number, signal?: AbortSignal): Promise<ReservationSummary> {
  return apiRequest<ReservationSummary>(`/api/reservations/${id}/cancel`, {
    method: 'POST',
    signal,
  })
}

export function checkInReservation(id: number, signal?: AbortSignal): Promise<ReservationSummary> {
  return apiRequest<ReservationSummary>(`/api/reservations/${id}/check-in`, {
    method: 'POST',
    signal,
  })
}

export function checkOutReservation(id: number, signal?: AbortSignal): Promise<ReservationSummary> {
  return apiRequest<ReservationSummary>(`/api/reservations/${id}/check-out`, {
    method: 'POST',
    signal,
  })
}
