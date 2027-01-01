import { apiRequest } from './client.ts'
import { fetchConsistentPages, type AllPagesResult } from '../lib/dataFlow.ts'

export type AdminRoomStatus = 'ACTIVE' | 'DISABLED'
export type AdminSeatStatus = 'ACTIVE' | 'MAINTENANCE' | 'DISABLED'
export type AdminReservationStatus = 'BOOKED' | 'CHECKED_IN' | 'COMPLETED' | 'CANCELLED' | 'NO_SHOW'
export type AdminOperation = 'INSERT' | 'UPDATE' | 'DELETE'

export interface Paginated<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface AdminRoomListItem {
  id: number
  name: string
  building: string
  floor: number
  description: string | null
  status: AdminRoomStatus
  seat_count: number
  maintenance_count: number
}

export interface AdminScheduleDay {
  weekday: number
  open_time: string | null
  close_time: string | null
}

export interface AdminSeat {
  id: number
  room_id: number
  seat_number: string
  position_x: number
  position_y: number
  rotation: number
  has_power: boolean
  is_window: boolean
  is_quiet: boolean
  status: AdminSeatStatus
}

export interface AdminRoomDetail {
  id: number
  name: string
  building: string
  floor: number
  description: string | null
  status: AdminRoomStatus
  layout_config: Record<string, unknown>
  seat_count: number
  maintenance_count: number
  schedules: AdminScheduleDay[]
  seats: AdminSeat[]
}

export interface AdminClosure {
  id: number
  room_id: number
  start_time: string
  end_time: string
  reason: string
}

export interface AdminUser {
  id: number
  username: string
  real_name: string
  status: 'ACTIVE' | 'DISABLED'
  restricted_until: string | null
  updated_at: string
}

export interface AdminReservation {
  id: number
  user_id: number
  username: string
  real_name: string
  room_id: number
  room_name: string
  seat_id: number
  seat_number: string
  start_time: string
  end_time: string
  status: AdminReservationStatus
  updated_at: string
  cancelled_at: string | null
  cancel_reason: string | null
}

export interface AdminViolation {
  id: number
  reservation_id: number
  user_id: number
  username: string
  real_name: string
  type: string
  created_at: string
}

export interface AdminAuditLog {
  id: number
  operator_id: number | null
  operator_role: 'ADMIN' | 'STUDENT' | 'SYSTEM'
  operation: AdminOperation
  table_name: string
  record_id: string
  old_data: Record<string, unknown> | null
  new_data: Record<string, unknown> | null
  reason: string | null
  created_at: string
}

export interface AdminRoomSeatInput {
  seat_number: string
  position_x: number
  position_y: number
  rotation?: number
  has_power?: boolean
  is_window?: boolean
  is_quiet?: boolean
}

export interface AdminScheduleInput {
  weekday: number
  open_time: string
  close_time: string
}

export interface AdminRoomCreatePayload {
  name: string
  building: string
  floor: number
  description?: string | null
  reason: string
  seats: AdminRoomSeatInput[]
  schedules: AdminScheduleInput[]
}

const ADMIN_USERS_PATH = '/api/admin/' + 'users'

function queryString(params: Record<string, string | number | boolean | undefined | null>): string {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue
    query.set(key, String(value))
  }
  const text = query.toString()
  return text ? `?${text}` : ''
}

export interface AdminRoomQuery {
  q?: string
  status?: AdminRoomStatus | ''
  page?: number
  page_size?: number
}

export interface AdminRoomFetchOptions {
  suppressUnauthorized?: boolean
}

export function fetchAdminRooms(
  params: AdminRoomQuery = {},
  signal?: AbortSignal,
  options: AdminRoomFetchOptions = {},
): Promise<Paginated<AdminRoomListItem>> {
  return apiRequest<Paginated<AdminRoomListItem>>(
    `/api/admin/rooms${queryString({ q: params.q, status: params.status, page: params.page, page_size: params.page_size })}`,
    { signal, suppressUnauthorized: options.suppressUnauthorized === true },
  )
}

export function fetchAllAdminRooms(
  signal?: AbortSignal,
  options: AdminRoomFetchOptions = {},
): Promise<AllPagesResult<AdminRoomListItem>> {
  return fetchConsistentPages<AdminRoomListItem>(
    (page, pageSize) => fetchAdminRooms({ page, page_size: pageSize }, signal, options),
    { pageSize: 100, maxAttempts: 2, label: '空间列表', getId: (item) => item.id },
  )
}

export function fetchAdminRoomDetail(roomId: number, signal?: AbortSignal): Promise<AdminRoomDetail> {
  return apiRequest<AdminRoomDetail>(`/api/admin/rooms/${roomId}`, { signal })
}

export function createAdminRoom(payload: AdminRoomCreatePayload, signal?: AbortSignal): Promise<AdminRoomDetail> {
  return apiRequest<AdminRoomDetail>('/api/admin/rooms', {
    method: 'POST', body: JSON.stringify(payload), signal,
  })
}

export function patchAdminRoom(
  roomId: number,
  payload: { changes: Record<string, unknown>; expected: Record<string, unknown>; reason: string },
  signal?: AbortSignal,
): Promise<AdminRoomDetail> {
  return apiRequest<AdminRoomDetail>(`/api/admin/rooms/${roomId}`, {
    method: 'PATCH', body: JSON.stringify(payload), signal,
  })
}

export function patchAdminSeat(
  seatId: number,
  payload: { changes: Record<string, unknown>; expected: Record<string, unknown>; reason: string },
  signal?: AbortSignal,
): Promise<AdminSeat> {
  return apiRequest<AdminSeat>(`/api/admin/seats/${seatId}`, {
    method: 'PATCH', body: JSON.stringify(payload), signal,
  })
}

export function putAdminSchedule(
  roomId: number,
  weekday: number,
  payload: {
    expected: { open_time: string; close_time: string } | null
    schedule: { open_time: string; close_time: string } | null
    reason: string
  },
  signal?: AbortSignal,
): Promise<AdminScheduleDay> {
  return apiRequest<AdminScheduleDay>(`/api/admin/rooms/${roomId}/schedules/${weekday}`, {
    method: 'PUT', body: JSON.stringify(payload), signal,
  })
}

export function fetchAdminClosures(
  roomId: number,
  params: { from?: string; to?: string; page?: number; page_size?: number } = {},
  signal?: AbortSignal,
): Promise<Paginated<AdminClosure>> {
  return apiRequest<Paginated<AdminClosure>>(
    `/api/admin/rooms/${roomId}/closures${queryString({
      from: params.from, to: params.to, page: params.page, page_size: params.page_size,
    })}`,
    { signal },
  )
}

export function createAdminClosure(
  roomId: number,
  payload: { start_time: string; end_time: string; reason: string },
  signal?: AbortSignal,
): Promise<AdminClosure> {
  return apiRequest<AdminClosure>(`/api/admin/rooms/${roomId}/closures`, {
    method: 'POST', body: JSON.stringify(payload), signal,
  })
}

export function fetchAdminUsers(
  params: { q?: string; restricted?: boolean | ''; page?: number; page_size?: number } = {},
  signal?: AbortSignal,
): Promise<Paginated<AdminUser>> {
  return apiRequest<Paginated<AdminUser>>(
    `${ADMIN_USERS_PATH}${queryString({
      q: params.q, restricted: params.restricted === '' ? undefined : params.restricted,
      page: params.page, page_size: params.page_size,
    })}`,
    { signal },
  )
}

export function patchAdminUser(
  userId: number,
  payload: { restricted_until: string | null; expected_updated_at: string; reason: string },
  signal?: AbortSignal,
): Promise<AdminUser> {
  return apiRequest<AdminUser>(`${ADMIN_USERS_PATH}/${userId}`, {
    method: 'PATCH', body: JSON.stringify(payload), signal,
  })
}

export interface AdminReservationQuery {
  date?: string
  room_id?: number | ''
  seat_id?: number | ''
  status?: AdminReservationStatus | ''
  user_id?: number | ''
  q?: string
  page?: number
  page_size?: number
}

export function fetchAdminReservations(
  params: AdminReservationQuery = {},
  signal?: AbortSignal,
): Promise<Paginated<AdminReservation>> {
  return apiRequest<Paginated<AdminReservation>>(
    `/api/admin/reservations${queryString({
      date: params.date, room_id: params.room_id, seat_id: params.seat_id,
      status: params.status, user_id: params.user_id, q: params.q,
      page: params.page, page_size: params.page_size,
    })}`,
    { signal },
  )
}

export function fetchAllAdminReservations(
  params: AdminReservationQuery = {},
  signal?: AbortSignal,
): Promise<AllPagesResult<AdminReservation>> {
  return fetchConsistentPages<AdminReservation>(
    (page, pageSize) => fetchAdminReservations({ ...params, page, page_size: pageSize }, signal),
    { pageSize: 100, maxAttempts: 2, label: '预约列表', getId: (item) => item.id },
  )
}

export function cancelAdminReservation(
  reservationId: number,
  payload: { reason: string; expected_status: 'BOOKED' },
  signal?: AbortSignal,
): Promise<AdminReservation> {
  return apiRequest<AdminReservation>(`/api/admin/reservations/${reservationId}/cancel`, {
    method: 'POST', body: JSON.stringify(payload), signal,
  })
}

export interface AdminViolationQuery {
  user_id?: number | ''
  reservation_id?: number | ''
  from?: string
  to?: string
  page?: number
  page_size?: number
}

export function fetchAdminViolations(
  params: AdminViolationQuery = {},
  signal?: AbortSignal,
): Promise<Paginated<AdminViolation>> {
  return apiRequest<Paginated<AdminViolation>>(
    `/api/admin/violations${queryString({
      user_id: params.user_id, reservation_id: params.reservation_id,
      from: params.from, to: params.to, page: params.page, page_size: params.page_size,
    })}`,
    { signal },
  )
}

export interface AdminAuditQuery {
  operator_id?: number | ''
  table_name?: string
  record_id?: string
  operation?: AdminOperation | ''
  from?: string
  to?: string
  page?: number
  page_size?: number
}

export function fetchAdminAuditLogs(
  params: AdminAuditQuery = {},
  signal?: AbortSignal,
): Promise<Paginated<AdminAuditLog>> {
  return apiRequest<Paginated<AdminAuditLog>>(
    `/api/admin/audit-logs${queryString({
      operator_id: params.operator_id, table_name: params.table_name,
      record_id: params.record_id, operation: params.operation,
      from: params.from, to: params.to, page: params.page, page_size: params.page_size,
    })}`,
    { signal },
  )
}

export const ADMIN_AUDITED_TABLES = [
  'users', 'study_rooms', 'seats', 'room_schedules', 'room_closures', 'reservations', 'violations',
] as const
