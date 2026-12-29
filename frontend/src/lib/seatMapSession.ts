export type SessionSeatStatus = 'ACTIVE' | 'MAINTENANCE' | 'DISABLED'

export interface SessionSeat {
  id: number
  seat_number: string
  position_x: number
  position_y: number
  rotation: number
  has_power: boolean
  is_window: boolean
  is_quiet: boolean
  status: SessionSeatStatus
  available: boolean
}

export interface SessionSchedule {
  weekday: number
  open_time: string
  close_time: string
}

export interface SessionRoom {
  id: number
  name: string
  building: string
  floor: number
  description: string | null
  image_url: string | null
  layout_config: Record<string, unknown>
  schedule: SessionSchedule[]
  available_count: number | null
}

export interface SessionReservation {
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

export interface SessionInput {
  roomId: number
  date: string
  start: string
  end: string
  power: boolean
  window: boolean
  quiet: boolean
}

export interface SessionFilters {
  power: boolean
  window: boolean
  quiet: boolean
}

export interface SeatsResponseLike {
  items: SessionSeat[]
  total: number
  available_count: number
}

export interface SessionDeps {
  fetchRoom: (input: SessionInput, signal: AbortSignal) => Promise<SessionRoom>
  fetchSeats: (input: SessionInput, signal: AbortSignal) => Promise<SeatsResponseLike>
  fetchAvailability: (input: SessionInput, signal: AbortSignal) => Promise<{ available_count: number }>
  fetchOwnReservations: (signal: AbortSignal) => Promise<{ items: SessionReservation[]; total: number }>
  countAvailable: (seats: SessionSeat[], filters: SessionFilters, ownSeatIds: ReadonlySet<number>) => number
  findOwnSeatIds: (reservations: SessionReservation[], seats: SessionSeat[], startISO: string, endISO: string) => Set<number>
  resolveSelection: (
    currentId: number | null,
    seats: SessionSeat[],
    filters: SessionFilters,
    ownSeatIds: Set<number>,
    timeChanged: boolean,
  ) => number | null
  isSeatSelectable: (seat: SessionSeat, filters: SessionFilters, ownSeatIds: Set<number>) => boolean
}

export type SessionStatus = 'idle' | 'loading' | 'success' | 'error' | 'not-found'

export interface SessionState {
  status: SessionStatus
  loading: boolean
  refreshing: boolean
  errorMessage: string
  room: SessionRoom | null
  seats: SessionSeat[]
  totalSeats: number
  availabilityCount: number | null
  ownReservations: SessionReservation[]
  ownSeatIds: Set<number>
  selectedSeatId: number | null
  selectionBlocked: boolean
  lastInput: SessionInput | null
}

export interface SessionOptions {
  maxAttempts?: number
  onChange?: (state: SessionState) => void
}

export interface RoomMapSession {
  load: (input: SessionInput) => Promise<SessionState>
  reload: () => Promise<SessionState>
  toggleSeat: (seatId: number) => void
  clearSelection: () => void
  getState: () => SessionState
  invalidate: () => void
}

function filtersOf(input: SessionInput): SessionFilters {
  return { power: input.power, window: input.window, quiet: input.quiet }
}

function isoOf(input: SessionInput, time: string): string {
  return `${input.date}T${time}:00+08:00`
}

function sameTime(a: SessionInput, b: SessionInput): boolean {
  return a.roomId === b.roomId && a.date === b.date && a.start === b.start && a.end === b.end
}

function errorStatus(error: unknown): number {
  if (typeof error === 'object' && error !== null && 'status' in error) {
    return Number((error as { status?: unknown }).status) || 0
  }
  return 0
}

function isAbort(error: unknown): boolean {
  return typeof error === 'object' && error !== null && 'name' in error
    && (error as { name?: unknown }).name === 'AbortError'
}

export function createRoomMapSession(deps: SessionDeps, options: SessionOptions = {}): RoomMapSession {
  const maxAttempts = Math.max(1, Math.floor(options.maxAttempts ?? 2))
  let version = 0
  let activeController: AbortController | null = null
  let lastLoadedInput: SessionInput | null = null
  const state: SessionState = {
    status: 'idle',
    loading: false,
    refreshing: false,
    errorMessage: '',
    room: null,
    seats: [],
    totalSeats: 0,
    availabilityCount: null,
    ownReservations: [],
    ownSeatIds: new Set(),
    selectedSeatId: null,
    selectionBlocked: true,
    lastInput: null,
  }

  function snapshot(): SessionState {
    return {
      ...state,
      seats: [...state.seats],
      ownReservations: [...state.ownReservations],
      ownSeatIds: new Set(state.ownSeatIds),
      lastInput: state.lastInput ? { ...state.lastInput } : null,
    }
  }

  function emit(): void {
    state.selectionBlocked = state.loading || state.refreshing || state.status !== 'success'
    options.onChange?.(snapshot())
  }

  function clearDynamic(preserveRoom: SessionRoom | null = null, preserveTotal = 0): void {
    state.room = preserveRoom
    state.seats = []
    state.totalSeats = preserveTotal
    state.availabilityCount = null
    state.ownReservations = []
    state.ownSeatIds = new Set()
    state.selectedSeatId = null
  }

  function handleFailure(error: unknown): void {
    const status = errorStatus(error)
    state.loading = false
    state.refreshing = false
    lastLoadedInput = null
    if (status === 404) {
      state.status = 'not-found'
      state.errorMessage = ''
      clearDynamic()
      return
    }
    state.status = 'error'
    if (status === 401) state.errorMessage = '登录状态已失效，请重新登录。'
    else if (status === 422) state.errorMessage = '查询参数不符合要求，请调整日期与时段后重试。'
    else state.errorMessage = '网络或服务暂时不可用，无法加载座位信息，请稍后重试。'
    clearDynamic(state.room, state.totalSeats)
  }

  async function load(input: SessionInput): Promise<SessionState> {
    const myVersion = ++version
    if (activeController) activeController.abort()
    const controller = new AbortController()
    activeController = controller
    const requestInput: SessionInput = { ...input }
    state.lastInput = requestInput

    if (!Number.isInteger(requestInput.roomId) || requestInput.roomId <= 0) {
      state.loading = false
      state.refreshing = false
      state.status = 'not-found'
      state.errorMessage = ''
      lastLoadedInput = null
      clearDynamic()
      emit()
      return snapshot()
    }

    const previousLoaded = lastLoadedInput
    const timeChanged = previousLoaded !== null && !sameTime(previousLoaded, requestInput)
    const previousRoom = state.room && state.room.id === requestInput.roomId ? state.room : null
    const keepLayout = state.status === 'success' && previousRoom !== null && state.seats.length > 0

    state.loading = true
    state.refreshing = keepLayout
    state.errorMessage = ''
    state.status = 'loading'
    if (timeChanged) state.selectedSeatId = null
    if (!keepLayout) clearDynamic()
    emit()

    const filters = filtersOf(requestInput)
    const startISO = isoOf(requestInput, requestInput.start)
    const endISO = isoOf(requestInput, requestInput.end)

    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      if (myVersion !== version || controller.signal.aborted) return snapshot()
      try {
        const [room, seatResponse, availability, reservations] = await Promise.all([
          deps.fetchRoom(requestInput, controller.signal),
          deps.fetchSeats(requestInput, controller.signal),
          deps.fetchAvailability(requestInput, controller.signal),
          deps.fetchOwnReservations(controller.signal),
        ])
        if (myVersion !== version || controller.signal.aborted) return snapshot()

        const ownSeatIds = deps.findOwnSeatIds(reservations.items, seatResponse.items, startISO, endISO)
        const ownAvailableConflict = seatResponse.items.some(
          (seat) => ownSeatIds.has(seat.id) && seat.available,
        )
        const clientCount = deps.countAvailable(seatResponse.items, filters, ownSeatIds)
        const consistent = seatResponse.total === seatResponse.items.length
          && !ownAvailableConflict
          && clientCount === availability.available_count
        if (!consistent) {
          if (attempt < maxAttempts) continue
          state.loading = false
          state.refreshing = false
          state.status = 'error'
          state.errorMessage = '座位状态正在变化，暂时无法确认最新余座，请重新加载。'
          clearDynamic(room, seatResponse.total)
          lastLoadedInput = null
          emit()
          return snapshot()
        }

        const resolvedSelection = deps.resolveSelection(
          state.selectedSeatId,
          seatResponse.items,
          filters,
          ownSeatIds,
          timeChanged,
        )
        state.room = room
        state.seats = seatResponse.items
        state.totalSeats = seatResponse.total
        state.availabilityCount = availability.available_count
        state.ownReservations = reservations.items
        state.ownSeatIds = ownSeatIds
        state.selectedSeatId = resolvedSelection
        lastLoadedInput = { ...requestInput }
        state.status = 'success'
        state.loading = false
        state.refreshing = false
        emit()
        return snapshot()
      } catch (error) {
        if (myVersion !== version || controller.signal.aborted || isAbort(error)) return snapshot()
        handleFailure(error)
        emit()
        return snapshot()
      }
    }
    return snapshot()
  }

  function reload(): Promise<SessionState> {
    if (!state.lastInput) return Promise.resolve(snapshot())
    return load(state.lastInput)
  }

  function toggleSeat(seatId: number): void {
    if (state.selectionBlocked || state.status !== 'success' || !state.lastInput) return
    if (state.selectedSeatId === seatId) {
      state.selectedSeatId = null
      emit()
      return
    }
    const seat = state.seats.find((item) => item.id === seatId)
    if (!seat || !deps.isSeatSelectable(seat, filtersOf(state.lastInput), state.ownSeatIds)) return
    state.selectedSeatId = seatId
    emit()
  }

  function clearSelection(): void {
    if (state.selectedSeatId === null) return
    state.selectedSeatId = null
    emit()
  }

  function invalidate(): void {
    version += 1
    if (activeController) {
      activeController.abort()
      activeController = null
    }
  }

  return {
    load,
    reload,
    toggleSeat,
    clearSelection,
    getState: snapshot,
    invalidate,
  }
}
