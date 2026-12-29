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
