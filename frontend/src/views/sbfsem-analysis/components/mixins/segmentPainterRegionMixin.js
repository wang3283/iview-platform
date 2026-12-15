export default {
  methods: {

    /**
     * Extract the outer contour polygon from a connected region mask (mask coordinates).
     *
     * Parameters:
     *   region: connected region object
     */
    extractRegionPolygon(region) {
      if (!region || !region.mask) {
        return []
      }
      const width = this.maskWidth
      const height = this.maskHeight
      const mask = region.mask
      let startX = -1
      let startY = -1
      for (let y = 0; y < height && startX < 0; y += 1) {
        for (let x = 0; x < width; x += 1) {
          if (mask[y * width + x]) {
            startX = x
            startY = y
            break
          }
        }
      }
      if (startX < 0) {
        return []
      }
      const dirs = [
        [0, -1], [1, -1], [1, 0], [1, 1],
        [0, 1], [-1, 1], [-1, 0], [-1, -1]
      ]
      let currentX = startX
      let currentY = startY
      let direction = 7
      const points = []
      const maxSteps = width * height * 4
      for (let step = 0; step < maxSteps; step += 1) {
        points.push([currentX, currentY])
        let found = false
        for (let offset = 0; offset < 8; offset += 1) {
          const nextDirection = (direction + offset) % 8
          const nextX = currentX + dirs[nextDirection][0]
          const nextY = currentY + dirs[nextDirection][1]
          if (!this.isMaskPixelOn(mask, width, nextX, nextY)) {
            continue
          }
          currentX = nextX
          currentY = nextY
          direction = (nextDirection + 6) % 8
          found = true
          break
        }
        if (!found) {
          break
        }
        if (currentX === startX && currentY === startY && points.length > 2) {
          break
        }
      }
      return this.simplifyPolygon(points, 1.5, 120)
    },
    /**
     * Simplify a polygon with Ramer-Douglas-Peucker.
     *
     * Parameters:
     *   points: vertex list
     *   tolerance: simplification tolerance
     *   maxPoints: maximum vertex count
     */
    simplifyPolygon(points, tolerance = 1.5, maxPoints = 120) {
      if (!points || points.length < 4) {
        return points || []
      }
      const simplified = this.douglasPeucker(points, tolerance)
      if (simplified.length <= maxPoints) {
        return simplified
      }
      const step = Math.ceil(simplified.length / maxPoints)
      const sampled = []
      for (let index = 0; index < simplified.length; index += step) {
        sampled.push(simplified[index])
      }
      if (sampled.length < 3) {
        return simplified.slice(0, maxPoints)
      }
      return sampled
    },
    /**
     * Recursive Ramer-Douglas-Peucker simplification.
     *
     * Parameters:
     *   points: vertex list
     *   tolerance: tolerance
     */
    douglasPeucker(points, tolerance) {
      if (points.length <= 2) {
        return points
      }
      let maxDistance = 0
      let splitIndex = 0
      const start = points[0]
      const end = points[points.length - 1]
      for (let index = 1; index < points.length - 1; index += 1) {
        const distance = this.pointLineDistance(points[index], start, end)
        if (distance > maxDistance) {
          maxDistance = distance
          splitIndex = index
        }
      }
      if (maxDistance > tolerance) {
        const left = this.douglasPeucker(points.slice(0, splitIndex + 1), tolerance)
        const right = this.douglasPeucker(points.slice(splitIndex), tolerance)
        return left.slice(0, -1).concat(right)
      }
      return [start, end]
    },
    /**
     * Compute the distance from a point to a line segment.
     *
     * Parameters:
     *   point: [x, y]
     *   start: [x, y]
     *   end: [x, y]
     */
    pointLineDistance(point, start, end) {
      const dx = end[0] - start[0]
      const dy = end[1] - start[1]
      if (dx === 0 && dy === 0) {
        const px = point[0] - start[0]
        const py = point[1] - start[1]
        return Math.sqrt(px * px + py * py)
      }
      const t = Math.max(
        0,
        Math.min(
          1,
          ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / (dx * dx + dy * dy)
        )
      )
      const projX = start[0] + t * dx
      const projY = start[1] + t * dy
      const ox = point[0] - projX
      const oy = point[1] - projY
      return Math.sqrt(ox * ox + oy * oy)
    },
    /**
     * Convert a mask-coordinate polygon to full-image pixel coordinates.
     *
     * Parameters:
     *   polygon: mask-coordinate vertices
     *   imageWidth: original image width
     *   imageHeight: original image height
     */
    polygonMaskToImage(polygon, imageWidth, imageHeight) {
      if (!polygon || !polygon.length || !this.maskWidth || !this.maskHeight) {
        return []
      }
      const scaleX = imageWidth / this.maskWidth
      const scaleY = imageHeight / this.maskHeight
      return polygon.map(([x, y]) => [x * scaleX, y * scaleY])
    },
    /**
     * Extract the region polygon from an anchor (full-image pixel coordinates).
     *
     * Parameters:
     *   anchorIndex: seed pixel index
     *   imageWidth: original image width
     *   imageHeight: original image height
     */
    getRegionPolygonImageCoords(anchorIndex, imageWidth, imageHeight) {
      const region = this.computeRegionMask(anchorIndex)
      if (!region) {
        return null
      }
      const polygon = this.extractRegionPolygon(region)
      if (polygon.length < 3) {
        return null
      }
      return {
        labelId: region.labelId,
        anchorIndex: region.anchorIndex,
        regionKey: this.getRegionKey(region),
        polygon: this.polygonMaskToImage(polygon, imageWidth, imageHeight)
      }
    },
    /**
     * Compute the 4-connected region mask from an anchor.
     *
     * Parameters:
     *   anchorIndex: seed pixel index
     */
    computeRegionMask(anchorIndex) {
      if (!this.labelBuffer || anchorIndex < 0 || anchorIndex >= this.labelBuffer.length) {
        return null
      }
      const labelValue = this.labelBuffer[anchorIndex]
      if (!labelValue) {
        return null
      }
      const width = this.maskWidth
      const mask = new Uint8Array(this.labelBuffer.length)
      const visited = new Uint8Array(this.labelBuffer.length)
      const stack = [anchorIndex]
      while (stack.length) {
        const index = stack.pop()
        if (visited[index]) {
          continue
        }
        visited[index] = 1
        if (this.labelBuffer[index] !== labelValue) {
          continue
        }
        mask[index] = 1
        const x = index % width
        const y = Math.floor(index / width)
        if (x > 0) {
          stack.push(index - 1)
        }
        if (x < width - 1) {
          stack.push(index + 1)
        }
        if (y > 0) {
          stack.push(index - width)
        }
        if (y < this.maskHeight - 1) {
          stack.push(index + width)
        }
      }
      return {
        labelId: labelValue,
        anchorIndex,
        mask
      }
    },
    /**
     * Get the unique key of a region.
     *
     * Parameters:
     *   region: region object
     */
    getRegionKey(region) {
      return `${region.labelId}:${region.anchorIndex}`
    },
    /**
     * Get the region pixel mask (use the cache first, otherwise recompute from the anchor).
     *
     * Parameters:
     *   region: region object
     */
    resolveRegionMask(region) {
      if (!region) {
        return null
      }
      if (region.mask) {
        return region.mask
      }
      const computed = this.computeRegionMask(region.anchorIndex)
      if (!computed) {
        return null
      }
      region.mask = computed.mask
      return region.mask
    },
    /**
     * Clear the selected regions.
     *
     * Parameters:
     *   notify: whether to notify the parent component
     */
    clearPickedRegions(notify = true) {
      this.pickedRegions = []
      this.renderPreview()
      if (notify) {
        this.$emit('pick-change', 0)
      }
    },
    /**
     * Return the number of currently selected regions.
     *
     * Parameters:
     *   none
     */
    getPickedCount() {
      return this.pickedRegions.length
    },
    /**
     * Export a snapshot of the selected regions (including pixel masks, to survive a reload before deletion).
     *
     * Parameters:
     *   none
     */
    exportPickedRegionsSnapshot() {
      return this.pickedRegions.map((region) => ({
        labelId: region.labelId,
        anchorIndex: region.anchorIndex,
        mask: region.mask ? new Uint8Array(region.mask) : null
      }))
    },
    /**
     * Export the delete request body for the selected regions (lightweight JSON, avoiding a whole-slice PNG upload).
     *
     * Parameters:
     *   none
     */
    exportPickedRegionsDeletePayload() {
      const width = this.maskWidth || 1
      return this.pickedRegions.map((region) => {
        const anchorIndex = region.anchorIndex
        return {
          label_id: region.labelId,
          x: anchorIndex % width,
          y: Math.floor(anchorIndex / width)
        }
      })
    },
    /**
     * Restore the selected regions from a snapshot.
     *
     * Parameters:
     *   snapshot: selected region snapshot
     */
    restorePickedRegionsSnapshot(snapshot) {
      if (!Array.isArray(snapshot) || !snapshot.length) {
        this.clearPickedRegions(true)
        return
      }
      this.pickedRegions = snapshot.map((region) => ({
        labelId: region.labelId,
        anchorIndex: region.anchorIndex,
        mask: region.mask ? new Uint8Array(region.mask) : null
      }))
      this.renderPreview()
      this.$emit('pick-change', this.pickedRegions.length)
    },
    /**
     * Mark the current buffer as synced with the given slice/alignment state so it can be saved safely.
     *
     * Parameters:
     *   syncKey: sync key
     */
    markMaskSynced(syncKey = '') {
      this.maskSyncKey = syncKey || ''
      this.maskLoadState = 'ready'
    },
    /**
     * Clear the sync mark so the mask is reloaded from the server after a slice change.
     *
     * Parameters:
     *   none
     */
    invalidateMaskSync() {
      this.maskSyncKey = ''
      this.maskLoadState = 'idle'
    },
    /**
     * Delete the pixels of the selected connected regions.
     *
     * Parameters:
     *   none
     */
    deletePickedRegions() {
      if (!this.pickedRegions.length || !this.labelBuffer) {
        return false
      }
      let deletedPixels = 0
      this.pickedRegions.forEach((region) => {
        const mask = this.resolveRegionMask(region)
        if (!mask) {
          return
        }
        for (let index = 0; index < mask.length; index += 1) {
          if (mask[index]) {
            this.labelBuffer[index] = 0
            deletedPixels += 1
          }
        }
      })
      if (!deletedPixels) {
        return false
      }
      this.clearPickedRegions(true)
      this.renderPreview()
      return true
    },
    /**
     * Click to pick/unpick a region in pick mode.
     *
     * Parameters:
     *   event: mouse event
     */
    handleSelectPick(event) {
      const point = this.getCanvasPoint(event)
      const additive = event.shiftKey || event.metaKey || event.ctrlKey
      this.$emit('select-pick', {
        maskX: point.x,
        maskY: point.y,
        additive
      })
    },
    /**
     * Pick a connected region in mask coordinates.
     *
     * Parameters:
     *   maskX: mask X coordinate
     *   maskY: mask Y coordinate
     *   additive: whether to add to a multi-selection
     */
    pickAtMaskCoords(maskX, maskY, additive = false) {
      if (!this.labelBuffer) {
        return false
      }
      const x = Math.floor(maskX)
      const y = Math.floor(maskY)
      if (x < 0 || y < 0 || x >= this.maskWidth || y >= this.maskHeight) {
        return false
      }
      const anchorIndex = y * this.maskWidth + x
      const region = this.computeRegionMask(anchorIndex)
      if (!region) {
        if (!additive) {
          this.clearPickedRegions(true)
        }
        return false
      }
      const regionKey = this.getRegionKey(region)
      const pickedRegion = {
        labelId: region.labelId,
        anchorIndex: region.anchorIndex,
        mask: region.mask
      }
      const existingIndex = this.pickedRegions.findIndex((item) => this.getRegionKey(item) === regionKey)
      if (additive) {
        if (existingIndex >= 0) {
          this.pickedRegions.splice(existingIndex, 1)
        } else {
          this.pickedRegions.push(pickedRegion)
        }
      } else if (existingIndex >= 0 && this.pickedRegions.length === 1) {
        this.clearPickedRegions(true)
        return true
      } else {
        this.pickedRegions = [pickedRegion]
      }
      this.renderPreview()
      this.$emit('pick-change', this.pickedRegions.length)
      return true
    },
  }
}
