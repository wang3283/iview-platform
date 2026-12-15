export default {
  methods: {

    /**
     * Draw fill and contour in a single scan (batch ImageData writes instead of per-pixel strokeRect).
     *
     * Parameters:
     *   options.skipContour: draw the fill only when true
     */
    drawLabelOverlay(options = {}) {
      if (!this.context || !this.labelBuffer) {
        return
      }
      const width = this.maskWidth
      const height = this.maskHeight
      const buffer = this.labelBuffer
      const imageData = this.ensureOverlayImageData()
      const data = imageData.data
      data.fill(0)
      const colorMap = this.labelColors || {}
      const pickedMask = options.skipContour ? null : this.buildPickedHighlightMask()
      const skipContour = Boolean(options.skipContour)

      for (let y = 0; y < height; y += 1) {
        const row = y * width
        for (let x = 0; x < width; x += 1) {
          const index = row + x
          const labelValue = buffer[index]
          if (!labelValue) {
            continue
          }
          const displayMode = this.getLabelDisplayMode(labelValue)
          const wantsFill = displayMode === 'fill' || displayMode === 'both'
          let wantsEdge = !skipContour && (displayMode === 'contour' || displayMode === 'both')
          if (wantsEdge) {
            wantsEdge = (
              x === 0 ||
              buffer[index - 1] !== labelValue ||
              x === width - 1 ||
              buffer[index + 1] !== labelValue ||
              y === 0 ||
              buffer[index - width] !== labelValue ||
              y === height - 1 ||
              buffer[index + width] !== labelValue
            )
          }
          if (!wantsFill && !wantsEdge) {
            continue
          }
          const color = this.hexToRgb(colorMap[labelValue] || colorMap[this.labelId] || '#22c55e')
          const offset = index * 4
          if (wantsEdge) {
            const picked = pickedMask && pickedMask[index]
            if (picked) {
              data[offset] = 255
              data[offset + 1] = 255
              data[offset + 2] = 255
              data[offset + 3] = 242
            } else {
              data[offset] = color.r
              data[offset + 1] = color.g
              data[offset + 2] = color.b
              data[offset + 3] = 242
            }
          } else {
            data[offset] = color.r
            data[offset + 1] = color.g
            data[offset + 2] = color.b
            data[offset + 3] = 110
          }
        }
      }
      this.context.putImageData(imageData, 0, 0)
    },
    /**
     * Draw contour lines for each annotation type (kept for legacy callers; delegates to drawLabelOverlay).
     */
    drawLabelOutlines() {
      this.drawLabelOverlay({ skipContour: false })
    },
    /**
     * Draw semi-transparent fill regions for each annotation type (kept for legacy callers).
     */
    drawLabelFills() {
      this.drawLabelOverlay({ skipContour: true })
    },
    /**
     * Merge the pixel masks of the selected regions for highlighting.
     *
     * Parameters:
     *   none
     */
    buildPickedHighlightMask() {
      if (!this.pickedRegions.length) {
        return null
      }
      const merged = new Uint8Array(this.labelBuffer.length)
      this.pickedRegions.forEach((region) => {
        const mask = this.resolveRegionMask(region)
        if (!mask) {
          return
        }
        for (let index = 0; index < merged.length; index += 1) {
          if (mask[index]) {
            merged[index] = 1
          }
        }
      })
      return merged
    },
    /**
     * Draw a white outline for the selected regions.
     *
     * Parameters:
     *   none
     */
    drawPickedOutlines() {
      if (!this.context || !this.pickedRegions.length || !this.labelBuffer) {
        return
      }
      const highlight = this.buildPickedHighlightMask()
      if (!highlight) {
        return
      }
      const width = this.maskWidth
      const height = this.maskHeight
      const imageData = this.ensureOverlayImageData()
      const data = imageData.data
      for (let y = 0; y < height; y += 1) {
        const row = y * width
        for (let x = 0; x < width; x += 1) {
          const index = row + x
          if (!highlight[index]) {
            continue
          }
          const edge = (
            x === 0 || !highlight[index - 1] ||
            x === width - 1 || !highlight[index + 1] ||
            y === 0 || !highlight[index - width] ||
            y === height - 1 || !highlight[index + width]
          )
          if (!edge) {
            continue
          }
          const offset = index * 4
          data[offset] = 255
          data[offset + 1] = 255
          data[offset + 2] = 255
          data[offset + 3] = 242
        }
      }
      this.context.putImageData(imageData, 0, 0)
    },
    /**
     * Merge the highlight mask of the regions for SAM3 exemplar anchors.
     *
     * Parameters:
     *   none
     */
    buildExemplarHighlightMask() {
      if (!this.exemplarAnchors.length || !this.labelBuffer) {
        return null
      }
      const merged = new Uint8Array(this.labelBuffer.length)
      this.exemplarAnchors.forEach((anchor) => {
        const anchorIndex = Number(anchor.anchorIndex)
        if (!Number.isFinite(anchorIndex) || anchorIndex < 0) {
          return
        }
        const region = this.computeRegionMask(anchorIndex)
        if (!region || !region.mask) {
          return
        }
        if (anchor.labelId && region.labelId !== anchor.labelId) {
          return
        }
        for (let index = 0; index < merged.length; index += 1) {
          if (region.mask[index]) {
            merged[index] = 1
          }
        }
      })
      const hasPixel = merged.some((value) => value)
      return hasPixel ? merged : null
    },
    /**
     * Draw a cyan dashed outline + semi-transparent fill + numbered badge for each SAM3 exemplar region,
     * clearly distinct from orange annotations such as petal cells.
     *
     * Parameters:
     *   none
     */
    drawExemplarOutlines() {
      if (!this.context || !this.exemplarAnchors.length || !this.labelBuffer) {
        return
      }
      this.exemplarAnchors.forEach((anchor) => {
        const anchorIndex = Number(anchor.anchorIndex)
        if (!Number.isFinite(anchorIndex) || anchorIndex < 0) {
          return
        }
        const region = this.computeRegionMask(anchorIndex)
        if (!region || !region.mask) {
          return
        }
        if (anchor.labelId && region.labelId !== anchor.labelId) {
          return
        }
        this.fillRegionMask(region.mask)
        this.strokeRegionContour(region.mask)
        const badgeNumber = Number(anchor.exemplarIndex)
        if (Number.isFinite(badgeNumber) && badgeNumber >= 0) {
          const centroid = this.computeMaskCentroid(region.mask)
          if (centroid) {
            this.drawExemplarBadge(centroid.x, centroid.y, badgeNumber + 1)
          }
        }
      })
    },
    /**
     * Fill the exemplar region with semi-transparent cyan.
     *
     * Parameters:
     *   mask: Uint8Array region mask
     */
    fillRegionMask(mask) {
      const bbox = this.getMaskBoundingBox(mask)
      if (!bbox) {
        return
      }
      const width = this.maskWidth
      const subW = bbox.maxX - bbox.minX + 1
      const subH = bbox.maxY - bbox.minY + 1
      const imageData = this.context.createImageData(subW, subH)
      const data = imageData.data
      for (let y = bbox.minY; y <= bbox.maxY; y += 1) {
        for (let x = bbox.minX; x <= bbox.maxX; x += 1) {
          if (!mask[y * width + x]) {
            continue
          }
          const offset = ((y - bbox.minY) * subW + (x - bbox.minX)) * 4
          data[offset] = 6
          data[offset + 1] = 182
          data[offset + 2] = 212
          data[offset + 3] = 51
        }
      }
      this.context.putImageData(imageData, bbox.minX, bbox.minY)
    },
    /**
     * Outline the exemplar region edge with a cyan dashed line (contour tracing, avoiding per-pixel strokeRect).
     *
     * Parameters:
     *   mask: Uint8Array region mask
     */
    strokeRegionContour(mask) {
      const bbox = this.getMaskBoundingBox(mask)
      if (!bbox) {
        return
      }
      const points = this.traceMaskContour(mask, bbox)
      if (!points || points.length < 3) {
        return
      }
      this.context.save()
      this.context.strokeStyle = '#06b6d4'
      this.context.lineWidth = 2
      this.context.setLineDash([4, 3])
      this.context.beginPath()
      this.context.moveTo(points[0].x + 0.5, points[0].y + 0.5)
      for (let i = 1; i < points.length; i += 1) {
        this.context.lineTo(points[i].x + 0.5, points[i].y + 0.5)
      }
      this.context.closePath()
      this.context.stroke()
      this.context.restore()
    },
    /**
     * Compute the bounding box of a binary mask.
     *
     * Parameters:
     *   mask: Uint8Array
     */
    getMaskBoundingBox(mask) {
      const width = this.maskWidth
      const height = this.maskHeight
      let minX = width
      let minY = height
      let maxX = -1
      let maxY = -1
      for (let y = 0; y < height; y += 1) {
        const row = y * width
        for (let x = 0; x < width; x += 1) {
          if (!mask[row + x]) {
            continue
          }
          if (x < minX) {
            minX = x
          }
          if (y < minY) {
            minY = y
          }
          if (x > maxX) {
            maxX = x
          }
          if (y > maxY) {
            maxY = y
          }
        }
      }
      if (maxX < minX || maxY < minY) {
        return null
      }
      return { minX, minY, maxX, maxY }
    },
    /**
     * Trace the outer contour vertices of the mask (Moore neighborhood) for the exemplar highlight outline.
     *
     * Parameters:
     *   mask: Uint8Array
     *   bbox: bounding box
     */
    traceMaskContour(mask, bbox) {
      const width = this.maskWidth
      const height = this.maskHeight
      const sample = (x, y) => {
        if (x < 0 || y < 0 || x >= width || y >= height) {
          return 0
        }
        return mask[y * width + x] ? 1 : 0
      }
      let startX = -1
      let startY = -1
      for (let y = bbox.minY; y <= bbox.maxY && startX < 0; y += 1) {
        for (let x = bbox.minX; x <= bbox.maxX; x += 1) {
          if (mask[y * width + x]) {
            startX = x
            startY = y
            break
          }
        }
      }
      if (startX < 0) {
        return null
      }
      const dirs = [
        [1, 0], [1, 1], [0, 1], [-1, 1],
        [-1, 0], [-1, -1], [0, -1], [1, -1]
      ]
      const points = [{ x: startX, y: startY }]
      let px = startX
      let py = startY
      let dir = 0
      let guard = 0
      const maxSteps = (bbox.maxX - bbox.minX + 1) * (bbox.maxY - bbox.minY + 1) * 8 + 8
      while (guard < maxSteps) {
        guard += 1
        let found = false
        for (let step = 0; step < 8; step += 1) {
          const nd = (dir + step) % 8
          const nx = px + dirs[nd][0]
          const ny = py + dirs[nd][1]
          if (sample(nx, ny)) {
            px = nx
            py = ny
            dir = (nd + 6) % 8
            if (px === startX && py === startY && points.length > 2) {
              return points
            }
            points.push({ x: px, y: py })
            found = true
            break
          }
        }
        if (!found) {
          break
        }
      }
      return points.length >= 3 ? points : null
    },
    /**
     * Compute the region mask centroid (mask coordinates).
     *
     * Parameters:
     *   mask: Uint8Array region mask
     */
    computeMaskCentroid(mask) {
      const width = this.maskWidth
      const height = this.maskHeight
      let sumX = 0
      let sumY = 0
      let count = 0
      for (let y = 0; y < height; y += 1) {
        for (let x = 0; x < width; x += 1) {
          if (mask[y * width + x]) {
            sumX += x
            sumY += y
            count += 1
          }
        }
      }
      if (!count) {
        return null
      }
      return {
        x: sumX / count,
        y: sumY / count
      }
    },
    /**
     * Draw a numbered cyan circular badge at the exemplar region centroid.
     *
     * Parameters:
     *   x: centroid X (mask coordinates)
     *   y: centroid Y (mask coordinates)
     *   number: displayed number (starting from 1)
     */
    drawExemplarBadge(x, y, number) {
      const radius = Math.max(7, Math.round(this.maskWidth / 90))
      this.context.save()
      this.context.beginPath()
      this.context.arc(x, y, radius, 0, Math.PI * 2)
      this.context.fillStyle = '#06b6d4'
      this.context.fill()
      this.context.lineWidth = 1.5
      this.context.strokeStyle = '#ffffff'
      this.context.stroke()
      this.context.fillStyle = '#ffffff'
      this.context.font = `${Math.round(radius * 1.4)}px sans-serif`
      this.context.textAlign = 'center'
      this.context.textBaseline = 'middle'
      this.context.fillText(String(number), x, y + 0.5)
      this.context.restore()
    },
    /**
     * Check whether mask coordinates are inside the region.
     *
     * Parameters:
     *   mask: Uint8Array region mask
     *   width: mask width
     *   x: X coordinate
     *   y: Y coordinate
     */
    isMaskPixelOn(mask, width, x, y) {
      if (x < 0 || y < 0 || x >= this.maskWidth || y >= this.maskHeight) {
        return false
      }
      return Boolean(mask[y * width + x])
    },
  }
}
