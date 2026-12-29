export const ZOOM_MIN = 1
export const ZOOM_MAX = 2
export const ZOOM_STEP = 0.25

export function clampZoom(zoom: number): number {
  if (!Number.isFinite(zoom)) return ZOOM_MIN
  const clamped = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, zoom))
  return Math.round(clamped * 100) / 100
}

export function zoomIn(zoom: number): number {
  return clampZoom(clampZoom(zoom) + ZOOM_STEP)
}

export function zoomOut(zoom: number): number {
  return clampZoom(clampZoom(zoom) - ZOOM_STEP)
}

export function zoomPercent(zoom: number): number {
  return Math.round(clampZoom(zoom) * 100)
}

export function formatZoomPercent(zoom: number): string {
  return `${zoomPercent(zoom)}%`
}

export function isZoomed(zoom: number): boolean {
  return clampZoom(zoom) > ZOOM_MIN
}

export function clampScrollOffset(offset: number, scrollSize: number, clientSize: number): number {
  if (!Number.isFinite(offset)) return 0
  const max = Math.max(0, scrollSize - clientSize)
  return Math.min(max, Math.max(0, offset))
}

export function preserveScrollCenter(
  offset: number,
  previousScrollSize: number,
  nextScrollSize: number,
  clientSize: number,
): number {
  if (previousScrollSize <= 0 || nextScrollSize <= 0 || nextScrollSize <= clientSize) return 0
  const centerRatio = (offset + clientSize / 2) / previousScrollSize
  return clampScrollOffset(centerRatio * nextScrollSize - clientSize / 2, nextScrollSize, clientSize)
}

export function panScroll(
  start: { left: number; top: number },
  delta: { x: number; y: number },
  content: { width: number; height: number },
  viewport: { width: number; height: number },
): { left: number; top: number } {
  return {
    left: clampScrollOffset(start.left - delta.x, content.width, viewport.width),
    top: clampScrollOffset(start.top - delta.y, content.height, viewport.height),
  }
}
