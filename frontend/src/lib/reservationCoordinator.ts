export interface ReservationLike {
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

export type ReservationErrorKind =
  | 'invalid-credentials'
  | 'unauthorized'
  | 'restricted'
  | 'account-disabled'
  | 'not-found'
  | 'validation'
  | 'seat-conflict'
  | 'user-conflict'
  | 'quota-exceeded'
  | 'state-conflict'
  | 'unknown-conflict'
  | 'network'
  | 'server'
  | 'unknown'

function errorStatusValue(error: unknown): number {
  if (typeof error === 'object' && error !== null && 'status' in error) {
    const value = Number((error as { status?: unknown }).status)
    return Number.isFinite(value) ? value : 0
  }
  return 0
}

function errorCodeValue(error: unknown): string {
  if (typeof error === 'object' && error !== null && 'code' in error) {
    const value = (error as { code?: unknown }).code
    return typeof value === 'string' ? value : ''
  }
  return ''
}

function classifyError(status: number, code: string): ReservationErrorKind {
  if (status === 401) return code === 'INVALID_CREDENTIALS' ? 'invalid-credentials' : 'unauthorized'
  if (status === 403) {
    if (code === 'ACCOUNT_RESTRICTED') return 'restricted'
    if (code === 'ACCOUNT_DISABLED') return 'account-disabled'
    return 'restricted'
  }
  if (status === 404) return 'not-found'
  if (status === 422) return 'validation'
  if (status === 409) {
    if (code === 'SEAT_TIME_CONFLICT') return 'seat-conflict'
    if (code === 'USER_TIME_CONFLICT') return 'user-conflict'
    if (code === 'DAILY_QUOTA_EXCEEDED') return 'quota-exceeded'
    if (code === 'RESERVATION_STATE_CONFLICT') return 'state-conflict'
    return 'unknown-conflict'
  }
  if (status === 0) return 'network'
  if (status >= 500) return 'server'
  return 'unknown'
}

function isDefiniteRejection(status: number): boolean {
  return status >= 400 && status < 500
}

function isReservationPayload(value: unknown): value is ReservationLike {
  if (typeof value !== 'object' || value === null) return false
  const item = value as Record<string, unknown>
  return typeof item.id === 'number' && Number.isInteger(item.id) && item.id > 0
    && typeof item.seat_id === 'number' && Number.isInteger(item.seat_id) && item.seat_id > 0
    && typeof item.start_time === 'string'
    && typeof item.end_time === 'string'
    && typeof item.status === 'string'
    && typeof item.created_at === 'string'
    && typeof item.updated_at === 'string'
}

export interface CoordinatorStorage {
  getItem: (key: string) => string | null
  setItem: (key: string, value: string) => void
  removeItem: (key: string) => void
}

export interface ReadStamp {
  accountId: number | null
  generation: number
  dataVersion: number
}

export function readStampOf(state: CoordinatorState): ReadStamp {
  return { accountId: state.accountId, generation: state.generation, dataVersion: state.dataVersion }
}

export function canApplyRead(start: ReadStamp, current: CoordinatorState): boolean {
  return start.accountId === current.accountId
    && start.generation === current.generation
    && start.dataVersion === current.dataVersion
}

export interface CoordinatorDeps {
  createReservation: (input: { seat_id: number; start_time: string; end_time: string }) => Promise<ReservationLike>
  fetchOwnReservations: () => Promise<ReservationLike[]>
  fetchReservation: (id: number) => Promise<ReservationLike>
  cancelReservation: (id: number) => Promise<ReservationLike>
  checkInReservation: (id: number) => Promise<ReservationLike>
  checkOutReservation: (id: number) => Promise<ReservationLike>
  storage?: CoordinatorStorage | null
  now?: () => number
}

export interface ReservationIntent {
  id: string
  accountId: number
  seatId: number
  roomId: number
  startISO: string
  endISO: string
  baselineIds: number[]
  createdAt: number
}

export type ReservationActionKind = 'cancel' | 'check-in' | 'check-out'

export interface PendingAction {
  accountId: number
  reservationId: number
  kind: ReservationActionKind
}

export type CreatePhase = 'idle' | 'submitting' | 'accepted' | 'rejected' | 'reconciling' | 'pending'
export type CreateRecovery = ReservationErrorKind | 'none' | 'storage-error'
export type ActionPhase = 'idle' | 'submitting' | 'reconciling' | 'done' | 'pending' | 'failed'
export type ActionRecovery = ReservationErrorKind | 'none'

export interface CoordinatorState {
  accountId: number | null
  generation: number
  dataVersion: number
  createPhase: CreatePhase
  createRecovery: CreateRecovery
  createMessage: string
  intent: ReservationIntent | null
  acceptedReservation: ReservationLike | null
  createReceiptSeq: number
  actionPhase: ActionPhase
  actionKey: string | null
  actionRecovery: ActionRecovery
  actionMessage: string
  actionReservation: ReservationLike | null
  actionReceiptSeq: number
  pendingAction: PendingAction | null
}

export interface CreateReservationInput {
  seatId: number
  roomId: number
  startISO: string
  endISO: string
  baselineIds?: number[]
}

export const PENDING_INTENT_STORAGE_KEY = 'quietseat.pending.reservation.intent.v1'
const PENDING_MESSAGE = '暂未收到提交结果，请核对我的预约，避免重复提交。'
const RESTORED_MESSAGE = '存在待核对的预约提交，请只读核对本人预约。'
const ACTION_PENDING_MESSAGE = '操作结果待核对，请只读刷新查看最新预约状态。'
const ACTION_NOT_CONFIRMED_MESSAGE = '服务端尚未确认该操作，仍待核对，可继续查询。'
const STORAGE_MESSAGE = '无法可靠保存待核对信息，本次预约未提交，请检查浏览器存储设置后重试。'

function statusDisplay(status: string): string {
  switch (status) {
    case 'BOOKED': return '待签到'
    case 'CHECKED_IN': return '已签到'
    case 'COMPLETED': return '已完成'
    case 'CANCELLED': return '已取消'
    case 'NO_SHOW': return '已违约'
    default: return '待核对'
  }
}

function actionDisplay(kind: ReservationActionKind): string {
  if (kind === 'cancel') return '取消'
  if (kind === 'check-in') return '签到'
  return '提前结束'
}

function isActionConfirmed(kind: ReservationActionKind, updated: ReservationLike): boolean {
  if (kind === 'cancel') return updated.status === 'CANCELLED'
  if (kind === 'check-in') {
    return updated.status === 'CHECKED_IN'
      || (updated.status === 'COMPLETED' && updated.check_in_time !== null)
  }
  return updated.status === 'COMPLETED'
}

function originalStatusFor(kind: ReservationActionKind): string {
  return kind === 'check-out' ? 'CHECKED_IN' : 'BOOKED'
}

function createMessageFor(kind: ReservationErrorKind): string {
  switch (kind) {
    case 'seat-conflict':
      return '座位刚被预约，已为你保留日期、时段与筛选。请重新选座。'
    case 'user-conflict':
      return '当前账号在该时段已有其他预约，请查看我的预约或调整时段。'
    case 'quota-exceeded':
      return '当日累计预约时长已达 8 小时上限，请缩短时段或更换日期。'
    case 'state-conflict':
      return '预约状态已变化，请刷新最新状态后重试。'
    case 'restricted':
      return '当前账号处于违约限制期，暂不能创建预约。'
    case 'account-disabled':
      return '当前账号暂不可用，请联系空间管理员。'
    case 'unauthorized':
    case 'invalid-credentials':
      return '登录状态已失效，请重新登录。'
    case 'not-found':
      return '所选座位或房间不存在或已停用，请刷新后重新选择。'
    case 'validation':
      return '预约时间或参数不符合要求，请调整日期与时段后重试。'
    case 'unknown-conflict':
      return '提交发生冲突，请刷新本人预约后重试。'
    default:
      return '暂时无法确认预约结果，请稍后重试。'
  }
}

function actionMessageFor(kind: ReservationErrorKind): string {
  switch (kind) {
    case 'state-conflict':
      return '预约状态已变化或服务端尚未允许该操作，已刷新最新状态。'
    case 'not-found':
      return '预约不存在或已失效。'
    case 'restricted':
      return '当前账号处于违约限制期，暂不能执行该操作。'
    case 'account-disabled':
      return '当前账号暂不可用，请联系空间管理员。'
    case 'unauthorized':
    case 'invalid-credentials':
      return '登录状态已失效，请重新登录。'
    case 'validation':
      return '服务端未允许该操作，可能尚未到可操作时间或状态已变化，已刷新最新状态。'
    case 'unknown-conflict':
      return '操作发生冲突，请刷新最新状态后重试。'
    default:
      return '操作未能完成，请刷新最新状态后重试。'
  }
}

function readStoredIntent(storage: CoordinatorStorage | null | undefined): ReservationIntent | null {
  if (!storage) return null
  let raw: string | null = null
  try {
    raw = storage.getItem(PENDING_INTENT_STORAGE_KEY)
  } catch {
    return null
  }
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as Record<string, unknown>
    if (!parsed || typeof parsed !== 'object') return null
    const accountId = Number(parsed.accountId)
    const seatId = Number(parsed.seatId)
    const roomId = Number(parsed.roomId)
    const startISO = parsed.startISO
    const endISO = parsed.endISO
    const id = parsed.id
    const createdAt = Number(parsed.createdAt)
    const baselineIds = parsed.baselineIds
    if (!Number.isInteger(accountId) || accountId <= 0) return null
    if (!Number.isInteger(seatId) || seatId <= 0) return null
    if (!Number.isInteger(roomId) || roomId <= 0) return null
    if (typeof startISO !== 'string' || !Number.isFinite(Date.parse(startISO))) return null
    if (typeof endISO !== 'string' || !Number.isFinite(Date.parse(endISO))) return null
    if (Date.parse(endISO) <= Date.parse(startISO)) return null
    if (typeof id !== 'string' || !id) return null
    if (!Number.isFinite(createdAt)) return null
    if (!Array.isArray(baselineIds) || !baselineIds.every((value) => Number.isInteger(value) && value > 0)) return null
    return {
      id,
      accountId,
      seatId,
      roomId,
      startISO,
      endISO,
      baselineIds: [...new Set(baselineIds as number[])],
      createdAt,
    }
  } catch {
    return null
  }
}

function matchesIntent(reservation: ReservationLike, intent: ReservationIntent): boolean {
  if (reservation.seat_id !== intent.seatId) return false
  if (intent.baselineIds.includes(reservation.id)) return false
  if (reservation.status === 'CANCELLED') return false
  if (Date.parse(reservation.start_time) !== Date.parse(intent.startISO)) return false
  if (Date.parse(reservation.end_time) !== Date.parse(intent.endISO)) return false
  return true
}

export interface ReservationCoordinator {
  getState: () => CoordinatorState
  subscribe: (listener: (state: CoordinatorState) => void) => () => void
  bindAccount: (accountId: number | null) => CoordinatorState
  create: (input: CreateReservationInput) => Promise<CoordinatorState>
  reconcileCreate: () => Promise<CoordinatorState>
  abandonCreate: () => CoordinatorState
  performAction: (kind: ReservationActionKind, reservationId: number) => Promise<CoordinatorState>
  reconcileAction: () => Promise<CoordinatorState>
  abandonAction: () => CoordinatorState
}

export function createReservationCoordinator(deps: CoordinatorDeps): ReservationCoordinator {
  const storage = deps.storage ?? null
  const now = deps.now ?? (() => Date.now())
  const listeners = new Set<(state: CoordinatorState) => void>()
  let intentCounter = 0
  let readToken = 0
  let actionSeq = 0
  let receiptCounter = 0
  let generation = 0
  let createInFlight: Promise<CoordinatorState> | null = null
  const state: CoordinatorState = {
    accountId: null,
    generation: 0,
    dataVersion: 0,
    createPhase: 'idle',
    createRecovery: 'none',
    createMessage: '',
    intent: null,
    acceptedReservation: null,
    createReceiptSeq: 0,
    actionPhase: 'idle',
    actionKey: null,
    actionRecovery: 'none',
    actionMessage: '',
    actionReservation: null,
    actionReceiptSeq: 0,
    pendingAction: null,
  }

  function snapshot(): CoordinatorState {
    return {
      ...state,
      intent: state.intent ? { ...state.intent, baselineIds: [...state.intent.baselineIds] } : null,
      acceptedReservation: state.acceptedReservation ? { ...state.acceptedReservation } : null,
      actionReservation: state.actionReservation ? { ...state.actionReservation } : null,
      pendingAction: state.pendingAction ? { ...state.pendingAction } : null,
    }
  }

  function emit(): void {
    state.generation = generation
    const next = snapshot()
    listeners.forEach((listener) => listener(next))
  }

  function persistIntent(intent: ReservationIntent): boolean {
    if (!storage) return false
    try {
      const clean = {
        id: intent.id,
        accountId: intent.accountId,
        seatId: intent.seatId,
        roomId: intent.roomId,
        startISO: intent.startISO,
        endISO: intent.endISO,
        baselineIds: [...new Set(intent.baselineIds)],
        createdAt: intent.createdAt,
      }
      const payload = JSON.stringify(clean)
      storage.setItem(PENDING_INTENT_STORAGE_KEY, payload)
      const stored = storage.getItem(PENDING_INTENT_STORAGE_KEY)
      if (!stored) return false
      const parsed = JSON.parse(stored) as Record<string, unknown>
      return parsed.id === intent.id && Number(parsed.accountId) === intent.accountId
    } catch {
      return false
    }
  }

  function clearStoredIntent(): void {
    if (!storage) return
    try {
      storage.removeItem(PENDING_INTENT_STORAGE_KEY)
    } catch {
      // 忽略存储不可用
    }
  }

  function resetTransient(): void {
    state.createPhase = 'idle'
    state.createRecovery = 'none'
    state.createMessage = ''
    state.intent = null
    state.acceptedReservation = null
    state.createReceiptSeq = 0
    state.actionPhase = 'idle'
    state.actionKey = null
    state.actionRecovery = 'none'
    state.actionMessage = ''
    state.actionReservation = null
    state.actionReceiptSeq = 0
    state.pendingAction = null
  }

  function bindAccount(accountId: number | null): CoordinatorState {
    if (accountId === null) {
      if (state.accountId !== null) {
        generation += 1
        readToken += 1
        actionSeq += 1
        createInFlight = null
        state.accountId = null
        resetTransient()
        clearStoredIntent()
        state.dataVersion += 1
        emit()
      }
      return snapshot()
    }
    if (state.accountId === accountId) return snapshot()

    const switching = state.accountId !== null && state.accountId !== accountId
    generation += 1
    readToken += 1
    actionSeq += 1
    createInFlight = null
    state.accountId = accountId
    resetTransient()
    state.dataVersion += 1

    if (switching) {
      clearStoredIntent()
      emit()
      return snapshot()
    }

    const stored = readStoredIntent(storage)
    if (stored) {
      if (stored.accountId === accountId) {
        state.intent = stored
        state.createPhase = 'pending'
        state.createMessage = RESTORED_MESSAGE
      } else {
        clearStoredIntent()
      }
    }
    emit()
    return snapshot()
  }

  async function runCreate(input: CreateReservationInput): Promise<CoordinatorState> {
    const accountId = state.accountId
    if (accountId === null) {
      state.createPhase = 'rejected'
      state.createRecovery = 'unauthorized'
      state.createMessage = createMessageFor('unauthorized')
      emit()
      return snapshot()
    }
    if (state.createPhase === 'submitting' || state.createPhase === 'reconciling') return snapshot()
    if (state.actionPhase === 'submitting' || state.actionPhase === 'reconciling') return snapshot()
    if (state.intent !== null) return snapshot()
    if (!storage) {
      state.createPhase = 'rejected'
      state.createRecovery = 'storage-error'
      state.createMessage = STORAGE_MESSAGE
      emit()
      return snapshot()
    }

    const myGeneration = generation
    state.createPhase = 'submitting'
    state.createRecovery = 'none'
    state.createMessage = ''
    state.acceptedReservation = null
    emit()

    let baselineIds = input.baselineIds
    if (!baselineIds) {
      try {
        const existing = await deps.fetchOwnReservations()
        if (myGeneration !== generation || state.accountId !== accountId) return snapshot()
        if (!Array.isArray(existing)) throw new Error('invalid reservations')
        baselineIds = existing.filter(isReservationPayload).map((item) => item.id)
      } catch (error) {
        if (myGeneration !== generation || state.accountId !== accountId) return snapshot()
        const kind = classifyError(errorStatusValue(error), errorCodeValue(error))
        if (isDefiniteRejection(errorStatusValue(error))) {
          state.createPhase = 'rejected'
          state.createRecovery = kind
          state.createMessage = createMessageFor(kind)
        } else {
          state.createPhase = 'rejected'
          state.createRecovery = 'none'
          state.createMessage = '暂时无法确认现有预约，请稍后重试。'
        }
        emit()
        return snapshot()
      }
    }
    if (myGeneration !== generation || state.accountId !== accountId) return snapshot()

    intentCounter += 1
    const intent: ReservationIntent = {
      id: `${accountId}-${now()}-${intentCounter}`,
      accountId,
      seatId: input.seatId,
      roomId: input.roomId,
      startISO: input.startISO,
      endISO: input.endISO,
      baselineIds: [...new Set(baselineIds)],
      createdAt: now(),
    }
    if (!persistIntent(intent)) {
      clearStoredIntent()
      state.intent = null
      state.createPhase = 'rejected'
      state.createRecovery = 'storage-error'
      state.createMessage = STORAGE_MESSAGE
      emit()
      return snapshot()
    }
    state.intent = intent
    emit()

    try {
      const created = await deps.createReservation({
        seat_id: input.seatId,
        start_time: input.startISO,
        end_time: input.endISO,
      })
      if (myGeneration !== generation || state.accountId !== accountId || state.intent?.id !== intent.id) {
        return snapshot()
      }
      if (!isReservationPayload(created)) {
        state.createPhase = 'pending'
        state.createMessage = PENDING_MESSAGE
        emit()
        return snapshot()
      }
      clearStoredIntent()
      state.intent = null
      state.acceptedReservation = created
      state.createPhase = 'accepted'
      state.createRecovery = 'none'
      state.createMessage = ''
      state.createReceiptSeq = ++receiptCounter
      state.dataVersion += 1
      emit()
      return snapshot()
    } catch (error) {
      if (myGeneration !== generation || state.accountId !== accountId || state.intent?.id !== intent.id) {
        return snapshot()
      }
      const status = errorStatusValue(error)
      if (isDefiniteRejection(status)) {
        const kind = classifyError(status, errorCodeValue(error))
        clearStoredIntent()
        state.intent = null
        state.createPhase = 'rejected'
        state.createRecovery = kind
        state.createMessage = createMessageFor(kind)
        emit()
        return snapshot()
      }
      state.createPhase = 'pending'
      state.createRecovery = 'none'
      state.createMessage = PENDING_MESSAGE
      emit()
      return snapshot()
    }
  }

  async function reconcileCreate(): Promise<CoordinatorState> {
    const intent = state.intent
    const accountId = state.accountId
    if (!intent || accountId === null || intent.accountId !== accountId) return snapshot()
    if (state.createPhase !== 'pending' && state.createPhase !== 'reconciling') return snapshot()
    if (state.createPhase === 'reconciling') return snapshot()

    const myGeneration = generation
    const token = ++readToken
    state.createPhase = 'reconciling'
    state.createMessage = '正在只读核对本人预约…'
    emit()

    try {
      const items = await deps.fetchOwnReservations()
      if (token !== readToken || myGeneration !== generation || state.accountId !== accountId) return snapshot()
      if (state.intent?.id !== intent.id) return snapshot()
      const valid = Array.isArray(items) ? items.filter(isReservationPayload) : []
      const matches = valid.filter((item) => matchesIntent(item, intent))
      if (matches.length === 1) {
        clearStoredIntent()
        state.intent = null
        state.acceptedReservation = matches[0]
        state.createPhase = 'accepted'
        state.createRecovery = 'none'
        state.createMessage = ''
        state.createReceiptSeq = ++receiptCounter
        state.dataVersion += 1
      } else if (matches.length === 0) {
        state.createPhase = 'pending'
        state.createMessage = '暂未找到匹配预约，仍待核对，请勿重复提交。'
      } else {
        state.createPhase = 'pending'
        state.createMessage = '找到多条疑似预约，请核对后再处理。'
      }
      emit()
      return snapshot()
    } catch (error) {
      if (token !== readToken || myGeneration !== generation || state.accountId !== accountId) return snapshot()
      if (state.intent?.id !== intent.id) return snapshot()
      state.createPhase = 'pending'
      const status = errorStatusValue(error)
      state.createMessage = status === 401
        ? '登录状态已失效，重新登录后再核对。'
        : '读取本人预约失败，仍待核对，请稍后重试。'
      emit()
      return snapshot()
    }
  }

  function create(input: CreateReservationInput): Promise<CoordinatorState> {
    if (state.createPhase === 'submitting' || state.createPhase === 'reconciling'
      || state.actionPhase === 'submitting' || state.actionPhase === 'reconciling'
      || state.intent !== null) {
      return createInFlight ?? Promise.resolve(snapshot())
    }
    const promise = runCreate(input)
    createInFlight = promise
    void promise.finally(() => {
      if (createInFlight === promise) createInFlight = null
    })
    return promise
  }

  function abandonCreate(): CoordinatorState {
    if (state.createPhase !== 'pending') return snapshot()
    readToken += 1
    clearStoredIntent()
    state.intent = null
    state.createPhase = 'idle'
    state.createRecovery = 'none'
    state.createMessage = ''
    emit()
    return snapshot()
  }

  function actionCall(kind: ReservationActionKind, id: number): Promise<ReservationLike> {
    if (kind === 'cancel') return deps.cancelReservation(id)
    if (kind === 'check-in') return deps.checkInReservation(id)
    return deps.checkOutReservation(id)
  }

  async function performAction(kind: ReservationActionKind, reservationId: number): Promise<CoordinatorState> {
    const accountId = state.accountId
    if (accountId === null) {
      state.actionPhase = 'failed'
      state.actionRecovery = 'unauthorized'
      state.actionMessage = actionMessageFor('unauthorized')
      emit()
      return snapshot()
    }
    if (state.actionPhase === 'submitting' || state.actionPhase === 'reconciling') return snapshot()
    if (state.actionPhase === 'pending') return snapshot()
    if (state.createPhase === 'submitting' || state.createPhase === 'reconciling') return snapshot()

    const myGeneration = generation
    const attempt = ++actionSeq
    state.actionPhase = 'submitting'
    state.actionKey = `${kind}:${reservationId}`
    state.actionRecovery = 'none'
    state.actionMessage = ''
    state.actionReservation = null
    state.pendingAction = null
    emit()

    try {
      const updated = await actionCall(kind, reservationId)
      if (attempt !== actionSeq || myGeneration !== generation || state.accountId !== accountId) return snapshot()
      if (!isReservationPayload(updated)) {
        state.actionPhase = 'pending'
        state.pendingAction = { accountId, reservationId, kind }
        state.actionMessage = ACTION_PENDING_MESSAGE
        emit()
        return snapshot()
      }
      state.actionReservation = updated
      state.actionPhase = 'done'
      state.actionKey = null
      state.actionRecovery = 'none'
      state.actionMessage = ''
      state.pendingAction = null
      state.actionReceiptSeq = ++receiptCounter
      state.dataVersion += 1
      emit()
      return snapshot()
    } catch (error) {
      if (attempt !== actionSeq || myGeneration !== generation || state.accountId !== accountId) return snapshot()
      const status = errorStatusValue(error)
      if (isDefiniteRejection(status)) {
        const kindError = classifyError(status, errorCodeValue(error))
        state.actionPhase = 'failed'
        state.actionKey = null
        state.actionRecovery = kindError
        state.actionMessage = actionMessageFor(kindError)
        state.pendingAction = null
        emit()
        return snapshot()
      }
      state.actionPhase = 'pending'
      state.actionKey = `${kind}:${reservationId}`
      state.pendingAction = { accountId, reservationId, kind }
      state.actionRecovery = 'none'
      state.actionMessage = ACTION_PENDING_MESSAGE
      emit()
      return snapshot()
    }
  }

  async function reconcileAction(): Promise<CoordinatorState> {
    const pending = state.pendingAction
    const accountId = state.accountId
    if (!pending || accountId === null || pending.accountId !== accountId) return snapshot()
    if (state.actionPhase !== 'pending' && state.actionPhase !== 'reconciling') return snapshot()
    if (state.actionPhase === 'reconciling') return snapshot()

    const myGeneration = generation
    const attempt = ++actionSeq
    state.actionPhase = 'reconciling'
    state.actionMessage = '正在只读核对最新预约状态…'
    emit()

    try {
      const updated = await deps.fetchReservation(pending.reservationId)
      if (attempt !== actionSeq || myGeneration !== generation || state.accountId !== accountId) return snapshot()
      if (!isReservationPayload(updated)) {
        state.actionReservation = null
        state.actionPhase = 'pending'
        state.actionMessage = '读取结果无法确认，仍待核对，请稍后重试。'
        emit()
        return snapshot()
      }
      if (isActionConfirmed(pending.kind, updated)) {
        state.actionReservation = updated
        state.actionPhase = 'done'
        state.actionKey = null
        state.actionRecovery = 'none'
        state.actionMessage = '已核对最新预约状态。'
        state.pendingAction = null
        state.actionReceiptSeq = ++receiptCounter
        state.dataVersion += 1
        emit()
        return snapshot()
      }
      if (updated.status === originalStatusFor(pending.kind)) {
        state.actionReservation = null
        state.actionPhase = 'pending'
        state.actionKey = `${pending.kind}:${pending.reservationId}`
        state.actionRecovery = 'none'
        state.actionMessage = ACTION_NOT_CONFIRMED_MESSAGE
        emit()
        return snapshot()
      }
      state.actionReservation = updated
      state.actionPhase = 'failed'
      state.actionKey = null
      state.actionRecovery = 'state-conflict'
      state.actionMessage = `预约当前状态为「${statusDisplay(updated.status)}」，${actionDisplay(pending.kind)}未生效。`
      state.pendingAction = null
      state.actionReceiptSeq = ++receiptCounter
      state.dataVersion += 1
      emit()
      return snapshot()
    } catch (error) {
      if (attempt !== actionSeq || myGeneration !== generation || state.accountId !== accountId) return snapshot()
      const status = errorStatusValue(error)
      if (isDefiniteRejection(status)) {
        const kindError = classifyError(status, errorCodeValue(error))
        state.actionPhase = 'failed'
        state.actionKey = null
        state.actionRecovery = kindError
        state.actionMessage = status === 404
          ? '预约不存在或已失效，请刷新列表。'
          : actionMessageFor(kindError)
        state.pendingAction = null
        emit()
        return snapshot()
      }
      state.actionPhase = 'pending'
      state.actionMessage = '读取最新预约失败，仍待核对，请稍后重试。'
      emit()
      return snapshot()
    }
  }

  function abandonAction(): CoordinatorState {
    if (state.actionPhase !== 'pending') return snapshot()
    actionSeq += 1
    state.pendingAction = null
    state.actionPhase = 'idle'
    state.actionKey = null
    state.actionRecovery = 'none'
    state.actionMessage = ''
    emit()
    return snapshot()
  }

  return {
    getState: snapshot,
    subscribe(listener) {
      listeners.add(listener)
      return () => {
        listeners.delete(listener)
      }
    },
    bindAccount,
    create,
    reconcileCreate,
    abandonCreate,
    performAction,
    reconcileAction,
    abandonAction,
  }
}
