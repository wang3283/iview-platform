
const PROJECT_NAME = 'emview'

// Backend server (vite dev proxy target only; production uses same-origin relative paths for API and media)
// In dev, requests are forwarded to SERVER_IP through the vite proxy
// Note: on macOS port 5000 is taken by Control Center (AirPlay Receiver) by default,
//     so local development uses 5001; turn off the AirPlay receiver to use 5000 again
const SERVER_IP = 'http://localhost:5001'

// Backend API prefix /emview/api
const API_BASE_URL = `/${PROJECT_NAME}/api`

// Media file prefix /emview/media
const MEDIA_BASE_URL = `/${PROJECT_NAME}/media`

// Front-end route prefix, used in history mode
const ROUTER_URL = `/${PROJECT_NAME}`

// Login page path (used for global redirects)
const LOGIN_PATH = `${ROUTER_URL}/login`

export default {
  PROJECT_NAME,
  SERVER_IP,
  API_BASE_URL,
  MEDIA_BASE_URL,
  ROUTER_URL,
  LOGIN_PATH
}

export {
  PROJECT_NAME,
  SERVER_IP,
  API_BASE_URL,
  MEDIA_BASE_URL,
  ROUTER_URL,
  LOGIN_PATH
}
