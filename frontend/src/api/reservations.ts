import { apiRequest } from './client'
import { fetchAllPages } from '../lib/dataFlow'
import type { ReservationListResponse, ReservationSummary } from './types'

export async function fetchOwnReservations(
  signal?: AbortSignal,
): Promise<{ items: ReservationSummary[]; total: number }> {
  const result = await fetchAllPages<ReservationSummary>(async (page, pageSize) => {
    const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
    return apiRequest<ReservationListResponse>(`/api/reservations?${query.toString()}`, { signal })
  }, 100)
  return { items: result.items, total: result.total }
}
