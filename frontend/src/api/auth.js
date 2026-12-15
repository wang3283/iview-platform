export default function (http) {
  return {
    login (payload) {
      return http.post('/auth/login', payload)
    },
    register (payload) {
      return http.post('/auth/register', payload)
    },
    me () {
      return http.get('/auth/me')
    },
    changePassword (payload) {
      return http.post('/auth/change-password', payload)
    }
  }
}
