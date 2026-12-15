import * as THREE from 'three'
import { markRaw } from 'vue'
import { buildStackTextureFromMask } from '../../utils/reconstructionStackTexture.js'
import { getToken } from '../../../../utils/auth.js'

export default {
  methods: {
    /**
     * Check whether a layer-stack configuration exists.
     *
     * Parameters:
     *   none
     */
    hasStackConfig() {
      return Boolean(
        this.stackConfig &&
        this.stackConfig.sliceIndices &&
        this.stackConfig.sliceIndices.length &&
        this.stackConfig.maskBaseUrl
      )
    },

    /**
     * Get the layer-stack label configuration.
     *
     * Parameters:
     *   none
     */
    getStackLabels() {
      return (this.stackConfig && this.stackConfig.labels) || []
    },

    /**
     * Build the layer-stack mask URL with auth parameters.
     *
     * Parameters:
     *   sliceIndex: slice index
     */
    buildStackMaskUrl(sliceIndex) {
      const base = `${this.stackConfig.maskBaseUrl}/${sliceIndex}/mask?aligned=true&t=${Date.now()}`
      const token = getToken()
      return token ? `${base}&access_token=${encodeURIComponent(token)}` : base
    },

    /**
     * Clear the layer-stack planes.
     *
     * Parameters:
     *   none
     */
    clearStackGroup() {
      if (!this.stackGroup) {
        return
      }
      while (this.stackGroup.children.length) {
        const child = this.stackGroup.children[0]
        this.stackGroup.remove(child)
        this.disposeObject(child)
      }
      this.stackPlanes = []
    },

    /**
     * Generate the layer-stack signature.
     *
     * Parameters:
     *   none
     */
    buildStackSignature() {
      if (!this.hasStackConfig()) {
        return ''
      }
      const labels = this.getStackLabels()
        .map((item) => `${item.labelId}|${item.color}|${item.displayStyle}`)
        .join(';;')
      return [
        (this.stackConfig.sliceIndices || []).join(','),
        this.stackConfig.maskBaseUrl,
        labels,
        this.stackConfig.maskWidth,
        this.stackConfig.maskHeight
      ].join('|')
    },

    /**
     * Build a single-layer mask texture plane.
     *
     * Parameters:
     *   sliceIndex: slice index
     *   orderIndex: stack order
     */
    buildStackPlane(sliceIndex, orderIndex) {
      const spacing = this.stackConfig.spacingUm || { x: 1, y: 1, z: 1 }
      const maskWidth = Number(this.stackConfig.maskWidth) || 1
      const maskHeight = Number(this.stackConfig.maskHeight) || 1
      const depthStep = Number(spacing.z || 1)
      const maskUrl = this.buildStackMaskUrl(sliceIndex)
      const labels = this.getStackLabels()
      // With a first-slice index, planes are placed in the mesh coordinate system by actual slice number x slice thickness (skipped-slice annotations stay apart),
      // and located by full mask size + ROI origin; otherwise fall back to ordered placement
      const framed = this.stackConfig.zStartIndex != null && this.stackConfig.fullMaskWidth
      const planeCols = framed ? Number(this.stackConfig.fullMaskWidth) : maskWidth
      const planeRows = framed ? Number(this.stackConfig.fullMaskHeight) : maskHeight
      const planeWidth = planeCols * Number(spacing.x || 1)
      const planeHeight = planeRows * Number(spacing.y || 1)

      return buildStackTextureFromMask(maskUrl, labels).then((canvas) => {
        const texture = new THREE.CanvasTexture(canvas)
        if (framed) {
          // Mask rows increase downward, matching mesh +Y; the texture must not be flipped to match the mesh orientation
          texture.flipY = false
        }
        texture.needsUpdate = true
        const material = new THREE.MeshBasicMaterial({
          map: texture,
          transparent: true,
          side: THREE.DoubleSide,
          depthWrite: false,
          opacity: 0.92
        })
        const geometry = new THREE.PlaneGeometry(planeWidth, planeHeight)
        const plane = markRaw(new THREE.Mesh(geometry, material))
        if (framed) {
          const roi = this.stackConfig.maskRoi || { x: 0, y: 0 }
          // Mesh coordinates: X=(slice-first slice)*thickness, Y=(row-ROI start row)*y spacing, Z=(col-ROI start col)*x spacing
          plane.rotation.y = -Math.PI / 2
          plane.position.set(
            (Number(sliceIndex) - Number(this.stackConfig.zStartIndex)) * depthStep,
            (planeRows / 2 - Number(roi.y || 0)) * Number(spacing.y || 1),
            (planeCols / 2 - Number(roi.x || 0)) * Number(spacing.x || 1)
          )
        } else {
          plane.rotation.y = Math.PI / 2
          plane.position.x = orderIndex * depthStep
        }
        plane.userData.orderIndex = orderIndex
        plane.userData.sliceIndex = sliceIndex
        plane.visible = false
        return plane
      })
    },

    /**
     * Debounced trigger for reloading the layer stack.
     *
     * Parameters:
     *   none
     */
    scheduleReloadStack() {
      if (!this.showStack) {
        this.clearStackGroup()
        this.activeStackSignature = ''
        return
      }
      if (!this.hasStackConfig()) {
        this.clearStackGroup()
        this.activeStackSignature = ''
        return
      }
      const signature = this.buildStackSignature()
      if (signature === this.activeStackSignature && this.stackPlanes.length) {
        this.reloadStackTextures()
        return
      }
      if (this.reloadTimer) {
        clearTimeout(this.reloadTimer)
      }
      this.reloadTimer = window.setTimeout(() => {
        this.reloadTimer = null
        this.reloadStackNow()
      }, 80)
    },

    /**
     * Refresh only the layer-stack textures (on style change).
     *
     * Parameters:
     *   none
     */
    reloadStackTextures() {
      if (!this.stackPlanes.length) {
        this.scheduleReloadStack()
        return
      }
      const labels = this.getStackLabels()
      const tasks = this.stackPlanes.map((plane) => {
        const sliceIndex = plane.userData.sliceIndex
        const maskUrl = this.buildStackMaskUrl(sliceIndex)
        return buildStackTextureFromMask(maskUrl, labels).then((canvas) => {
          if (plane.material && plane.material.map) {
            plane.material.map.dispose()
          }
          const texture = new THREE.CanvasTexture(canvas)
          texture.needsUpdate = true
          plane.material.map = texture
          plane.material.needsUpdate = true
        })
      })
      Promise.all(tasks).catch(() => {})
    },

    /**
     * Load the layer-stack plane sequence.
     *
     * Parameters:
     *   none
     */
    reloadStackNow() {
      if (!this.showStack) {
        this.clearStackGroup()
        this.activeStackSignature = ''
        return
      }
      if (!this.hasStackConfig() || !this.stackGroup) {
        this.clearStackGroup()
        this.activeStackSignature = ''
        return
      }
      const signature = this.buildStackSignature()
      if (signature === this.activeStackSignature && this.stackPlanes.length) {
        this.applyStackVisibility()
        return
      }

      const token = this.stackReloadToken + 1
      this.stackReloadToken = token
      this.stackLoading = true
      this.clearStackGroup()

      const indices = this.stackConfig.sliceIndices || []
      let chain = Promise.resolve()
      const planes = []
      indices.forEach((sliceIndex, orderIndex) => {
        chain = chain.then(() => {
          if (token !== this.stackReloadToken) {
            return null
          }
          return this.buildStackPlane(sliceIndex, orderIndex).then((plane) => {
            if (token !== this.stackReloadToken) {
              this.disposeObject(plane)
              return null
            }
            planes.push(plane)
            this.stackGroup.add(plane)
            return plane
          })
        })
      })

      chain
        .then(() => {
          if (token !== this.stackReloadToken) {
            return
          }
          this.stackPlanes = planes
          this.activeStackSignature = signature
          this.stackLoading = false
          this.centerStackGroup()
          this.applyStackVisibility()
          this.applyContentVisibility()
          this.fitCameraToContent()
        })
        .catch((loadError) => {
          if (token !== this.stackReloadToken) {
            return
          }
          this.stackLoading = false
          this.error = loadError && loadError.message
            ? loadError.message
            : this.$t('sbfsem.viewer.errors.stackPreviewLoadFailed')
        })
    },

    /**
     * Center the layer-stack group at the origin.
     *
     * Parameters:
     *   none
     */
    centerStackGroup() {
      if (!this.stackGroup || !this.stackPlanes.length) {
        return
      }
      const spacing = this.stackConfig.spacingUm || { z: 1 }
      const depthStep = Number(spacing.z || 1)
      if (this.stackConfig.zStartIndex != null && this.stackConfig.fullMaskWidth) {
        // Share the same translation as the mesh (mesh geometry already subtracts its bounding-box center reconstructionCenter)
        const c = this.reconstructionCenter
        if (c) {
          this.stackGroup.position.set(-c.x, -c.y, -c.z)
        } else {
          // With no mesh yet, fall back to centering on the annotation range center
          const xs = this.stackPlanes.map((p) => p.position.x)
          const mid = (Math.min(...xs) + Math.max(...xs)) / 2
          const ref = this.stackPlanes[0].position
          this.stackGroup.position.set(-mid, -ref.y, -ref.z)
        }
        this.stackGroup.updateMatrixWorld(true)
        return
      }
      const totalDepth = Math.max(this.stackPlanes.length - 1, 0) * depthStep
      this.stackGroup.position.set(-totalDepth / 2, 0, 0)
      this.stackGroup.updateMatrixWorld(true)
    },

    /**
     * Control layer-stack display by visibleStackCount.
     *
     * Parameters:
     *   none
     */
    applyStackVisibility() {
      const count = Math.max(Number(this.visibleStackCount) || 0, 0)
      this.stackPlanes.forEach((plane, index) => {
        plane.visible = index < count
      })
      this.renderScene()
    },

    /**
     * Set the visible layer count (called by the parent).
     *
     * Parameters:
     *   count: visible layer count
     */
    setVisibleStackCount(count) {
      this.applyStackVisibility()
      if (typeof count === 'number') {
        this.$emit('update:visibleStackCount', count)
      }
    },

    /**
     * Play the layer-stack animation.
     *
     * Parameters:
     *   speedMs: interval per layer in ms
     */
    playStackAnimation(speedMs = 350) {
      this.stopStackAnimation()
      if (!this.stackPlanes.length) {
        return
      }
      const total = this.stackPlanes.length
      let current = 0
      this.stackAnimationPlaying = true
      this.$emit('stack-animation-change', { playing: true, visibleCount: 0, total })
      this.applyStackVisibilityWithCount(0)

      this.stackAnimationTimer = window.setInterval(() => {
        current += 1
        if (current > total) {
          this.stopStackAnimation(false)
          this.$emit('stack-animation-change', { playing: false, visibleCount: total, total })
          return
        }
        this.applyStackVisibilityWithCount(current)
        this.$emit('stack-animation-change', { playing: true, visibleCount: current, total })
      }, Math.max(Number(speedMs) || 350, 80))
    },

    /**
     * Stop the layer-stack animation.
     *
     * Parameters:
     *   emitEvent: whether to emit the event
     */
    stopStackAnimation(emitEvent = true) {
      if (this.stackAnimationTimer) {
        window.clearInterval(this.stackAnimationTimer)
        this.stackAnimationTimer = null
      }
      this.stackAnimationPlaying = false
      if (emitEvent) {
        this.$emit('stack-animation-change', {
          playing: false,
          visibleCount: Number(this.visibleStackCount) || this.stackPlanes.length,
          total: this.stackPlanes.length
        })
      }
    },

    /**
     * Reset the layer-stack animation to the first layer.
     *
     * Parameters:
     *   none
     */
    resetStackAnimation() {
      this.stopStackAnimation()
      this.applyStackVisibilityWithCount(0)
      this.$emit('stack-animation-change', { playing: false, visibleCount: 0, total: this.stackPlanes.length })
    },

    /**
     * Set the visible layer count internally and refresh the display.
     *
     * Parameters:
     *   count: visible layer count
     */
    applyStackVisibilityWithCount(count) {
      this.stackPlanes.forEach((plane, index) => {
        plane.visible = index < count
      })
      this.renderScene()
      this.$emit('update:visibleStackCount', count)
    },
  }
}

