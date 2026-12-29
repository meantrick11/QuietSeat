import { onScopeDispose, ref, watch } from 'vue'
import { ApiError } from '../api/client'
import { fetchAllRooms } from '../api/rooms'
import type { RoomSummary } from '../api/types'
import { createLatestGate, isAbortError } from '../lib/dataFlow'
import { toShanghaiISO } from '../lib/timeQuery'

export interface RoomQueryInput {
  date: string
  start: string
  end: string
  power: boolean
  window: boolean
  quiet: boolean
}

export function useRoomQuery(source: () => RoomQueryInput) {
  const rooms = ref<RoomSummary[]>([])
  const total = ref(0)
  const loading = ref(false)
  const errorMessage = ref('')
  const gate = createLatestGate()

  async function load(): Promise<void> {
    const query = source()
    const ticket = gate.begin()
    loading.value = true
    errorMessage.value = ''
    rooms.value = []
    total.value = 0
    try {
      const result = await fetchAllRooms({
        start_time: toShanghaiISO(query.date, query.start),
        end_time: toShanghaiISO(query.date, query.end),
        has_power: query.power ? true : undefined,
        is_window: query.window ? true : undefined,
        is_quiet: query.quiet ? true : undefined,
      }, ticket.signal)
      if (!ticket.isLatest()) return
      rooms.value = result.items
      total.value = result.total
    } catch (error) {
      if (!ticket.isLatest() || isAbortError(error)) return
      if (error instanceof ApiError && error.status === 401) return
      errorMessage.value = '网络或服务暂时不可用，无法加载自习室，请稍后重试。'
    } finally {
      if (ticket.isLatest()) loading.value = false
    }
  }

  watch(() => JSON.stringify(source()), () => {
    void load()
  }, { immediate: true })

  onScopeDispose(() => {
    gate.invalidate()
  })

  return { rooms, total, loading, errorMessage, reload: load }
}
