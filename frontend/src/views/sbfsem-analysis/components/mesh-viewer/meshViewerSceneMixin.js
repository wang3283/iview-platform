import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'
import { markRaw } from 'vue'

export default {
  methods: {
    /**
     * Initialize the Three.js scene.
     *
     * Parameters:
     *   none
     */
    initScene() {
      const container = this.$refs.containerRef
      if (!container) {
        return
      }
      container.style.height = this.height

      const width = Math.max(container.clientWidth, 1)
      const heightPx = Math.max(container.clientHeight, 1)

      this.scene = markRaw(new THREE.Scene())
      this.scene.background = new THREE.Color(0x0f172a)

      this.camera = markRaw(new THREE.PerspectiveCamera(45, width / heightPx, 0.01, 100000))
      this.camera.position.set(0, 0, 120)

      this.renderer = markRaw(new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        preserveDrawingBuffer: true
      }))
      this.renderer.setClearColor(0x0f172a, 1)
      this.renderer.localClippingEnabled = true
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5))
      this.renderer.setSize(width, heightPx)
      // ACES tone mapping + sRGB output for better surface appearance and color accuracy
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping
      this.renderer.toneMappingExposure = 1.0
      this.renderer.outputColorSpace = THREE.SRGBColorSpace
      container.appendChild(this.renderer.domElement)

      this.controls = markRaw(new OrbitControls(this.camera, this.renderer.domElement))
      this.controls.enableDamping = true
      this.controls.dampingFactor = 0.08
      // Mark render-on-demand when the orbit changes; update() keeps firing change during damping
      this.controls.addEventListener('change', this.markNeedsRender)

      const ambient = new THREE.AmbientLight(0xffffff, 0.55)
      const keyLight = new THREE.DirectionalLight(0xffffff, 0.85)
      keyLight.position.set(1, 1.2, 0.8)
      const fillLight = new THREE.DirectionalLight(0x93c5fd, 0.35)
      fillLight.position.set(-1, -0.4, -1)
      this.scene.add(ambient)
      this.scene.add(keyLight)
      this.scene.add(fillLight)

      // RoomEnvironment + PMREM environment map: soft highlights and stronger material feel for physical materials
      try {
        const pmrem = new THREE.PMREMGenerator(this.renderer)
        const envScene = new RoomEnvironment()
        this.envMapTexture = pmrem.fromScene(envScene, 0.04).texture
        this.scene.environment = this.envMapTexture
        pmrem.dispose()
        if (envScene.dispose) {
          envScene.dispose()
        }
      } catch (envError) {
        this.envMapTexture = null
      }

      const grid = new THREE.GridHelper(100, 20, 0x334155, 0x1e293b)
      grid.position.y = -0.01
      this.scene.add(grid)

      this.contentGroup = markRaw(new THREE.Group())
      this.contentGroup.rotation.set(0, 0, Math.PI / 2)
      this.scene.add(this.contentGroup)

      this.stackGroup = markRaw(new THREE.Group())
      this.meshGroup = markRaw(new THREE.Group())
      this.highlightGroup = markRaw(new THREE.Group())
      this.contentGroup.add(this.stackGroup)
      this.contentGroup.add(this.meshGroup)
      this.contentGroup.add(this.highlightGroup)

      this.animate()
    },

    /**
     * Render loop.
     *
     * Parameters:
     *   none
     */
    /**
     * Mark the scene as needing a redraw (the next animate frame will actually render).
     *
     * Parameters:
     *   none
     */
    markNeedsRender() {
      this.needsRender = true
    },

    /**
     * Pause/resume rendering when the browser tab visibility changes.
     *
     * Parameters:
     *   none
     */
    handleDocumentVisibilityChange() {
      this.pageVisible = !document.hidden
      if (this.pageVisible && this.active) {
        this.markNeedsRender()
      }
    },

    /**
     * Bind the tab visibility listener.
     *
     * Parameters:
     *   none
     */
    bindVisibilityPause() {
      if (typeof document === 'undefined') {
        return
      }
      this.pageVisible = !document.hidden
      document.addEventListener('visibilitychange', this.handleDocumentVisibilityChange)
    },

    /**
     * Unbind the tab visibility listener.
     *
     * Parameters:
     *   none
     */
    unbindVisibilityPause() {
      if (typeof document === 'undefined') {
        return
      }
      document.removeEventListener('visibilitychange', this.handleDocumentVisibilityChange)
    },

    /**
     * Render loop: GPU draws only when visible and needsRender is set (or damping fires change).
     *
     * Parameters:
     *   none
     */
    animate() {
      if (!this.renderer || !this.scene || !this.camera) {
        return
      }
      this.animationId = window.requestAnimationFrame(() => {
        this.animate()
      })
      if (!this.shouldDriveRenderLoop) {
        return
      }
      if (this.controls) {
        // With enableDamping, update during the inertia phase fires change -> markNeedsRender
        this.controls.update()
      }
      if (!this.needsRender) {
        return
      }
      this.needsRender = false
      this.renderer.render(this.scene, this.camera)
    },

    /**
     * Redraw the current Three.js scene immediately.
     *
     * Parameters:
     *   none
     */
    renderScene() {
      if (!this.renderer || !this.scene || !this.camera) {
        return
      }
      if (!this.shouldDriveRenderLoop) {
        this.needsRender = true
        return
      }
      this.needsRender = false
      this.renderer.render(this.scene, this.camera)
    },

    /**
     * Trigger the parent component screenshot (downloaded by the mixin).
     *
     * Parameters:
     *   background: background color or transparent
     */
    emitCapture(background) {
      this.$emit('capture-request', { background: background || '#0f172a' })
    },

    /**
     * Capture the current viewport as a PNG Blob.
     *
     * Parameters:
     *   options: { background: '#fff' | 'transparent' | hex }
     *
     * Returns:
     *   Promise<Blob|null>
     */
    capturePngBlob(options) {
      if (!this.renderer || !this.scene || !this.camera) {
        return Promise.resolve(null)
      }
      const background = (options && options.background) || '#0f172a'
      const canvas = this.renderer.domElement
      const prevSceneBackground = this.scene.background
      const prevClearColor = this.renderer.getClearColor(new THREE.Color())
      const prevClearAlpha = this.renderer.getClearAlpha()
      if (background === 'transparent') {
        this.scene.background = null
        this.renderer.setClearColor(0x000000, 0)
      } else {
        const color = new THREE.Color(background)
        this.scene.background = color
        this.renderer.setClearColor(color, 1)
      }
      this.renderer.render(this.scene, this.camera)
      return new Promise((resolve) => {
        canvas.toBlob((blob) => {
          this.scene.background = prevSceneBackground
          this.renderer.setClearColor(prevClearColor, prevClearAlpha)
          this.renderer.render(this.scene, this.camera)
          resolve(blob || null)
        }, 'image/png')
      })
    },

    /**
     * Watch for container size changes.
     *
     * Parameters:
     *   none
     */
    bindResize() {
      const container = this.$refs.containerRef
      if (!container || typeof ResizeObserver === 'undefined') {
        return
      }
      this.resizeObserver = new ResizeObserver(() => {
        this.handleResize()
      })
      this.resizeObserver.observe(container)
    },

    /**
     * Update the camera and renderer from the container size.
     *
     * Parameters:
     *   none
     */
    handleResize() {
      const container = this.$refs.containerRef
      if (!container || !this.renderer || !this.camera) {
        return
      }
      container.style.height = this.height
      const width = Math.max(container.clientWidth, 1)
      const heightPx = Math.max(container.clientHeight, 1)
      this.camera.aspect = width / heightPx
      this.camera.updateProjectionMatrix()
      this.renderer.setSize(width, heightPx)
      // setSize clears the canvas after a size change, so mark a redraw again
      this.markNeedsRender()
    },

    /**
     * Release Three.js object resources.
     *
     * Parameters:
     *   object: scene object
     */
    disposeObject(object) {
      if (!object) {
        return
      }
      if (object.geometry) {
        object.geometry.dispose()
      }
      if (object.material) {
        if (object.material.map) {
          object.material.map.dispose()
        }
        object.material.dispose()
      }
    },

    /**
     * Toggle mesh and stacked visibility.
     *
     * Parameters:
     *   none
     */
    applyContentVisibility() {
      if (this.meshGroup) {
        this.meshGroup.visible = this.showMesh
      }
      if (this.stackGroup) {
        this.stackGroup.visible = this.showStack
      }
      this.renderScene()
    },

    /**
     * Update all mesh colors.
     *
     * Parameters:
     *   none
     */
    applyMeshColors() {
      const layers = this.getActiveLayers()
      if (!this.meshGroup) {
        return
      }
      this.meshGroup.children.forEach((object) => {
        const labelName = object.userData.labelName || ''
        const layer = layers.find((item) => (item.labelName || '') === labelName) || layers[0]
        const color = new THREE.Color((layer && layer.color) || this.meshColor)
        if (object.material) {
          object.material.color = color
          object.material.needsUpdate = true
        }
      })
      this.renderScene()
    },

    /**
     * Toggle solid surface and outline visibility by display style.
     *
     * Parameters:
     *   none
     */
    applyMeshDisplayStyle() {
      if (!this.meshGroup) {
        return
      }
      const layers = this.getActiveLayers()
      this.meshGroup.children.forEach((object) => {
        const labelName = object.userData.labelName || ''
        const layer = layers.find((item) => (item.labelName || '') === labelName) || layers[0]
        const style = this.resolveLayerDisplayStyle(layer || {})
        if (object.userData.role === 'solid') {
          object.visible = style === 'fill' || style === 'both'
          if (object.material) {
            const opacity = this.resolveLayerOpacity(layer || {}, style)
            object.material.transparent = style === 'both' || opacity < 0.96
            object.material.opacity = opacity
            object.material.depthWrite = style !== 'both' && opacity >= 0.96
            object.material.needsUpdate = true
          }
        }
        if (object.userData.role === 'contour') {
          object.visible = style === 'contour' || style === 'both'
          if (object.material) {
            object.material.needsUpdate = true
          }
        }
      })
      this.applyMeshColors()
      this.applyMeshEmphasis()
      this.renderScene()
    },

    /**
     * Draw a 3D wireframe highlight from the component bbox (component level).
     */
    applyComponentHighlights() {
      if (!this.highlightGroup) {
        return
      }
      while (this.highlightGroup.children.length) {
        const child = this.highlightGroup.children[0]
        this.highlightGroup.remove(child)
        if (child.geometry) {
          child.geometry.dispose()
        }
        if (child.material) {
          child.material.dispose()
        }
      }
      const highlights = this.componentHighlights || []
      if (!highlights.length) {
        this.renderScene()
        return
      }
      const spacing = (this.stackConfig && this.stackConfig.spacingUm) || { x: 1, y: 1, z: 1 }
      const sx = Number(spacing.x) || 1
      const sy = Number(spacing.y) || 1
      const sz = Number(spacing.z) || 1
      highlights.forEach((item) => {
        const bbox = item && item.bbox
        if (!bbox) {
          return
        }
        const zMin = Number(bbox.zMin) || 0
        const zMax = Number(bbox.zMax) || zMin
        const yMin = Number(bbox.yMin) || 0
        const yMax = Number(bbox.yMax) || yMin
        const xMin = Number(bbox.xMin) || 0
        const xMax = Number(bbox.xMax) || xMin
        const widthX = Math.max((zMax - zMin + 1) * sz, sz * 0.5)
        const heightY = Math.max((yMax - yMin + 1) * sy, sy * 0.5)
        const depthZ = Math.max((xMax - xMin + 1) * sx, sx * 0.5)
        const centerX = ((zMin + zMax) / 2 + 0.5) * sz
        const centerY = ((yMin + yMax) / 2 + 0.5) * sy
        const centerZ = ((xMin + xMax) / 2 + 0.5) * sx
        const geometry = new THREE.BoxGeometry(widthX, heightY, depthZ)
        const edges = new THREE.EdgesGeometry(geometry)
        geometry.dispose()
        const color = new THREE.Color(item.color || '#f59e0b')
        const material = new THREE.LineBasicMaterial({
          color,
          transparent: true,
          opacity: 0.95
        })
        const wireframe = markRaw(new THREE.LineSegments(edges, material))
        wireframe.position.set(centerX, centerY, centerZ)
        wireframe.userData.componentKey = item.key
        this.highlightGroup.add(wireframe)
      })
      this.renderScene()
    },

    /**
     * Emphasize/dim label meshes based on the component explorer selection.
     *
     * Parameters:
     *   none
     */
    applyMeshEmphasis() {
      if (!this.meshGroup) {
        return
      }
      const highlighted = new Set((this.highlightedLabelIds || []).map((id) => Number(id)))
      const dimmed = new Set((this.dimmedLabelIds || []).map((id) => Number(id)))
      const hasEmphasis = highlighted.size > 0
      const layers = this.getActiveLayers()
      this.meshGroup.children.forEach((object) => {
        const labelId = Number(object.userData.labelId)
        const labelName = object.userData.labelName || ''
        const layer = layers.find((item) => Number(item.labelId) === labelId) ||
          layers.find((item) => (item.labelName || '') === labelName) ||
          layers[0]
        const style = this.resolveLayerDisplayStyle(layer || {})
        const color = new THREE.Color((layer && layer.color) || this.meshColor)
        if (!object.material) {
          return
        }
        if (object.userData.role === 'solid') {
          const isHighlighted = hasEmphasis && highlighted.has(labelId)
          const isDimmed = hasEmphasis && dimmed.has(labelId)
          const opacity = this.resolveLayerOpacity(
            layer || {},
            style,
            isHighlighted ? 'highlight' : (isDimmed ? 'dim' : '')
          )
          object.material.transparent = opacity < 1
          object.material.opacity = opacity
          object.material.depthWrite = style !== 'both' && opacity >= 0.96
          object.material.clippingPlanes = this.activeClipPlane ? [this.activeClipPlane] : []
          if (object.material.emissive) {
            object.material.emissive = isHighlighted ? color.clone().multiplyScalar(0.45) : new THREE.Color(0x000000)
            object.material.emissiveIntensity = isHighlighted ? 0.35 : 0
          }
        }
        if (object.userData.role === 'contour') {
          const isHighlighted = hasEmphasis && highlighted.has(labelId)
          const isDimmed = hasEmphasis && dimmed.has(labelId)
          object.visible = style === 'contour' || style === 'both'
          object.material.clippingPlanes = this.activeClipPlane ? [this.activeClipPlane] : []
          object.material.opacity = isDimmed ? 0.2 : (isHighlighted ? 1 : 1)
          object.material.color = isHighlighted ? color.clone().offsetHSL(0, 0, 0.15) : color
        }
        object.material.needsUpdate = true
      })
      this.renderScene()
    },

    /**
     * Apply a display-only clipping plane to mesh materials.
     */
    applyClippingPlane() {
      if (!this.meshGroup || !this.meshGroup.children.length || !this.clipEnabled) {
        this.activeClipPlane = null
      } else {
        const box = new THREE.Box3().setFromObject(this.meshGroup)
        if (box.isEmpty()) {
          this.activeClipPlane = null
        } else {
          const axis = ['x', 'y', 'z'].includes(this.clipAxis) ? this.clipAxis : 'z'
          const pct = Math.max(0, Math.min(100, Number(this.clipPosition) || 0)) / 100
          const min = box.min[axis]
          const max = box.max[axis]
          const value = min + (max - min) * pct
          const normal = new THREE.Vector3(
            axis === 'x' ? 1 : 0,
            axis === 'y' ? 1 : 0,
            axis === 'z' ? 1 : 0
          )
          this.activeClipPlane = new THREE.Plane(normal, -value)
        }
      }
      if (this.renderer) {
        this.renderer.localClippingEnabled = Boolean(this.activeClipPlane)
      }
      const planes = this.activeClipPlane ? [this.activeClipPlane] : []
      ;[this.meshGroup, this.highlightGroup].forEach((group) => {
        if (!group) {
          return
        }
        group.traverse((object) => {
          if (object.material) {
            object.material.clippingPlanes = planes
            object.material.needsUpdate = true
          }
        })
      })
      this.renderScene()
    },

    /**
     * Apply visual Z-axis exaggeration.
     *
     * Parameters:
     *   none
     */
    applyZExaggeration() {
      if (!this.contentGroup) {
        return
      }
      const exaggeration = Math.max(Number(this.zExaggeration) || 1, 0.01)
      this.contentGroup.scale.set(exaggeration, 1, 1)
      this.contentGroup.updateMatrixWorld(true)
      this.renderScene()
    },

    /**
     * Adjust the camera position from the overall bounding box.
     *
     * Parameters:
     *   none
     */
    fitCameraToContent() {
      if (!this.contentGroup || !this.camera || !this.controls) {
        return
      }
      const targets = []
      if (this.showMesh && this.meshGroup && this.meshGroup.children.length) {
        targets.push(this.meshGroup)
      }
      if (this.showStack && this.stackGroup && this.stackGroup.children.length) {
        targets.push(this.stackGroup)
      }
      if (!targets.length) {
        return
      }
      const box = new THREE.Box3()
      targets.forEach((group) => {
        box.expandByObject(group)
      })
      if (box.isEmpty()) {
        return
      }
      const size = new THREE.Vector3()
      box.getSize(size)
      const center = new THREE.Vector3()
      box.getCenter(center)
      const maxDim = Math.max(size.x, size.y, size.z, 0.001)
      const distance = maxDim * 2.2
      this.camera.near = Math.max(maxDim / 1000, 0.001)
      this.camera.far = maxDim * 100
      this.camera.updateProjectionMatrix()
      this.camera.position.set(
        center.x + distance * 0.8,
        center.y + distance * 0.65,
        center.z + distance * 0.9
      )
      this.controls.target.copy(center)
      this.controls.update()
    },

    /**
     * Reset the camera view (called by the parent component).
     *
     * Parameters:
     *   none
     */
    resetCamera() {
      this.fitCameraToContent()
    },

    /**
     * Release Three.js resources.
     *
     * Parameters:
     *   none
     */
    disposeScene() {
      if (this.animationId) {
        window.cancelAnimationFrame(this.animationId)
        this.animationId = null
      }
      if (this.resizeObserver) {
        this.resizeObserver.disconnect()
        this.resizeObserver = null
      }
      this.clearMeshGroup()
      this.clearStackGroup()
      if (this.highlightGroup) {
        while (this.highlightGroup.children.length) {
          const child = this.highlightGroup.children[0]
          this.highlightGroup.remove(child)
          if (child.geometry) {
            child.geometry.dispose()
          }
          if (child.material) {
            child.material.dispose()
          }
        }
      }
      // Release the environment map
      if (this.scene) {
        this.scene.environment = null
      }
      if (this.envMapTexture) {
        this.envMapTexture.dispose()
        this.envMapTexture = null
      }
      if (this.controls) {
        this.controls.removeEventListener('change', this.markNeedsRender)
      }
      if (this.renderer) {
        this.renderer.dispose()
        const canvas = this.renderer.domElement
        if (canvas && canvas.parentNode) {
          canvas.parentNode.removeChild(canvas)
        }
      }
      this.renderer = null
      this.scene = null
      this.camera = null
      this.controls = null
      this.contentGroup = null
      this.meshGroup = null
      this.highlightGroup = null
      this.stackGroup = null
    },
  }
}

