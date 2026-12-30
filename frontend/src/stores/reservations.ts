import { computed, reactive } from 'vue'
import { ApiError } from '../api/client'
import { fetchAllRooms, fetchRoomDetail, fetchRoomSeats } from '../api/rooms'
import {
  cancelReservation,
  checkInReservation,
  checkOutReservation,
  createReservation,
  fetchOwnReservations,
  fetchReservation,
} from '../api/reservations'
import type { ReservationSummary, RoomDetail, RoomSeat } from '../api/types'
import type { ReservationCoordinator, CoordinatorState, CoordinatorStorage } from '../lib/reservationCoordinator'
import { canApplyRead, createReservationCoordinator, readStampOf } from '../lib/reservationCoordinator'
import { createReservationDataOrchestrator } from '../lib/reservationData'
import { IncompleteListError } from '../lib/dataFlow'
import {
  catalogEntryFromSeat,
  loadReservationCatalog,
  resolveReservationDisplay,
  type CatalogSeatEntry,
  type ReservationDisplay,
} from '../lib/reservationCatalog'
import {
  sortCurrentReservations,
  sortHistoryReservations,
  type ReservationLike,
} from '../lib/reservationState'
import { defaultSelection, toShanghaiISO } from '../lib/timeQuery'

function resolveStorage(): CoordinatorStorage | null {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return null
    return window.sessionStorage
  } catch {
    return null
  }
}

const coordinator: ReservationCoordinator = createReservationCoordinator({
  createReservation: (input) => createReservation(input),
  fetchOwnReservations: async () => (await fetchOwnReservations()).items,
  fetchReservation: (id) => fetchReservation(id),
  cancelReservation: (id) => cancelReservation(id),
  checkInReservation: (id) => checkInReservation(id),
  checkOutReservation: (id) => checkOutReservation(id),
  storage: resolveStorage(),
})

interface StoreState {
  coordinator: CoordinatorState
  reservations: ReservationSummary[]
  reservationsLoaded: boolean
  reservationsLoading: boolean
  reservationsError: string
  catalog: Map<number, CatalogSeatEntry>
  catalogStatus: 'idle' | 'loading' | 'ready' | 'error'
  reconciledFoundId: number | null
}

const store = reactive<StoreState>({
  coordinator: coordinator.getState(),
  reservations: [],
  reservationsLoaded: false,
  reservationsLoading: false,
  reservationsError: '',
  catalog: new Map<number, CatalogSeatEntry>(),
  catalogStatus: 'idle',
  reconciledFoundId: null,
})

let readSeq = 0
let catalogSeq = 0
let lastBoundAccount: number | null = null
let autoReconciledIntentId = ''

const orchestrator = createReservationDataOrchestrator(store, {
  onAccountReset: () => {
    readSeq += 1
    catalogSeq += 1
    store.catalog.clear()
    store.catalogStatus = 'idle'
    store.reconciledFoundId = null
  },
})

coordinator.subscribe((next) => {
  const previous = store.coordinator
  const wasPending = previous.createPhase === 'pending' || previous.createPhase === 'reconciling'
  store.coordinator = next
  orchestrator.handleCoordinator(next)
  if (next.createPhase === 'submitting' || next.createPhase === 'idle') {
    store.reconciledFoundId = null
  }
  if (wasPending && next.createPhase === 'accepted' && next.acceptedReservation) {
    store.reconciledFoundId = next.acceptedReservation.id
  }
})

function resetCatalog(): void {
  store.catalog.clear()
  store.catalogStatus = 'idle'
}

export function syncReservationAccount(accountId: number | null): void {
  if (lastBoundAccount === accountId && coordinator.getState().accountId === accountId) return
  lastBoundAccount = accountId
  autoReconciledIntentId = ''
  coordinator.bindAccount(accountId)
  if (accountId === null) {
    store.reservations = []
    store.reservationsLoaded = false
    store.reservationsError = ''
    resetCatalog()
    return
  }
  const state = coordinator.getState()
  if (state.createPhase === 'pending' && state.intent && state.intent.id !== autoReconciledIntentId) {
    autoReconciledIntentId = state.intent.id
    void coordinator.reconcileCreate()
  }
}

export async function loadOwnReservations(): Promise<void> {
  const stamp = readStampOf(coordinator.getState())
  if (stamp.accountId === null) return
  const token = ++readSeq
  orchestrator.beginLoad()
  try {
    const result = await fetchOwnReservations()
    if (token !== readSeq || !canApplyRead(stamp, coordinator.getState())) return
    orchestrator.applyLoadedList(result.items)
  } catch (error) {
    if (token !== readSeq || !canApplyRead(stamp, coordinator.getState())) return
    if (error instanceof ApiError && error.status === 401) return
    const incomplete = error instanceof IncompleteListError
      || (typeof error === 'object' && error !== null && 'code' in error
        && (error as { code?: unknown }).code === 'INCOMPLETE_LIST')
    orchestrator.applyLoadError(incomplete
      ? '本人预约列表读取不完整，请重试。'
      : '暂时无法加载本人预约，请稍后重试。')
  } finally {
    if (token === readSeq) store.reservationsLoading = false
  }
}

export async function ensureReservationCatalog(): Promise<void> {
  if (store.catalogStatus === 'loading' || store.catalogStatus === 'ready') return
  const stamp = readStampOf(coordinator.getState())
  if (stamp.accountId === null) return
  const token = ++catalogSeq
  store.catalogStatus = 'loading'
  const selection = defaultSelection(new Date())
  const startISO = toShanghaiISO(selection.date, selection.start)
  const endISO = toShanghaiISO(selection.date, selection.end)
  try {
    const catalog = await loadReservationCatalog({
      fetchRooms: () => fetchAllRooms({ start_time: startISO, end_time: endISO }),
      fetchRoomDetail: (roomId) => fetchRoomDetail(roomId),
      fetchRoomSeats: (roomId) => fetchRoomSeats(roomId, startISO, endISO),
    })
    const current = coordinator.getState()
    if (token !== catalogSeq || stamp.accountId !== current.accountId || stamp.generation !== current.generation) return
    store.catalog.clear()
    catalog.forEach((entry, seatId) => {
      store.catalog.set(seatId, entry)
    })
    store.catalogStatus = 'ready'
  } catch (error) {
    const current = coordinator.getState()
    if (token !== catalogSeq || stamp.accountId !== current.accountId || stamp.generation !== current.generation) return
    if (error instanceof ApiError && error.status === 401) return
    store.catalogStatus = 'error'
  }
}

export function rememberRoomSeats(room: Pick<RoomDetail, 'id' | 'name' | 'building' | 'floor'>, seats: Array<Pick<RoomSeat, 'id' | 'seat_number' | 'has_power' | 'is_window' | 'is_quiet'>>): void {
  for (const seat of seats) {
    if (store.catalog.has(seat.id)) continue
    store.catalog.set(seat.id, catalogEntryFromSeat(room, seat))
  }
}

export function displayForReservation(reservation: Pick<ReservationLike, 'id' | 'seat_id'>): ReservationDisplay {
  const result = resolveReservationDisplay(reservation.id, reservation.seat_id, store.catalog)
  if (!result.mapped && (store.catalogStatus === 'idle' || store.catalogStatus === 'loading')) {
    return { ...result, fallbackLabel: '座位信息加载中…' }
  }
  return result
}

const currentReservations = computed(() => sortCurrentReservations(store.reservations))
const historyReservations = computed(() => sortHistoryReservations(store.reservations))
const nextReservation = computed<ReservationSummary | null>(() => currentReservations.value[0] ?? null)

const createSubmitting = computed(() => store.coordinator.createPhase === 'submitting')
const actionSubmitting = computed(() => (
  store.coordinator.actionPhase === 'submitting' || store.coordinator.actionPhase === 'reconciling'
))
const writeLocked = computed(() => (
  createSubmitting.value
  || actionSubmitting.value
  || store.coordinator.createPhase === 'reconciling'
  || store.coordinator.actionPhase === 'pending'
))

export function useReservationStore() {
  return {
    store,
    coordinator,
    currentReservations,
    historyReservations,
    nextReservation,
    createSubmitting,
    actionSubmitting,
    writeLocked,
    displayFor: displayForReservation,
    loadOwnReservations,
    ensureCatalog: ensureReservationCatalog,
    rememberRoomSeats,
  }
}

export const reservationStore = store
export const reservationCoordinator = coordinator
