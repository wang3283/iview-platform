// Annotation polygon normalization (SAM3 examples / list selection)

/**
 * Normalize the polygon returned by the API to [[x,y], ...]
 * @param {any} raw polygon field (array or JSON string)
 * @returns {Array<Array<number>>}
 */
export function normalizePolygon (raw) {
  if (!raw) return []
  let data = raw
  if (typeof data === 'string') {
    try {
      data = JSON.parse(data)
    } catch (e) {
      return []
    }
  }
  if (!Array.isArray(data) || !data.length) return []
  const first = data[0]
  if (typeof first === 'number') {
    const pts = []
    for (let i = 0; i + 1 < data.length; i += 2) {
      pts.push([Number(data[i]), Number(data[i + 1])])
    }
    return pts.filter((p) => Number.isFinite(p[0]) && Number.isFinite(p[1]))
  }
  return data
    .map((p) => {
      if (!Array.isArray(p) || p.length < 2) return null
      const x = Number(p[0])
      const y = Number(p[1])
      if (!Number.isFinite(x) || !Number.isFinite(y)) return null
      return [x, y]
    })
    .filter(Boolean)
}

/**
 * Extract a usable polygon from an annotation object (polygon first, otherwise a 4-point rectangle from bbox)
 * @param {Object} obj detected_object row
 * @returns {Array<Array<number>>}
 */
export function polygonFromObject (obj) {
  if (!obj) return []
  const poly = normalizePolygon(obj.polygon)
  if (poly.length >= 3) return poly
  const b = obj.bbox
  if (Array.isArray(b) && b.length >= 4) {
    const x1 = Number(b[0])
    const y1 = Number(b[1])
    const x2 = Number(b[2])
    const y2 = Number(b[3])
    if ([x1, y1, x2, y2].every(Number.isFinite) && x2 > x1 && y2 > y1) {
      return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
    }
  }
  return []
}

/**
 * @param {Object} obj
 * @returns {boolean}
 */
export function isExemplarObject (obj) {
  return polygonFromObject(obj).length >= 3
}
