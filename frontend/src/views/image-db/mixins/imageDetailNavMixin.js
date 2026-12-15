/**
 * Split out of ImageDetail.vue: image library navigation and return.
 * Moved without behavior change; method names are unchanged, aggregated by imageDetailMethodsMixin.
 */
import {
  loadImageDbNavContext,
  persistImageDbNavContext,
  syncNavContextIndex,
  resolveAdjacentImage
} from '../../../utils/imageDbNav.js'

export default {
  methods: {
syncNavContext () {
      const ctx = loadImageDbNavContext()
      if (!ctx) {
        this.navContext = null
        return
      }
      this.navContext = syncNavContextIndex(ctx, this.imageId)
      if (this.navContext && this.navContext.index >= 0) {
        persistImageDbNavContext(this.navContext)
      }
    },
goBackList () {
      const query = {}
      const modality = this.navContext && (
        this.navContext.modalityTab || this.navContext.categoryTab
      )
      if (modality && modality !== 'all') {
        query.category = modality
      }
      const statusTab = this.navContext && this.navContext.statusTab
      if (statusTab) {
        query.status_tab = statusTab
      }
      const pickFor = this.navContext && this.navContext.pickFor
      if (pickFor) {
        query.pick_for = pickFor
      }
      this.$router.push({ path: '/image-db', query })
    },
goPrevImage () {
      this.navigateAdjacent('prev')
    },
goNextImage () {
      this.navigateAdjacent('next')
    },
navigateAdjacent (direction) {
      if (this.navLoading || !this.navContext) return
      if (direction === 'prev' && !this.navCanGoPrev) return
      if (direction === 'next' && !this.navCanGoNext) return
      this.navDirection = direction
      this.navLoading = true
      resolveAdjacentImage(this, this.navContext, this.imageId, direction)
        .then((r) => {
          if (!r || !r.imageId) return
          this.navContext = r.ctx
          persistImageDbNavContext(r.ctx)
          if (r.imageId === this.imageId) return
          this.$router.push(`/image-db/${r.imageId}`)
        })
        .finally(() => {
          this.navLoading = false
          this.navDirection = ''
        })
    },
onNavKeydown (e) {
      if (!this.navVisible || this.navLoading) return
      if (e.target && /input|textarea|select/i.test(e.target.tagName)) return
      if (e.key === 'ArrowLeft' && this.navCanGoPrev) {
        e.preventDefault()
        this.goPrevImage()
      } else if (e.key === 'ArrowRight' && this.navCanGoNext) {
        e.preventDefault()
        this.goNextImage()
      }
    },
  }
}
