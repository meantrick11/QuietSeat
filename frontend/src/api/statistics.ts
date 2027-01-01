import { apiRequest } from './client.ts'

export interface StatisticsMeta {
  from: string
  to: string
  timezone: string
  as_of: string
  room_id: number | null
}

export interface StudentStudyDay {
  day: string
  study_minutes: number
  completed_count: number
  no_show_count: number
}

export interface StudentStatisticsSummary {
  study_minutes: number
  study_days: number
  completed_count: number
  no_show_count: number
}

export interface StudentStudySession {
  reservation_id: number
  day: string
  room_id: number
  room_name: string
  seat_number: string
  start_time: string
  end_time: string
  study_minutes: number
}

export interface StudentStatisticsResponse {
  meta: StatisticsMeta
  summary: StudentStatisticsSummary
  days: StudentStudyDay[]
  sessions: StudentStudySession[]
}

export interface AdminCurrentMetric {
  occupied: number
  capacity: number
  occupancy_rate: number | null
}

export interface AdminSummaryMetric {
  reservations_count: number
  study_minutes: number
  no_show_count: number
  signed: number
  eligible: number
  attendance_rate: number | null
}

export interface AdminTrendDay extends AdminSummaryMetric {
  day: string
}

export interface AdminTopSeat {
  rank: number
  room_id: number
  room_name: string
  seat_id: number
  seat_number: string
  count: number
}

export interface AdminUnusedSeat {
  room_id: number
  room_name: string
  seat_id: number
  seat_number: string
}

export interface HeatmapCell {
  weekday: number
  hour: number
  seat_minutes: number
}

export interface HeatmapPayload {
  unit: 'seat_minutes'
  cells: HeatmapCell[]
}

export interface AdminDashboardResponse {
  meta: StatisticsMeta
  current: AdminCurrentMetric
  summary: AdminSummaryMetric
  days: AdminTrendDay[]
  top_seats: AdminTopSeat[]
  unused_seats: AdminUnusedSeat[]
  heatmap: HeatmapPayload
}

export interface AdminHeatmapResponse {
  meta: StatisticsMeta
  heatmap: HeatmapPayload
}

export interface AdminDashboardParams {
  from: string
  to: string
  room_id: number | null
}

export interface RequestSignalOptions {
  signal?: AbortSignal
}

function queryString(entries: Array<[string, string]>) {
  const params = new URLSearchParams()
  for (const [key, value] of entries) params.set(key, value)
  return params.toString()
}

export function fetchStudentStatistics(
  from: string,
  to: string,
  options: RequestSignalOptions = {},
): Promise<StudentStatisticsResponse> {
  const query = queryString([['from', from], ['to', to]])
  return apiRequest<StudentStatisticsResponse>(`/api/me/statistics?${query}`, {
    suppressUnauthorized: true,
    signal: options.signal,
  })
}

export function fetchAdminDashboard(
  params: AdminDashboardParams,
  options: RequestSignalOptions = {},
): Promise<AdminDashboardResponse> {
  const entries: Array<[string, string]> = [
    ['from', params.from],
    ['to', params.to],
  ]
  if (params.room_id !== null) entries.push(['room_id', String(params.room_id)])
  entries.push(['include_heatmap', 'true'])
  const query = queryString(entries)
  return apiRequest<AdminDashboardResponse>(`/api/admin/dashboard?${query}`, {
    suppressUnauthorized: true,
    signal: options.signal,
  })
}

export function fetchAdminHeatmap(
  params: AdminDashboardParams,
  options: RequestSignalOptions = {},
): Promise<AdminHeatmapResponse> {
  const entries: Array<[string, string]> = [
    ['from', params.from],
    ['to', params.to],
  ]
  if (params.room_id !== null) entries.push(['room_id', String(params.room_id)])
  const query = queryString(entries)
  return apiRequest<AdminHeatmapResponse>(`/api/admin/heatmap?${query}`, {
    suppressUnauthorized: true,
    signal: options.signal,
  })
}
