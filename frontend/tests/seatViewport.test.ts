import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  ZOOM_MAX,
  ZOOM_MIN,
  clampScrollOffset,
  clampZoom,
  formatZoomPercent,
  isZoomed,
  panScroll,
  preserveScrollCenter,
  zoomIn,
  zoomOut,
} from '../src/lib/viewport.ts'

describe('地图视口变换', () => {
  it('缩放按 25% 步进并在 100% 至 200% 钳制', () => {
    assert.equal(ZOOM_MIN, 1)
    assert.equal(ZOOM_MAX, 2)
    assert.equal(zoomIn(1), 1.25)
    assert.equal(zoomIn(1.25), 1.5)
    assert.equal(zoomIn(2), 2)
    assert.equal(zoomIn(10), 2)
    assert.equal(zoomOut(1), 1)
    assert.equal(zoomOut(1.5), 1.25)
    assert.equal(zoomOut(0.5), 1)
    assert.equal(clampZoom(Number.NaN), 1)
    assert.equal(formatZoomPercent(1.25), '125%')
    assert.equal(isZoomed(1), false)
    assert.equal(isZoomed(1.25), true)
  })

  it('滚动偏移受内容与视口尺寸钳制', () => {
    assert.equal(clampScrollOffset(-20, 800, 400), 0)
    assert.equal(clampScrollOffset(120, 800, 400), 120)
    assert.equal(clampScrollOffset(900, 800, 400), 400)
    assert.equal(clampScrollOffset(50, 300, 400), 0)
  })

  it('缩放时保持可视中心并在恢复 100% 时归零', () => {
    assert.equal(preserveScrollCenter(0, 400, 800, 400), 200)
    assert.equal(preserveScrollCenter(200, 800, 400, 400), 0)
    assert.equal(preserveScrollCenter(0, 400, 400, 400), 0)
    assert.equal(preserveScrollCenter(400, 800, 400, 400), 0)
  })

  it('拖拽平移按反向位移更新并钳制边界', () => {
    const content = { width: 1200, height: 800 }
    const viewport = { width: 400, height: 300 }
    assert.deepEqual(panScroll({ left: 100, top: 50 }, { x: 60, y: -20 }, content, viewport), { left: 40, top: 70 })
    assert.deepEqual(panScroll({ left: 100, top: 50 }, { x: -900, y: -900 }, content, viewport), { left: 800, top: 500 })
    assert.deepEqual(panScroll({ left: 100, top: 50 }, { x: 900, y: 900 }, content, viewport), { left: 0, top: 0 })
  })
})
