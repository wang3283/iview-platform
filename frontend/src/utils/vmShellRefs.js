/**
 * Generate the resolveShellRef method for Options API mixins
 * @param {string[]} shellRefNames list of child shell ref names attached to the host
 * @returns {{ resolveShellRef: Function }}
 */
export function createVmShellRefsMethods (shellRefNames) {
  const shells = Array.isArray(shellRefNames) ? shellRefNames.filter(Boolean) : []
  return {
    /**
     * Look up a named ref on the host and its child shells
     * @param {string} name
     * @returns {any|null}
     */
    resolveShellRef (name) {
      if (!name) return null
      const own = this.$refs && this.$refs[name]
      if (own) return own
      for (let i = 0; i < shells.length; i += 1) {
        const shell = this.$refs && this.$refs[shells[i]]
        const hit = shell && shell.$refs && shell.$refs[name]
        if (hit) return hit
      }
      return null
    }
  }
}
