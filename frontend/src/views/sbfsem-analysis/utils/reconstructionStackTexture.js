/**
 * Parse a hex color string into RGB.
 *
 * Params:
 *   hex: color string
 */
export function parseHexColor(hex) {
  const normalized = String(hex || '#22c55e').replace('#', '')
  if (normalized.length !== 6) {
    return { r: 34, g: 197, b: 94 }
  }
  return {
    r: parseInt(normalized.slice(0, 2), 16),
    g: parseInt(normalized.slice(2, 4), 16),
    b: parseInt(normalized.slice(4, 6), 16)
  }
}

/**
 * Extract outline pixels of the given label.
 *
 * Params:
 *   maskData: mask grayscale data
 *   width: image width
 *   height: image height
 *   labelId: label ID
 */
export function extractLabelEdges(maskData, width, height, labelId) {
  const edges = new Uint8Array(width * height)
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const index = y * width + x
      if (maskData[index] !== labelId) {
        continue
      }
      let isEdge = x === 0 || y === 0 || x === width - 1 || y === height - 1
      if (!isEdge) {
        isEdge = (
          maskData[index - 1] !== labelId ||
          maskData[index + 1] !== labelId ||
          maskData[index - width] !== labelId ||
          maskData[index + width] !== labelId
        )
      }
      if (isEdge) {
        edges[index] = 255
      }
    }
  }
  return edges
}

/**
 * Compose texture pixels from multiple labels by display style.
 *
 * Params:
 *   maskData: mask grayscale data
 *   width: image width
 *   height: image height
 *   labels: label config list
 */
export function composeLabelsTexture(maskData, width, height, labels) {
  const pixels = new Uint8ClampedArray(width * height * 4)
  ;(labels || []).forEach((labelConfig) => {
    const labelId = Number(labelConfig.labelId)
    const style = labelConfig.displayStyle || 'both'
    const color = parseHexColor(labelConfig.color)
    const showFill = style === 'fill' || style === 'both'
    const showContour = style === 'contour' || style === 'both'
    const edges = showContour ? extractLabelEdges(maskData, width, height, labelId) : null

    for (let index = 0; index < width * height; index += 1) {
      if (maskData[index] !== labelId) {
        continue
      }
      const offset = index * 4
      if (showFill) {
        pixels[offset] = color.r
        pixels[offset + 1] = color.g
        pixels[offset + 2] = color.b
        pixels[offset + 3] = style === 'both' ? 170 : 230
      }
      if (showContour && edges[index]) {
        pixels[offset] = color.r
        pixels[offset + 1] = color.g
        pixels[offset + 2] = color.b
        pixels[offset + 3] = 255
      }
    }
  })
  return pixels
}

/**
 * Build the stacked texture canvas from a mask PNG URL.
 *
 * Params:
 *   maskUrl: mask PNG URL
 *   labels: label config list
 */
export function buildStackTextureFromMask(maskUrl, labels) {
  return new Promise((resolve, reject) => {
    const image = new Image()
    image.crossOrigin = 'anonymous'
    image.onload = () => {
      const canvas = document.createElement('canvas')
      canvas.width = image.width
      canvas.height = image.height
      const ctx = canvas.getContext('2d')
      const tempCanvas = document.createElement('canvas')
      tempCanvas.width = image.width
      tempCanvas.height = image.height
      const tempCtx = tempCanvas.getContext('2d')
      tempCtx.drawImage(image, 0, 0)
      const source = tempCtx.getImageData(0, 0, image.width, image.height).data
      const gray = new Uint8Array(image.width * image.height)
      for (let index = 0; index < gray.length; index += 1) {
        gray[index] = source[index * 4]
      }
      const pixels = composeLabelsTexture(gray, image.width, image.height, labels)
      ctx.putImageData(new ImageData(pixels, image.width, image.height), 0, 0)
      resolve(canvas)
    }
    image.onerror = () => {
      reject(new Error(`Failed to load mask: ${maskUrl}`))
    }
    image.src = maskUrl.includes('?') ? `${maskUrl}&t=${Date.now()}` : `${maskUrl}?t=${Date.now()}`
  })
}
