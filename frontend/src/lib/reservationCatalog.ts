export interface CatalogRoom {
  id: number
  name: string
  building: string
  floor: number
}

export interface CatalogRoomDetail extends CatalogRoom {}

export interface CatalogSeat {
  id: number
  seat_number: string
  has_power: boolean
  is_window: boolean
  is_quiet: boolean
}

export interface CatalogSeatEntry {
  seatId: number
  roomId: number
  roomName: string
  building: string
  floor: number
  seatNumber: string
  facilities: string[]
  hasPower: boolean
  isWindow: boolean
  isQuiet: boolean
}

export interface ReservationDisplay {
  mapped: boolean
  seatNumber: string | null
  roomName: string | null
  building: string | null
  floor: number | null
  facilities: string[]
  fallbackLabel: string | null
  roomId: number | null
}

export interface CatalogDeps {
  fetchRooms: () => Promise<{ items: CatalogRoom[]; total: number }>
  fetchRoomDetail: (roomId: number) => Promise<CatalogRoomDetail>
  fetchRoomSeats: (roomId: number) => Promise<{ items: CatalogSeat[]; total: number }>
}

export function fallbackSeatLabel(reservationId: number): string {
  return `座位信息暂不可用 · 预约 #${reservationId}`
}

export function seatFacilityLabels(seat: Pick<CatalogSeat, 'has_power' | 'is_window' | 'is_quiet'>): string[] {
  const labels: string[] = []
  if (seat.has_power) labels.push('电源')
  if (seat.is_window) labels.push('靠窗')
  if (seat.is_quiet) labels.push('安静')
  return labels
}

export function catalogEntryFromSeat(room: CatalogRoom, seat: CatalogSeat): CatalogSeatEntry {
  return {
    seatId: seat.id,
    roomId: room.id,
    roomName: room.name,
    building: room.building,
    floor: room.floor,
    seatNumber: seat.seat_number,
    facilities: seatFacilityLabels(seat),
    hasPower: seat.has_power,
    isWindow: seat.is_window,
    isQuiet: seat.is_quiet,
  }
}

export function buildCatalogFromRooms(
  rooms: CatalogRoom[],
  details: Map<number, CatalogRoomDetail>,
  seatsByRoom: Map<number, CatalogSeat[]>,
): Map<number, CatalogSeatEntry> {
  const catalog = new Map<number, CatalogSeatEntry>()
  const seenRooms = new Set<number>()
  for (const listedRoom of rooms) {
    if (seenRooms.has(listedRoom.id)) continue
    seenRooms.add(listedRoom.id)
    const detail = details.get(listedRoom.id)
    const seats = seatsByRoom.get(listedRoom.id)
    if (!detail || !seats) continue
    for (const seat of seats) {
      if (catalog.has(seat.id)) continue
      catalog.set(seat.id, catalogEntryFromSeat(detail, seat))
    }
  }
  return catalog
}

export async function loadReservationCatalog(deps: CatalogDeps): Promise<Map<number, CatalogSeatEntry>> {
  const roomsResponse = await deps.fetchRooms()
  const uniqueRooms: CatalogRoom[] = []
  const seen = new Set<number>()
  for (const room of Array.isArray(roomsResponse.items) ? roomsResponse.items : []) {
    if (seen.has(room.id)) continue
    seen.add(room.id)
    uniqueRooms.push(room)
  }
  const details = new Map<number, CatalogRoomDetail>()
  const seatsByRoom = new Map<number, CatalogSeat[]>()
  await Promise.all(uniqueRooms.map(async (room) => {
    const [detailResult, seatsResult] = await Promise.allSettled([
      deps.fetchRoomDetail(room.id),
      deps.fetchRoomSeats(room.id),
    ])
    if (detailResult.status === 'fulfilled' && detailResult.value) {
      details.set(room.id, detailResult.value)
    }
    if (seatsResult.status === 'fulfilled' && seatsResult.value && Array.isArray(seatsResult.value.items)) {
      seatsByRoom.set(room.id, seatsResult.value.items)
    }
  }))
  return buildCatalogFromRooms(uniqueRooms, details, seatsByRoom)
}

export function resolveReservationDisplay(
  reservationId: number,
  seatId: number,
  catalog: ReadonlyMap<number, CatalogSeatEntry>,
): ReservationDisplay {
  const entry = catalog.get(seatId)
  if (!entry) {
    return {
      mapped: false,
      seatNumber: null,
      roomName: null,
      building: null,
      floor: null,
      facilities: [],
      fallbackLabel: fallbackSeatLabel(reservationId),
      roomId: null,
    }
  }
  return {
    mapped: true,
    seatNumber: entry.seatNumber,
    roomName: entry.roomName,
    building: entry.building,
    floor: entry.floor,
    facilities: [...entry.facilities],
    fallbackLabel: null,
    roomId: entry.roomId,
  }
}
