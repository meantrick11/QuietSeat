import { computed, onScopeDispose, ref, watch } from 'vue'
import { fetchRoomAvailability, fetchRoomDetail, fetchRoomSeats } from '../api/rooms'
import { fetchOwnReservations } from '../api/reservations'
import {
  countAvailableSeats,
  findOwnReservedSeats,
  isSeatSelectable,
  resolveSelectionAfterChange,
} from '../lib/seatState'
import { createRoomMapSession, type SessionDeps, type SessionInput, type SessionState } from '../lib/seatMapSession'
import { toShanghaiISO } from '../lib/timeQuery'

export interface RoomMapInput {
  roomId: number
  date: string
  start: string
  end: string
  power: boolean
  window: boolean
  quiet: boolean
}

function toFilters(input: SessionInput) {
  return {
    has_power: input.power ? true : undefined,
    is_window: input.window ? true : undefined,
    is_quiet: input.quiet ? true : undefined,
  }
}

function createDeps(): SessionDeps {
  return {
    fetchRoom: (input, signal) => fetchRoomDetail(input.roomId, signal),
    fetchSeats: (input, signal) => fetchRoomSeats(
      input.roomId,
      toShanghaiISO(input.date, input.start),
      toShanghaiISO(input.date, input.end),
      signal,
    ),
    fetchAvailability: (input, signal) => fetchRoomAvailability(
      input.roomId,
      toShanghaiISO(input.date, input.start),
      toShanghaiISO(input.date, input.end),
      toFilters(input),
      signal,
    ),
    fetchOwnReservations: (signal) => fetchOwnReservations(signal),
    countAvailable: (seats, filters, ownSeatIds) => countAvailableSeats(seats, filters, ownSeatIds),
    findOwnSeatIds: (reservations, seats, startISO, endISO) => findOwnReservedSeats(reservations, seats, startISO, endISO),
    resolveSelection: (currentId, seats, filters, ownSeatIds, timeChanged) => (
      resolveSelectionAfterChange(currentId, seats, filters, ownSeatIds, timeChanged)
    ),
    isSeatSelectable: (seat, filters, ownSeatIds) => isSeatSelectable(seat, filters, ownSeatIds),
  }
}

export function useRoomMapQuery(source: () => RoomMapInput) {
  let applyState: ((next: SessionState) => void) | null = null
  const session = createRoomMapSession(createDeps(), {
    maxAttempts: 2,
    onChange: (next) => {
      applyState?.(next)
    },
  })
  const state = ref<SessionState>(session.getState())
  applyState = (next) => {
    state.value = next
  }

  watch(() => JSON.stringify(source()), () => {
    void session.load(source())
  }, { immediate: true })

  onScopeDispose(() => {
    session.invalidate()
  })

  return {
    room: computed(() => state.value.room),
    seats: computed(() => state.value.seats),
    totalSeats: computed(() => state.value.totalSeats),
    availabilityCount: computed(() => state.value.availabilityCount),
    availabilityLoading: computed(() => state.value.loading && state.value.seats.length > 0),
    ownReservations: computed(() => state.value.ownReservations),
    ownSeatIds: computed(() => state.value.ownSeatIds),
    loading: computed(() => state.value.loading),
    refreshing: computed(() => state.value.refreshing),
    errorMessage: computed(() => state.value.errorMessage),
    notFound: computed(() => state.value.status === 'not-found'),
    selectedSeatId: computed(() => state.value.selectedSeatId),
    selectionBlocked: computed(() => state.value.selectionBlocked),
    toggleSeat: (seatId: number) => {
      session.toggleSeat(seatId)
    },
    clearSelection: () => {
      session.clearSelection()
    },
    reload: () => session.reload(),
  }
}
