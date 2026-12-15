import { createVmShellRefsMethods } from '../../../utils/vmShellRefs.js'

const shellMethods = createVmShellRefsMethods([
  'imageDetailDialogs',
  'imageDetailImageCard',
  'imageDetailMetaCard'
])

export default {
  methods: {
    /**
     * Look up a named ref on the detail page host and its child shells
     * @param {string} name ref name
     * @returns {any|null}
     */
    resolveDetailRef (name) {
      return shellMethods.resolveShellRef.call(this, name)
    }
  }
}
