import axios from 'axios'
import config from '../api/config.js'
import { getToken } from './auth.js'

/**
 * Whether this is a protected media download URL that needs a token
 */
export function isProtectedMediaUrl (url) {
  if (!url) return false
  return String(url).includes('/system/media/file')
}

/**
 * Convert a media relative URL from the back end into a browser-accessible address
 *
 * Parameters:
 *   urlOrPath: /emview/media/... or exports/xxx.xlsx
 */
export function resolveMediaUrl (urlOrPath) {
  if (!urlOrPath) return ''
  const raw = String(urlOrPath)
  // Compatibility: absolute localhost URLs built incorrectly by older front ends
  if (/^https?:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?\//i.test(raw)) {
    const match = raw.match(/\/emview\/(?:media|api)\/.*$/i)
    if (match) return match[0]
  }
  if (raw.startsWith('http://') || raw.startsWith('https://')) {
    return raw
  }
  // In production FastAPI serves the SPA and /emview/media on the same origin; a relative path is enough
  if (raw.startsWith('/')) {
    return raw
  }
  const rel = raw.replace(/^\/+/, '')
  return `${config.MEDIA_BASE_URL}/${rel}`
}

/**
 * Trigger a browser download from a Blob (for binary streams returned by the API)
 */
export function openBlobDownload (blob, filename) {
  if (!blob) return false
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  if (filename) link.setAttribute('download', filename)
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.URL.revokeObjectURL(url)
  return true
}

/**
 * Authenticated download of protected media (exports/reports, etc.)
 */
export function openProtectedMediaDownload (url, filename) {
  const token = getToken()
  if (!token) return Promise.resolve(false)
  const reqUrl = url.startsWith('http') ? url : url
  return axios.get(reqUrl, {
    responseType: 'blob',
    headers: { Authorization: `Bearer ${token}` },
    timeout: 120000,
  }).then((resp) => {
    openBlobDownload(resp.data, filename)
    return true
  }).catch(() => false)
}

/**
 * Trigger a browser download / open a media file
 *
 * Parameters:
 *   payload: { url, file_path } or a URL string
 *   filename: optional file name to save as
 */
export function openMediaDownload (payload, filename) {
  let url = ''
  let name = filename || ''
  if (typeof payload === 'string') {
    url = resolveMediaUrl(payload)
  } else if (payload) {
    url = resolveMediaUrl(payload.url || payload.file_path)
    if (!name && payload.file_path) {
      const parts = String(payload.file_path).split('/')
      name = parts[parts.length - 1] || ''
    }
  }
  if (!url) return Promise.resolve(false)
  if (isProtectedMediaUrl(url)) {
    return openProtectedMediaDownload(url, name)
  }
  const link = document.createElement('a')
  link.href = url
  if (name) link.setAttribute('download', name)
  link.target = '_blank'
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  return Promise.resolve(true)
}
