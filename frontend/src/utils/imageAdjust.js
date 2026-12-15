/**
 * Image display adjustment: lookup table, histogram and auto parameters for black/white point / brightness / contrast / Gamma / invert
 * Only changes the on-screen display in the browser; the original image file is untouched
 */

/** Default parameters (equivalent to the original image) */
export const ADJUST_DEFAULTS = Object.freeze({
  black: 0,
  white: 255,
  brightness: 0,
  contrast: 0,
  gamma: 1,
  invert: false
})

/** Fraction of pixels allowed to saturate at each end for auto contrast (same 0.35% as ImageJ Auto) */
const AUTO_SATURATED = 0.0035

/** Pure black/white bins ignored by auto contrast: the SEM/TEM bottom info bar and scale bar text fill both ends of the histogram */
const AUTO_IGNORE_LOW = 2
const AUTO_IGNORE_HIGH = 253

/**
 * Whether the parameters are the defaults
 * @param {Object} p adjustment parameters
 * @returns {boolean}
 */
export function isDefaultAdjust (p) {
  if (!p) return true
  return Number(p.black) === ADJUST_DEFAULTS.black
    && Number(p.white) === ADJUST_DEFAULTS.white
    && Number(p.brightness) === ADJUST_DEFAULTS.brightness
    && Number(p.contrast) === ADJUST_DEFAULTS.contrast
    && Math.abs(Number(p.gamma) - ADJUST_DEFAULTS.gamma) < 1e-6
    && !p.invert
}

/**
 * Result (0..1) of a single gray value (0..1) after all adjustments
 * Order: black/white point → Gamma → contrast → brightness → invert
 * @param {number} v input 0..1
 * @param {Object} p adjustment parameters
 * @returns {number}
 */
export function adjustValue (v, p) {
  const black = Number(p.black) / 255
  const white = Number(p.white) / 255
  const span = Math.max(1 / 255, white - black)
  let x = (v - black) / span
  x = Math.min(1, Math.max(0, x))
  const g = Math.max(0.05, Number(p.gamma) || 1)
  // gamma > 1 brightens midtones (same as the ImageJ / Photoshop levels midpoint)
  x = Math.pow(x, 1 / g)
  const c = Math.max(-100, Math.min(100, Number(p.contrast) || 0)) * 2.55
  const factor = (259 * (c + 255)) / (255 * (259 - c))
  x = factor * (x - 0.5) + 0.5
  x += (Math.max(-100, Math.min(100, Number(p.brightness) || 0)) / 100) * 0.5
  x = Math.min(1, Math.max(0, x))
  if (p.invert) x = 1 - x
  return x
}

/**
 * Build a 256-level lookup table (integers 0..255)
 * @param {Object} p adjustment parameters
 * @returns {Uint8ClampedArray}
 */
export function buildLut (p) {
  const lut = new Uint8ClampedArray(256)
  for (let i = 0; i < 256; i++) {
    lut[i] = Math.round(adjustValue(i / 255, p) * 255)
  }
  return lut
}

/**
 * SVG feComponentTransfer tableValues string for
 * @param {Object} p adjustment parameters
 * @returns {string}
 */
export function buildTableValues (p) {
  const parts = []
  for (let i = 0; i < 256; i++) {
    parts.push(adjustValue(i / 255, p).toFixed(4))
  }
  return parts.join(' ')
}

/**
 * Compute the brightness histogram from a loaded image (downsampled to a longest side of maxSide)
 * @param {HTMLImageElement} img same-origin image that has finished loading
 * @param {number} [maxSide] longest side after downsampling
 * @returns {{ bins: number[], total: number }}
 */
export function computeHistogram (img, maxSide = 512) {
  const nw = img.naturalWidth || img.width
  const nh = img.naturalHeight || img.height
  const bins = new Array(256).fill(0)
  if (!nw || !nh) return { bins, total: 0 }
  const s = Math.min(1, maxSide / Math.max(nw, nh))
  const w = Math.max(1, Math.round(nw * s))
  const h = Math.max(1, Math.round(nh * s))
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  ctx.drawImage(img, 0, 0, w, h)
  const data = ctx.getImageData(0, 0, w, h).data
  for (let i = 0; i < data.length; i += 4) {
    const l = Math.round(0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2])
    bins[l]++
  }
  return { bins, total: w * h }
}

/**
 * Take a percentile within the [lo, hi] bin range of the histogram
 * @param {number[]} bins histogram
 * @param {number} lo start bin
 * @param {number} hi end bin
 * @param {number} q 0..1
 * @returns {number}
 */
function percentileInRange (bins, lo, hi, q) {
  let total = 0
  for (let i = lo; i <= hi; i++) total += bins[i]
  if (!total) return q < 0.5 ? lo : hi
  const target = total * q
  let acc = 0
  for (let i = lo; i <= hi; i++) {
    acc += bins[i]
    if (acc >= target) return i
  }
  return hi
}

/**
 * Auto contrast: after ignoring pure black/white bins, saturate 0.35% at each end to find the black/white points
 * @param {number[]} bins histogram
 * @returns {{ black: number, white: number }}
 */
export function autoLevels (bins) {
  let black = percentileInRange(bins, AUTO_IGNORE_LOW, AUTO_IGNORE_HIGH, AUTO_SATURATED)
  let white = percentileInRange(bins, AUTO_IGNORE_LOW, AUTO_IGNORE_HIGH, 1 - AUTO_SATURATED)
  if (white - black < 8) {
    black = 0
    white = 255
  }
  return { black, white }
}

/** Median gray target for auto brightness: gaps between SEM/TEM particles are naturally dark, and 0.5 would flatten the shadows */
const AUTO_MEDIAN_TARGET = 0.4

/**
 * Auto brightness: find Gamma for the given black/white points so the median gray lands on AUTO_MEDIAN_TARGET
 * @param {number[]} bins histogram
 * @param {number} black black point
 * @param {number} white white point
 * @returns {number} gamma(0.3..3, two decimals)
 */
export function autoGamma (bins, black, white) {
  const median = percentileInRange(bins, AUTO_IGNORE_LOW, AUTO_IGNORE_HIGH, 0.5)
  const span = Math.max(1, white - black)
  const m = Math.min(0.98, Math.max(0.02, (median - black) / span))
  const g = Math.log(m) / Math.log(AUTO_MEDIAN_TARGET)
  const clamped = Math.min(3, Math.max(0.3, g))
  return Math.round(clamped * 100) / 100
}

/**
 * Export the whole image as a PNG Blob using the adjustment parameters
 * @param {HTMLImageElement} img loaded same-origin image
 * @param {Object} p adjustment parameters
 * @returns {Promise<Blob>}
 */
export function renderAdjustedBlob (img, p) {
  return new Promise((resolve, reject) => {
    const w = img.naturalWidth || img.width
    const h = img.naturalHeight || img.height
    if (!w || !h) {
      reject(new Error('image not loaded'))
      return
    }
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = h
    const ctx = canvas.getContext('2d')
    ctx.drawImage(img, 0, 0)
    const imageData = ctx.getImageData(0, 0, w, h)
    const d = imageData.data
    const lut = buildLut(p)
    for (let i = 0; i < d.length; i += 4) {
      d[i] = lut[d[i]]
      d[i + 1] = lut[d[i + 1]]
      d[i + 2] = lut[d[i + 2]]
    }
    ctx.putImageData(imageData, 0, 0)
    canvas.toBlob((blob) => {
      if (blob) resolve(blob)
      else reject(new Error('toBlob failed'))
    }, 'image/png')
  })
}
