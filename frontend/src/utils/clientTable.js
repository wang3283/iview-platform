
/**
 * Compare two cell values (mixed strings and numbers)
 * @param {*} a left value
 * @param {*} b right value
 * @returns {number} comparison result
 */
export function compareCellValue (a, b) {
  if (a == null && b == null) return 0
  if (a == null) return -1
  if (b == null) return 1
  const na = Number(a)
  const nb = Number(b)
  if (!Number.isNaN(na) && !Number.isNaN(nb) && String(a).trim() !== '' && String(b).trim() !== '') {
    if (na === nb) return 0
    return na < nb ? -1 : 1
  }
  const sa = String(a).toLowerCase()
  const sb = String(b).toLowerCase()
  if (sa === sb) return 0
  return sa < sb ? -1 : 1
}

/**
 * Build searchable text from a row object by a field list
 * @param {Object} row row data
 * @param {string[]} keys field name list
 * @returns {string} joined text
 */
export function rowSearchText (row, keys) {
  if (!row || !keys || !keys.length) return ''
  return keys.map((k) => {
    const v = row[k]
    if (v == null) return ''
    if (typeof v === 'object') {
      try {
        return JSON.stringify(v)
      } catch (e) {
        return String(v)
      }
    }
    return String(v)
  }).join(' ')
}

/**
 * Filter by keyword, sort and paginate the source data
 * @param {Array} rows source rows
 * @param {Object} opts options
 * @param {string} [opts.keyword] keyword
 * @param {string[]} [opts.filterKeys] fields included in search
 * @param {Function} [opts.getFilterText] custom search text (row) => string
 * @param {string} [opts.sortProp] sort field
 * @param {string} [opts.sortOrder] ascending | descending
 * @param {number} [opts.page] page number (starting at 1)
 * @param {number} [opts.pageSize] rows per page
 * @returns {{ rows: Array, total: number, filtered: Array }}
 */
export function applyClientTable (rows, opts = {}) {
  const source = Array.isArray(rows) ? rows.slice() : []
  const keyword = String(opts.keyword || '').trim().toLowerCase()
  const filterKeys = opts.filterKeys || []
  const getFilterText = opts.getFilterText

  let filtered = source
  if (keyword) {
    filtered = source.filter((row) => {
      const text = getFilterText
        ? String(getFilterText(row) || '')
        : rowSearchText(row, filterKeys)
      return text.toLowerCase().includes(keyword)
    })
  }

  const sortProp = opts.sortProp
  const sortOrder = opts.sortOrder
  if (sortProp && (sortOrder === 'ascending' || sortOrder === 'descending')) {
    const factor = sortOrder === 'ascending' ? 1 : -1
    filtered = filtered.slice().sort((a, b) => compareCellValue(a[sortProp], b[sortProp]) * factor)
  }

  const pageSize = Math.max(1, Number(opts.pageSize) || 20)
  const page = Math.max(1, Number(opts.page) || 1)
  const total = filtered.length
  const maxPage = Math.max(1, Math.ceil(total / pageSize) || 1)
  const safePage = Math.min(page, maxPage)
  const start = (safePage - 1) * pageSize
  const pageRows = filtered.slice(start, start + pageSize)

  return { rows: pageRows, total, filtered, page: safePage }
}
