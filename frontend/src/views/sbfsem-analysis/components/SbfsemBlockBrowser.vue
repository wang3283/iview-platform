<template>
  <div class="sbfsem-block-browser">
    <div ref="containerRef" class="sbfsem-block-browser-canvas" />
    <div v-if="loading" class="sbfsem-block-browser-status">
      {{ statusText }}
    </div>
    <div v-else-if="error" class="sbfsem-block-browser-status is-error">
      {{ error }}
    </div>
    <div v-else class="sbfsem-block-browser-hint">
      {{ hintText }}
    </div>
  </div>
</template>

<script>
import { markRaw } from 'vue'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { getToken } from '../../../utils/auth.js'

const VERTEX_SHADER = `
varying vec3 vLocalPos;
void main() {
  // position is in local geometry coordinates (not multiplied by mesh.scale); consistent with uBox* / worldToLocal camera
  vLocalPos = position;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`

// Opaque first-hit sampling; slab clipping along the sweep axis and thickness
// Voxels below the window lower limit are treated as resin/background and skipped, so a gray block does not cover the sample
const FRAGMENT_SHADER = `
precision highp float;
precision highp sampler3D;

uniform sampler3D uVolume;
uniform vec3 uShape;
uniform vec3 uBoxMin;
uniform vec3 uBoxMax;
uniform vec3 uCamPos;
uniform float uWindowMin;
uniform float uWindowMax;
uniform float uSteps;
uniform float uSlabMin;
uniform float uSlabMax;
uniform float uOpacity;
// Sweep axis: 0=X 1=Y 2=Z (voxel/local coordinates, same as Data3DTexture)
uniform float uSlabAxis;

varying vec3 vLocalPos;

vec2 hitBox(vec3 orig, vec3 dir, vec3 bmin, vec3 bmax) {
  vec3 inv = 1.0 / dir;
  vec3 t0 = (bmin - orig) * inv;
  vec3 t1 = (bmax - orig) * inv;
  vec3 tmin = min(t0, t1);
  vec3 tmax = max(t0, t1);
  float tNear = max(max(tmin.x, tmin.y), tmin.z);
  float tFar = min(min(tmax.x, tmax.y), tmax.z);
  return vec2(tNear, tFar);
}

float sampleDensity(vec3 p) {
  vec3 uvw = (p - uBoxMin) / max(uBoxMax - uBoxMin, vec3(1e-5));
  uvw = clamp(uvw, 0.0, 1.0);
  // UnsignedByte RedFormat -> [0,1], restored to 0-255 to match the window width
  return texture(uVolume, uvw).r * 255.0;
}

void main() {
  vec3 rayDir = normalize(vLocalPos - uCamPos);
  // Clip the sweep slab along the selected axis (local coordinates aligned with volume axes: X/Y/Z)
  vec3 bmin = uBoxMin;
  vec3 bmax = uBoxMax;
  float lo = clamp(uSlabMin, 0.0, 1.0);
  float hi = clamp(uSlabMax, 0.0, 1.0);
  if (uSlabAxis < 0.5) {
    bmin.x = mix(uBoxMin.x, uBoxMax.x, lo);
    bmax.x = mix(uBoxMin.x, uBoxMax.x, hi);
    if (bmax.x <= bmin.x + 1e-4) discard;
  } else if (uSlabAxis < 1.5) {
    bmin.y = mix(uBoxMin.y, uBoxMax.y, lo);
    bmax.y = mix(uBoxMin.y, uBoxMax.y, hi);
    if (bmax.y <= bmin.y + 1e-4) discard;
  } else {
    bmin.z = mix(uBoxMin.z, uBoxMax.z, lo);
    bmax.z = mix(uBoxMin.z, uBoxMax.z, hi);
    if (bmax.z <= bmin.z + 1e-4) discard;
  }
  vec2 tHit = hitBox(uCamPos, rayDir, bmin, bmax);
  if (tHit.x > tHit.y || tHit.y < 0.0) {
    discard;
  }
  float t0 = max(tHit.x, 0.0);
  float t1 = tHit.y;
  float len = t1 - t0;
  if (len <= 1e-5) {
    discard;
  }
  // First hit: skip background below the window lower limit along the ray, shade opaquely once tissue is hit (no alpha accumulation)
  float steps = max(uSteps, 32.0);
  float dt = len / steps;
  vec3 pos = uCamPos + rayDir * (t0 + dt * 0.5);
  float thr = max(uWindowMin, 0.0);
  float dens = -1.0;
  bool hit = false;
  for (float i = 0.0; i < 384.0; i++) {
    if (i >= steps) break;
    float d = sampleDensity(pos);
    if (d >= thr) {
      dens = d;
      hit = true;
      break;
    }
    pos += rayDir * dt;
  }
  if (!hit) {
    discard;
  }
  float winSpan = max(uWindowMax - uWindowMin, 1.0);
  float n = clamp((dens - uWindowMin) / winSpan, 0.0, 1.0);
  float gain = clamp(uOpacity, 0.05, 1.0);
  gl_FragColor = vec4(vec3(n * gain), 1.0);
}
`

export default {
  name: 'SbfsemBlockBrowser',
  props: {
    brickMeta: {
      type: Object,
      default: null
    },
    transferFunction: {
      type: Object,
      // The per-slice stretched brick already matches 2D; full window + opaque gain = 1
      default: () => ({ windowMin: 0, windowMax: 255, opacity: 1 })
    },
    // Sweep: start/end fraction (0-1) of the slab along the selected axis
    slabMin: {
      type: Number,
      default: 0
    },
    slabMax: {
      type: Number,
      default: 1
    },
    // Sweep axis: x / y / z (voxel coordinates; z = stacking direction)
    slabAxis: {
      type: String,
      default: 'z'
    },
    autoRotate: {
      type: Boolean,
      default: false
    },
    active: {
      type: Boolean,
      default: true
    },
    height: {
      type: String,
      default: '100%'
    }
  },
  emits: ['ready', 'error'],
  data() {
    return {
      loading: false,
      error: '',
      statusText: this.$t('sbfsem.viewer.block.loading'),
      volumeTexture: null,
      volumeData: null,
      shapeZyx: [0, 0, 0],
      spacingUm: { z: 1, y: 1, x: 1 },
      displaySizeUm: null,
      physicalExtentUm: null,
      sampling: { zStep: 1, xyStep: 1 },
      needsRender: true,
      renderer: null,
      scene: null,
      camera: null,
      controls: null,
      volumeMesh: null,
      material: null,
      animationId: 0,
      resizeObserver: null
    }
  },
  computed: {
    hintText() {
      const axis = String(this.slabAxis || 'z').toUpperCase()
      const mode = this.brickMeta && this.brickMeta.contrastMode
      const contrastHint = mode === 'per_slice_p1_p99'
        ? this.$t('sbfsem.viewer.block.contrastHint')
        : ''
      return this.$t('sbfsem.viewer.block.hint', { axis }) + contrastHint
    }
  },
  watch: {
    brickMeta: {
      deep: false,
      handler() {
        this.loadVolumeData()
      }
    },
    transferFunction: {
      deep: true,
      handler() {
        this.syncTransferFunction()
        this.requestRender()
      }
    },
    slabMin() {
      this.syncSlab()
      this.requestRender()
    },
    slabMax() {
      this.syncSlab()
      this.requestRender()
    },
    slabAxis() {
      this.syncSlab()
      this.requestRender()
    },
    autoRotate(value) {
      if (this.controls) {
        this.controls.autoRotate = Boolean(value)
        this.controls.autoRotateSpeed = 1.2
      }
      this.requestRender()
    },
    active(value) {
      if (value) {
        this.startLoop()
        this.handleResize()
        this.requestRender()
      } else {
        this.stopLoop()
      }
    }
  },
  mounted() {
    this.initScene()
    this.loadVolumeData()
    this.startLoop()
    if (typeof ResizeObserver !== 'undefined') {
      this.resizeObserver = new ResizeObserver(() => this.handleResize())
      if (this.$refs.containerRef) {
        this.resizeObserver.observe(this.$refs.containerRef)
      }
    }
    window.addEventListener('resize', this.handleResize)
  },
  beforeUnmount() {
    window.removeEventListener('resize', this.handleResize)
    if (this.resizeObserver) {
      this.resizeObserver.disconnect()
      this.resizeObserver = null
    }
    this.disposeScene()
  },
  methods: {
    /**
     * Initialize the Three scene and block material.
     */
    initScene() {
      const container = this.$refs.containerRef
      if (!container) {
        return
      }
      const width = Math.max(container.clientWidth, 1)
      const heightPx = Math.max(container.clientHeight, 1)
      const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false })
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
      renderer.setSize(width, heightPx)
      renderer.setClearColor(0xc5c8e0, 1)
      container.appendChild(renderer.domElement)
      const scene = new THREE.Scene()
      const camera = new THREE.PerspectiveCamera(40, width / heightPx, 0.01, 200)
      camera.position.set(1.8, 1.2, 1.8)
      const controls = new OrbitControls(camera, renderer.domElement)
      controls.enableDamping = true
      controls.dampingFactor = 0.08
      controls.autoRotate = Boolean(this.autoRotate)
      controls.autoRotateSpeed = 1.2
      controls.addEventListener('change', () => this.requestRender())
      const material = new THREE.ShaderMaterial({
        uniforms: {
          uVolume: { value: null },
          uShape: { value: new THREE.Vector3(1, 1, 1) },
          // The local geometry box is always [-0.5,0.5]; physical scale is handled by mesh.scale
          uBoxMin: { value: new THREE.Vector3(-0.5, -0.5, -0.5) },
          uBoxMax: { value: new THREE.Vector3(0.5, 0.5, 0.5) },
          uCamPos: { value: new THREE.Vector3() },
          uWindowMin: { value: 0 },
          uWindowMax: { value: 255 },
          // First-hit step count; with a window lower limit > 0, enough steps are needed to pass through thick resin
          uSteps: { value: 160 },
          uSlabMin: { value: 0 },
          uSlabMax: { value: 1 },
          uOpacity: { value: 1 },
          uSlabAxis: { value: 2 }
        },
        vertexShader: VERTEX_SHADER,
        fragmentShader: FRAGMENT_SHADER,
        transparent: false,
        side: THREE.BackSide,
        depthWrite: true
      })
      const geometry = new THREE.BoxGeometry(1, 1, 1)
      const mesh = new THREE.Mesh(geometry, material)
      mesh.visible = false
      scene.add(mesh)
      this.renderer = markRaw(renderer)
      this.scene = markRaw(scene)
      this.camera = markRaw(camera)
      this.controls = markRaw(controls)
      this.material = markRaw(material)
      this.volumeMesh = markRaw(mesh)
      this.syncTransferFunction()
      this.syncSlab()
    },
    /**
     * Sync window width / brightness gain to the shader.
     */
    syncTransferFunction() {
      if (!this.material) {
        return
      }
      const tf = this.transferFunction || {}
      this.material.uniforms.uWindowMin.value = Number(tf.windowMin)
      this.material.uniforms.uWindowMax.value = Number(tf.windowMax)
      // Brightness gain; default 1, same as 2D slices (no translucent darkening)
      const opacity = Number(tf.opacity)
      this.material.uniforms.uOpacity.value = Number.isFinite(opacity)
        ? Math.max(0.05, Math.min(1, opacity))
        : 1
    },
    /**
     * Sync the sweep range and axis.
     */
    syncSlab() {
      if (!this.material) {
        return
      }
      let lo = Number(this.slabMin)
      let hi = Number(this.slabMax)
      if (!Number.isFinite(lo)) lo = 0
      if (!Number.isFinite(hi)) hi = 1
      lo = Math.max(0, Math.min(1, lo))
      hi = Math.max(0, Math.min(1, hi))
      if (hi < lo) {
        const tmp = lo
        lo = hi
        hi = tmp
      }
      // Keep a minimum thickness for very thin slabs so they do not vanish
      if (hi - lo < 0.01) {
        hi = Math.min(1, lo + 0.01)
      }
      this.material.uniforms.uSlabMin.value = lo
      this.material.uniforms.uSlabMax.value = hi
      const axis = String(this.slabAxis || 'z').toLowerCase()
      this.material.uniforms.uSlabAxis.value = axis === 'x' ? 0 : axis === 'y' ? 1 : 2
    },
    fetchBinary(url) {
      if (!url) {
        return Promise.reject(new Error(this.$t('sbfsem.viewer.block.missingUrl')))
      }
      const token = getToken()
      const headers = {}
      if (token) {
        headers.Authorization = `Bearer ${token}`
      }
      let finalUrl = url
      if (token && !String(url).includes('access_token=')) {
        finalUrl = `${url}${url.includes('?') ? '&' : '?'}access_token=${encodeURIComponent(token)}`
      }
      return fetch(finalUrl, { headers, credentials: 'same-origin' }).then((response) => {
        if (!response.ok) {
          throw new Error(this.$t('sbfsem.viewer.block.loadFailed', { status: response.status }))
        }
        return response.arrayBuffer()
      })
    },
    /**
     * Fetch the volume brick raw data and upload it as a 3D texture.
     */
    loadVolumeData() {
      const meta = this.brickMeta
      if (!meta || !meta.rawUrl) {
        return
      }
      this.loading = true
      this.error = ''
      this.statusText = this.$t('sbfsem.viewer.block.loadingLarge')
      const shape = (meta.shapeZyx || []).map((v) => Number(v) || 0)
      if (shape.length !== 3 || shape.some((v) => v <= 0)) {
        this.loading = false
        this.error = this.$t('sbfsem.viewer.block.invalidSize')
        return
      }
      this.shapeZyx = shape
      // Physical spacing is used for measurement; display size prefers the back end displaySizeUm (Z stretch already corrected)
      this.spacingUm = meta.spacingUm || { z: 1, y: 1, x: 1 }
      this.displaySizeUm = meta.displaySizeUm || null
      this.physicalExtentUm = meta.physicalExtentUm || null
      this.sampling = meta.sampling || { zStep: 1, xyStep: 1 }
      const bust = meta.clientCacheBust || meta.fingerprint || Date.now()
      const rawUrl = `${meta.rawUrl}${String(meta.rawUrl).includes('?') ? '&' : '?'}t=${encodeURIComponent(String(bust))}`
      this.fetchBinary(rawUrl)
        .then((buffer) => {
          const expected = shape[0] * shape[1] * shape[2]
          const data = new Uint8Array(buffer)
          if (data.length < expected) {
            throw new Error(this.$t('sbfsem.viewer.block.bytesShort', { got: data.length, expected }))
          }
          this.volumeData = data.subarray(0, expected)
          this.uploadVolumeTexture()
          if (this.volumeMesh) {
            this.volumeMesh.visible = true
          }
          this.fitCameraToVolume()
          this.loading = false
          this.requestRender()
          this.$emit('ready', { shapeZyx: shape })
        })
        .catch((error) => {
          this.loading = false
          this.error = (error && error.message) || this.$t('sbfsem.viewer.block.failed')
          this.$emit('error', this.error)
        })
    },
    uploadVolumeTexture() {
      const [z, y, x] = this.shapeZyx
      if (this.volumeTexture) {
        this.volumeTexture.dispose()
      }
      const tex = new THREE.Data3DTexture(this.volumeData, x, y, z)
      tex.format = THREE.RedFormat
      tex.type = THREE.UnsignedByteType
      tex.minFilter = THREE.LinearFilter
      tex.magFilter = THREE.LinearFilter
      tex.unpackAlignment = 1
      tex.needsUpdate = true
      this.volumeTexture = markRaw(tex)
      this.material.uniforms.uVolume.value = tex
      this.material.uniforms.uShape.value.set(x, y, z)
      this.updateBoxSize()
    },
    /**
     * Compute the display bounding box size from physical spacing (µm).
     * Prefers the back end displaySizeUm; physicalExtentUm limits Z to no more than the ROI physical thickness.
     */
    resolveDisplaySize() {
      const preset = this.displaySizeUm
      if (preset && Number(preset.x) > 0 && Number(preset.y) > 0 && Number(preset.z) > 0) {
        return {
          sizeX: Math.max(1e-6, Number(preset.x)),
          sizeY: Math.max(1e-6, Number(preset.y)),
          sizeZ: Math.max(1e-6, Number(preset.z))
        }
      }
      const [zd, yd, xd] = this.shapeZyx
      const sampling = this.sampling || {}
      const zStep = Math.max(1, Number(sampling.zStep) || 1)
      const xyStep = Math.max(1, Number(sampling.xyStep) || 1)
      let sx = Math.max(Number(this.spacingUm.x) || 0, 0)
      let sy = Math.max(Number(this.spacingUm.y) || 0, 0)
      let sz = Math.max(Number(this.spacingUm.z) || 0, 0)
      const physX = xd * (sx || 1)
      const physY = yd * (sy || 1)
      let physZ = zd * (sz || 1)
      const extent = this.physicalExtentUm
      if (extent && Number(extent.z) > 0 && physZ > Number(extent.z) * 1.01) {
        sz = Number(extent.z) / Math.max(1, zd)
        physZ = Number(extent.z)
      }
      const maxP = Math.max(physX, physY, physZ)
      const minP = Math.min(physX, physY, physZ)
      const clamped = Boolean(this.spacingUm && this.spacingUm.clamped)
      const mode = this.spacingUm && this.spacingUm.mode
      if (
        !sx || !sy || !sz ||
        clamped ||
        mode === 'source_isotropic_steps' ||
        (minP > 0 && maxP / minP > 8)
      ) {
        sx = xyStep
        sy = xyStep
        sz = zStep
      }
      let sizeX = Math.max(1e-6, xd * sx)
      let sizeY = Math.max(1e-6, yd * sy)
      let sizeZ = Math.max(1e-6, zd * sz)
      if (extent && Number(extent.z) > 0 && sizeZ > Number(extent.z) * 1.01) {
        sizeZ = Number(extent.z)
      }
      return { sizeX, sizeY, sizeZ }
    },
    /**
     * Set the box proportions: local axes aligned with the volume; rotation points the stacking axis along world Y.
     */
    updateBoxSize() {
      if (!this.volumeMesh || !this.material) {
        return
      }
      const { sizeX, sizeY, sizeZ } = this.resolveDisplaySize()
      this.volumeMesh.scale.set(sizeX, sizeY, sizeZ)
      this.volumeMesh.rotation.set(-Math.PI / 2, 0, 0)
      this.material.uniforms.uBoxMin.value.set(-0.5, -0.5, -0.5)
      this.material.uniforms.uBoxMax.value.set(0.5, 0.5, 0.5)
    },
    fitCameraToVolume() {
      if (!this.camera || !this.controls || !this.volumeMesh) {
        return
      }
      const { sizeX, sizeY, sizeZ } = this.resolveDisplaySize()
      const worldW = sizeX
      const worldH = sizeZ
      const worldD = sizeY
      const halfDiag = 0.5 * Math.sqrt(worldW ** 2 + worldH ** 2 + worldD ** 2) || 50
      const vFov = (Number(this.camera.fov) || 40) * Math.PI / 180
      const aspect = Math.max(0.2, Number(this.camera.aspect) || 1)
      const hFov = 2 * Math.atan(Math.tan(vFov * 0.5) * aspect)
      const fitByV = halfDiag / Math.tan(Math.max(vFov * 0.5, 1e-4))
      const fitByH = halfDiag / Math.tan(Math.max(hFov * 0.5, 1e-4))
      const fitDist = Math.max(fitByV, fitByH) * 1.75
      this.camera.near = Math.max(fitDist * 0.002, 0.05)
      this.camera.far = Math.max(fitDist * 40, halfDiag * 40, 2000)
      this.camera.updateProjectionMatrix()
      const dir = new THREE.Vector3(0.92, 0.28, 0.72).normalize()
      this.camera.position.copy(dir.multiplyScalar(fitDist))
      this.controls.target.set(0, 0, 0)
      this.controls.minDistance = Math.max(0.2, halfDiag * 0.04, fitDist * 0.025)
      this.controls.maxDistance = Math.max(fitDist * 12, halfDiag * 40)
      this.controls.update()
      this.requestRender()
    },
    requestRender() {
      this.needsRender = true
    },
    startLoop() {
      if (this.animationId) {
        return
      }
      const tick = () => {
        this.animationId = window.requestAnimationFrame(tick)
        if (!this.active) {
          return
        }
        if (this.controls) {
          this.controls.update()
        }
        if (this.needsRender || (this.controls && this.controls.autoRotate)) {
          this.renderFrame()
          this.needsRender = false
        }
      }
      tick()
    },
    stopLoop() {
      if (this.animationId) {
        window.cancelAnimationFrame(this.animationId)
        this.animationId = 0
      }
    },
    renderFrame() {
      if (!this.renderer || !this.scene || !this.camera || !this.material) {
        return
      }
      const worldPos = new THREE.Vector3()
      this.camera.getWorldPosition(worldPos)
      // worldToLocal includes scale/rotation, in the same space as vLocalPos (geometry coordinates)
      this.volumeMesh.worldToLocal(worldPos)
      this.material.uniforms.uCamPos.value.copy(worldPos)
      this.renderer.render(this.scene, this.camera)
    },
    handleResize() {
      const container = this.$refs.containerRef
      if (!container || !this.renderer || !this.camera) {
        return
      }
      const width = Math.max(container.clientWidth, 1)
      const heightPx = Math.max(container.clientHeight, 1)
      this.camera.aspect = width / heightPx
      this.camera.updateProjectionMatrix()
      this.renderer.setSize(width, heightPx)
      this.requestRender()
    },
    resetCamera() {
      this.fitCameraToVolume()
    },
    disposeScene() {
      this.stopLoop()
      if (this.volumeTexture) {
        this.volumeTexture.dispose()
      }
      if (this.volumeMesh) {
        this.volumeMesh.geometry.dispose()
        this.volumeMesh.material.dispose()
      }
      if (this.controls) {
        this.controls.dispose()
      }
      if (this.renderer) {
        this.renderer.dispose()
        if (this.renderer.domElement && this.renderer.domElement.parentNode) {
          this.renderer.domElement.parentNode.removeChild(this.renderer.domElement)
        }
      }
    }
  }
}
</script>

<style scoped>
.sbfsem-block-browser {
  position: relative;
  width: 100%;
  height: v-bind(height);
  min-height: 280px;
  background: var(--em-color-primary);
  overflow: hidden;
}
.sbfsem-block-browser-canvas {
  width: 100%;
  height: 100%;
}
.sbfsem-block-browser-status,
.sbfsem-block-browser-hint {
  position: absolute;
  left: 12px;
  bottom: 10px;
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 12px;
  color: var(--em-active-text);
  background: color-mix(in srgb, var(--em-bg-card) 78%, transparent);
  pointer-events: none;
}
.sbfsem-block-browser-status.is-error {
  color: var(--em-color-danger);
}
</style>
