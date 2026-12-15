import * as THREE from 'three'
import { markRaw } from 'vue'
import { PLYLoader } from 'three/examples/jsm/loaders/PLYLoader.js'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { getToken } from '../../../../utils/auth.js'

export default {
  methods: {
    /**
     * Get the list of mesh layers to load.
     *
     * Parameters:
     *   None
     */
    getActiveLayers() {
      if (this.meshLayers && this.meshLayers.length) {
        return this.meshLayers.filter((item) => item && item.url)
      }
      if (this.meshUrl) {
        return [{
          url: this.meshUrl,
          color: this.meshColor,
          labelName: ''
        }]
      }
      return []
    },

    /**
     * Clear the current mesh objects.
     *
     * Parameters:
     *   None
     */
    clearMeshGroup() {
      if (!this.meshGroup) {
        return
      }
      while (this.meshGroup.children.length) {
        const child = this.meshGroup.children[0]
        this.meshGroup.remove(child)
        this.disposeObject(child)
      }
    },

    /**
     * Append a stable cache key to the URL (avoids re-downloading the PLY on every reload).
     *
     * Parameters:
     *   url: mesh URL
     *   layer: mesh layer config
     */
    buildMeshRequestUrl(url, layer) {
      if (!url) {
        return url
      }
      const cacheKey = layer && (layer.cacheKey || layer.jobName || layer.createdAt)
      if (!cacheKey) {
        return url
      }
      const separator = url.includes('?') ? '&' : '?'
      return `${url}${separator}v=${encodeURIComponent(String(cacheKey))}`
    },

    /**
     * Build the mesh layer signature.
     *
     * Parameters:
     *   layers: list of mesh layers
     */
    buildLayerSignature(layers) {
      return (layers || [])
        .map((item) => `${item.url || ''}|${item.cacheKey || ''}|${item.labelName || ''}|${item.displayStyle || ''}|${item.opacity || ''}`)
        .join(';;')
    },

    /**
     * Get the display style of a layer.
     *
     * Parameters:
     *   layer: mesh layer config
     */
    resolveLayerDisplayStyle(layer) {
      return layer.displayStyle || this.displayStyle || 'both'
    },

    resolveLayerOpacity(layer, style, emphasized = '') {
      const defaultOpacity = style === 'both' ? 0.42 : 0.96
      const requestedOpacity = Number(layer && layer.opacity)
      let opacity = Number.isFinite(requestedOpacity)
        ? Math.max(0.05, Math.min(1, requestedOpacity))
        : defaultOpacity
      if (emphasized === 'highlight') {
        opacity = Math.max(opacity, 0.92)
      } else if (emphasized === 'dim') {
        opacity = Math.min(opacity, 0.14)
      }
      return opacity
    },

    /**
     * Create solid-surface and outline objects for the mesh.
     *
     * Parameters:
     *   geometry: mesh geometry
     *   layer: mesh layer config
     */
    createMeshObjects(geometry, layer) {
      const style = this.resolveLayerDisplayStyle(layer)
      const color = new THREE.Color(layer.color || '#22c55e')
      const opacity = this.resolveLayerOpacity(layer, style)
      const useOpaqueDepth = style !== 'both' && opacity >= 0.96
      const objects = []
      const material = new THREE.MeshPhysicalMaterial({
        color,
        roughness: 0.38,
        metalness: 0.02,
        clearcoat: 0.35,
        clearcoatRoughness: 0.42,
        envMapIntensity: 1.0,
        flatShading: false,
        transparent: !useOpaqueDepth && (style === 'both' || opacity < 0.96),
        opacity,
        side: THREE.DoubleSide,
        depthWrite: useOpaqueDepth,
        clippingPlanes: this.activeClipPlane ? [this.activeClipPlane] : []
      })
      const mesh = markRaw(new THREE.Mesh(geometry, material))
      mesh.userData.role = 'solid'
      mesh.userData.labelName = layer.labelName || ''
      mesh.userData.labelId = layer.labelId
      objects.push(mesh)

      const edgeGeometry = new THREE.EdgesGeometry(geometry, 18)
      const edgeMaterial = new THREE.LineBasicMaterial({
        color,
        transparent: true,
        opacity: style === 'contour' ? 0.95 : 0.28,
        depthWrite: false,
        clippingPlanes: this.activeClipPlane ? [this.activeClipPlane] : []
      })
      const edges = markRaw(new THREE.LineSegments(edgeGeometry, edgeMaterial))
      edges.userData.role = 'contour'
      edges.userData.labelName = layer.labelName || ''
      edges.userData.labelId = layer.labelId
      edges.visible = style !== 'fill'
      objects.push(edges)
      return objects
    },

    /**
     * Load a single PLY mesh.
     *
     * Parameters:
     *   layer: mesh layer config
     */
    loadPlyLayer(layer) {
      const loader = new PLYLoader()
      const requestUrl = this.buildMeshRequestUrl(layer.url, layer)
      return new Promise((resolve, reject) => {
        loader.load(
          requestUrl,
          (geometry) => {
            geometry.computeVertexNormals()
            const objects = this.createMeshObjects(geometry, layer)
            resolve(objects)
          },
          undefined,
          (loadError) => {
            reject(loadError)
          }
        )
      })
    },

    /**
     * Load a single GLB mesh.
     *
     * Parameters:
     *   layer: mesh layer config
     */
    loadGlbLayer(layer) {
      const loader = new GLTFLoader()
      const requestUrl = this.buildMeshRequestUrl(layer.url, layer)
      return new Promise((resolve, reject) => {
        loader.load(
          requestUrl,
          (gltf) => {
            const geometries = []
            gltf.scene.traverse((child) => {
              if (child.isMesh && child.geometry) {
                geometries.push(child.geometry)
              }
            })
            if (!geometries.length) {
              reject(new Error(this.$t('sbfsem.viewer.errors.glbNoMeshFound')))
              return
            }
            const geometry = geometries[0]
            geometry.computeVertexNormals()
            resolve(this.createMeshObjects(geometry, layer))
          },
          undefined,
          (loadError) => {
            reject(loadError)
          }
        )
      })
    },

    /**
     * Load a mesh layer by format; fall back to PLY if GLB fails.
     *
     * Parameters:
     *   layer: mesh layer config
     */
    loadMeshLayer(layer) {
      const format = layer.format || (String(layer.url || '').toLowerCase().includes('.glb') ? 'glb' : 'ply')
      if (format === 'glb') {
        return this.loadGlbLayer(layer)
          .catch(() => {
            const fallbackUrl = layer.fallbackUrl || ''
            if (!fallbackUrl || fallbackUrl === layer.url) {
              return this.loadPlyLayer(layer)
            }
            return this.loadPlyLayer({
              ...layer,
              url: fallbackUrl,
              format: 'ply'
            })
          })
      }
      return this.loadPlyLayer(layer)
    },

    /**
     * Decide from the layer signature whether the mesh must be reloaded.
     *
     * Parameters:
     *   signature: mesh layer signature
     */
    shouldSkipReload(signature) {
      if (!signature) {
        return true
      }
      if (signature === this.activeLayerSignature && this.meshGroup && this.meshGroup.children.length > 0) {
        return true
      }
      if (signature === this.loadingLayerSignature && this.loading) {
        return true
      }
      return false
    },

    /**
     * Trigger a mesh reload (debounced).
     *
     * Parameters:
     *   None
     */
    scheduleReloadMesh() {
      const signature = this.buildLayerSignature(this.getActiveLayers())
      if (this.shouldSkipReload(signature)) {
        return
      }
      if (signature === this.scheduledLayerSignature) {
        return
      }
      this.scheduledLayerSignature = signature
      if (this.reloadTimer) {
        clearTimeout(this.reloadTimer)
      }
      this.reloadTimer = window.setTimeout(() => {
        this.reloadTimer = null
        const latestSignature = this.buildLayerSignature(this.getActiveLayers())
        this.scheduledLayerSignature = ''
        if (this.shouldSkipReload(latestSignature)) {
          return
        }
        this.reloadMeshNow()
      }, 80)
    },

    /**
     * Legacy call entry, kept for compatibility.
     *
     * Parameters:
     *   None
     */
    reloadMesh() {
      this.scheduleReloadMesh()
    },

    /**
     * Perform the mesh loading.
     *
     * Parameters:
     *   None
     */
    reloadMeshNow() {
      const layers = this.getActiveLayers()
      const signature = this.buildLayerSignature(layers)

      if (!layers.length) {
        if (this.activeLayerSignature) {
          this.reloadToken += 1
          this.loadingLayerSignature = ''
          this.clearMeshGroup()
          this.activeLayerSignature = ''
        }
        this.loading = false
        this.applyContentVisibility()
        this.fitCameraToContent()
        return
      }
      if (!this.meshGroup) {
        this.$nextTick(() => {
          if (this.meshGroup) {
            this.reloadMeshNow()
          }
        })
        return
      }
      if (signature === this.activeLayerSignature && this.meshGroup.children.length > 0) {
        this.applyMeshColors()
        this.applyZExaggeration()
        this.applyContentVisibility()
        return
      }

      const token = this.reloadToken + 1
      this.reloadToken = token
      this.loadingLayerSignature = signature
      this.loading = true
      this.error = ''
      this.clearMeshGroup()

      let chain = Promise.resolve()
      const meshObjects = []
      layers.forEach((layer) => {
        chain = chain.then(() => {
          if (token !== this.reloadToken) {
            return null
          }
          return this.loadMeshLayer(layer).then((objects) => {
            if (token !== this.reloadToken) {
              objects.forEach((object) => this.disposeObject(object))
              return null
            }
            meshObjects.push(...objects)
            return objects
          })
        })
      })

      chain
        .then(() => {
          if (token !== this.reloadToken || !this.meshGroup) {
            return
          }
          if (!meshObjects.length) {
            this.loading = false
            this.loadingLayerSignature = ''
            return
          }
          const combined = new THREE.Box3()
          meshObjects.forEach((object) => {
            if (object.geometry) {
              if (!object.geometry.boundingBox) {
                object.geometry.computeBoundingBox()
              }
              combined.union(object.geometry.boundingBox)
            }
          })
          const center = new THREE.Vector3()
          combined.getCenter(center)
          this.reconstructionCenter = center.clone()
          this.reconstructionBounds = {
            min: combined.min.clone(),
            max: combined.max.clone()
          }
          meshObjects.forEach((object) => {
            object.userData.reconstructionCenter = center.clone()
            if (object.geometry && object.geometry.translate) {
              object.geometry.translate(-center.x, -center.y, -center.z)
              object.geometry.computeBoundingBox()
            }
            this.meshGroup.add(object)
          })
          this.meshGroup.position.set(0, 0, 0)
          this.applyZExaggeration()
          this.meshGroup.updateMatrixWorld(true)
          this.activeLayerSignature = signature
          this.loadingLayerSignature = ''
          this.loading = false
          this.applyMeshDisplayStyle()
          this.applyComponentHighlights()
          this.applyContentVisibility()
          this.applyClippingPlane()
          // After the mesh is placed, shift the annotation planes by the same center so they coincide
          if (this.stackPlanes && this.stackPlanes.length && typeof this.centerStackGroup === 'function') {
            this.centerStackGroup()
          }
          this.fitCameraToContent()
          // Redraw once right after loading (with on-demand rendering it would only appear after dragging)
          this.markNeedsRender()
          this.$nextTick(() => {
            this.handleResize()
            this.markNeedsRender()
            if (typeof this.renderScene === 'function') {
              this.renderScene()
            }
          })
        })
        .catch((loadError) => {
          if (token !== this.reloadToken) {
            return
          }
          this.loading = false
          this.loadingLayerSignature = ''
          this.error = loadError && loadError.message
            ? loadError.message
            : this.$t('sbfsem.viewer.errors.meshLoadFailed')
        })
        .then(() => {
          // If this load is still the latest, hide the "loading mesh" text on success or early return
          if (token === this.reloadToken) {
            this.loading = false
            this.markNeedsRender()
          }
        })
    },
  }
}

