export type Role = 'STUDENT' | 'ADMIN'

export interface AuthUser {
  id: number
  username: string
  real_name: string
  role: Role
}

export interface RoomSchedule {
  weekday: number
  open_time: string
  close_time: string
}

export interface RoomSummary {
  id: number
  name: string
  building: string
  floor: number
  description: string | null
  image_url: string | null
  schedule: RoomSchedule[]
  available_count: number | null
}

export interface RoomListResponse {
  items: RoomSummary[]
  total: number
}

export type SeatStatus = 'ACTIVE' | 'MAINTENANCE' | 'DISABLED'

export interface RoomSeat {
  id: number
  seat_number: string
  position_x: number
  position_y: number
  rotation: number
  has_power: boolean
  is_window: boolean
  is_quiet: boolean
  status: SeatStatus
  available: boolean
}

export interface RoomDetail extends RoomSummary {
  layout_config: Record<string, unknown>
}

export interface RoomSeatsResponse {
  room_id: number
  start_time: string
  end_time: string
  items: RoomSeat[]
  total: number
  available_count: number
}

export interface RoomAvailabilityResponse {
  room_id: number
  start_time: string
  end_time: string
  available_count: number
}

export type ReservationStatus = 'BOOKED' | 'CHECKED_IN' | 'COMPLETED' | 'CANCELLED' | 'NO_SHOW'

export interface ReservationSummary {
  id: number
  seat_id: number
  start_time: string
  end_time: string
  status: ReservationStatus
  check_in_time: string | null
  check_out_time: string | null
  cancelled_at: string | null
  cancel_reason: string | null
  created_at: string
  updated_at: string
}

export interface ReservationListResponse {
  items: ReservationSummary[]
  total: number
}
