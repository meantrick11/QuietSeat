import { apiRequest } from './client'
import { fetchAllPages } from '../lib/dataFlow'
import type {
  RoomAvailabilityResponse,
  RoomDetail,
  RoomListResponse,
  RoomSeatsResponse,
  RoomSummary,
} from './types'

export interface RoomRequestParams {
  start_time: string
  end_time: string
  has_power?: boolean
  is_window?: boolean
  is_quiet?: boolean
}

export async function fetchAllRooms(
  params: RoomRequestParams,
  signal?: AbortSignal,
): Promise<{ items: RoomSummary[]; total: number }> {
  const result = await fetchAllPages<RoomSummary>(async (page, pageSize) => {
    const query = new URLSearchParams()
    query.set('start_time', params.start_time)
    query.set('end_time', params.end_time)
    if (params.has_power !== undefined) query.set('has_power', String(params.has_power))
    if (params.is_window !== undefined) query.set('is_window', String(params.is_window))
    if (params.is_quiet !== undefined) query.set('is_quiet', String(params.is_quiet))
    query.set('page', String(page))
    query.set('page_size', String(pageSize))
    return apiRequest<RoomListResponse>(`/api/rooms?${query.toString()}`, { signal })
  }, 100)
  return { items: result.items, total: result.total }
}

export interface RoomSeatFilters {
  has_power?: boolean
  is_window?: boolean
  is_quiet?: boolean
}

function applySeatFilters(query: URLSearchParams, filters: RoomSeatFilters): void {
  if (filters.has_power !== undefined) query.set('has_power', String(filters.has_power))
  if (filters.is_window !== undefined) query.set('is_window', String(filters.is_window))
  if (filters.is_quiet !== undefined) query.set('is_quiet', String(filters.is_quiet))
}

export function fetchRoomDetail(roomId: number, signal?: AbortSignal): Promise<RoomDetail> {
  return apiRequest<RoomDetail>(`/api/rooms/${roomId}`, { signal })
}

export function fetchRoomSeats(
  roomId: number,
  startTime: string,
  endTime: string,
  signal?: AbortSignal,
): Promise<RoomSeatsResponse> {
  const query = new URLSearchParams({ start_time: startTime, end_time: endTime })
  return apiRequest<RoomSeatsResponse>(`/api/rooms/${roomId}/seats?${query.toString()}`, { signal })
}

export function fetchRoomAvailability(
  roomId: number,
  startTime: string,
  endTime: string,
  filters: RoomSeatFilters = {},
  signal?: AbortSignal,
): Promise<RoomAvailabilityResponse> {
  const query = new URLSearchParams({ start_time: startTime, end_time: endTime })
  applySeatFilters(query, filters)
  return apiRequest<RoomAvailabilityResponse>(`/api/rooms/${roomId}/availability?${query.toString()}`, { signal })
}
