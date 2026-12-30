export interface ReservationRecordLike {
  id: number
  seat_id: number
  start_time: string
  end_time: string
  status: string
  check_in_time: string | null
  check_out_time: string | null
  cancelled_at: string | null
  cancel_reason: string | null
  created_at: string
  updated_at: string
}

export interface ReservationDataState<T extends ReservationRecordLike = ReservationRecordLike> {
  reservations: T[]
  reservationsLoaded: boolean
  reservationsLoading: boolean
  reservationsError: string
}

export interface CoordinatorLikeState {
  accountId: number | null
  createPhase: string
  createReceiptSeq?: number
  acceptedReservation: ReservationRecordLike | null
  actionPhase: string
  actionReceiptSeq?: number
  actionReservation: ReservationRecordLike | null
}

export interface ReservationDataOrchestrator<T extends ReservationRecordLike = ReservationRecordLike> {
  handleCoordinator: (next: CoordinatorLikeState) => void
  beginLoad: () => void
  applyLoadedList: (items: T[]) => void
  applyLoadError: (message: string) => void
  applyReceipt: (record: T) => boolean
}

export interface OrchestratorOptions {
  onAccountReset?: () => void
}

function updatedAtMs(record: ReservationRecordLike): number {
  const ms = Date.parse(record.updated_at)
  return Number.isFinite(ms) ? ms : 0
}

function isTerminalStatus(status: string): boolean {
  return status === 'COMPLETED' || status === 'CANCELLED' || status === 'NO_SHOW'
}

function isForwardTransition(from: string, to: string): boolean {
  if (from === 'BOOKED') return to === 'CHECKED_IN' || to === 'CANCELLED' || to === 'NO_SHOW'
  if (from === 'CHECKED_IN') return to === 'COMPLETED'
  return false
}

function shouldReplace(existing: ReservationRecordLike, incoming: ReservationRecordLike): boolean {
  if (existing.status === incoming.status) {
    return updatedAtMs(incoming) > updatedAtMs(existing)
  }
  if (isTerminalStatus(existing.status)) return false
  const existingMs = updatedAtMs(existing)
  const incomingMs = updatedAtMs(incoming)
  if (incomingMs > existingMs) return true
  if (incomingMs < existingMs) return false
  return isForwardTransition(existing.status, incoming.status)
}

export function createReservationDataOrchestrator<T extends ReservationRecordLike>(
  state: ReservationDataState<T>,
  options: OrchestratorOptions = {},
): ReservationDataOrchestrator<T> {
  let currentAccountId: number | null = null
  let lastAppliedCreateSeq = 0
  let lastAppliedActionSeq = 0

  function resetForAccount(accountId: number | null): void {
    currentAccountId = accountId
    lastAppliedCreateSeq = 0
    lastAppliedActionSeq = 0
    state.reservations = []
    state.reservationsLoaded = false
    state.reservationsLoading = false
    state.reservationsError = ''
    options.onAccountReset?.()
  }

  function applyReceipt(record: T): boolean {
    const index = state.reservations.findIndex((item) => item.id === record.id)
    if (index < 0) {
      state.reservations = [...state.reservations, { ...record }]
      return true
    }
    const existing = state.reservations[index]
    if (!shouldReplace(existing, record)) return false
    const next = [...state.reservations]
    next.splice(index, 1, { ...record })
    state.reservations = next
    return true
  }

  function handleCoordinator(next: CoordinatorLikeState): void {
    if (next.accountId !== currentAccountId) {
      resetForAccount(next.accountId)
      return
    }
    const createSeq = Number(next.createReceiptSeq) || 0
    if (createSeq > lastAppliedCreateSeq && next.acceptedReservation) {
      lastAppliedCreateSeq = createSeq
      applyReceipt(next.acceptedReservation as T)
    }
    const actionSeq = Number(next.actionReceiptSeq) || 0
    if (actionSeq > lastAppliedActionSeq && next.actionReservation) {
      lastAppliedActionSeq = actionSeq
      applyReceipt(next.actionReservation as T)
    }
  }

  return {
    handleCoordinator,
    beginLoad() {
      state.reservationsLoading = true
      state.reservationsError = ''
    },
    applyLoadedList(items: T[]) {
      state.reservations = [...items]
      state.reservationsLoaded = true
      state.reservationsLoading = false
      state.reservationsError = ''
    },
    applyLoadError(message: string) {
      state.reservationsLoading = false
      state.reservationsError = message
    },
    applyReceipt,
  }
}
