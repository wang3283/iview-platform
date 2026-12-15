/**
 * Moved without behavior change; method names unchanged, aggregated by imageDbMethodsMixin.
 */
import { openBlobDownload } from '../../../utils/download.js'
import { saveImageDbNavContext } from '../../../utils/imageDbNav.js'

export default {
  methods: {
    goDetail (imageId) {
      saveImageDbNavContext(this, imageId)
      this.$router.push(`/image-db/${imageId}`)
    },
    goUpload () {
      const modalityToMicroscope = {
        sem: 'SEM',
        tem: 'TEM',
        sbfsem: 'SBFSEM',
        photo: 'PHOTO'
      }
      const microscope = modalityToMicroscope[this.modalityTab]
      if (microscope) {
        this.$router.push({ path: '/ingest', query: { microscope } })
        return
      }
      this.$router.push('/ingest')
    },
    onBatchTags () {
      const add = this.parseList(this.batchForm.addTags)
      const rm = this.parseList(this.batchForm.removeTags)
      if (!add.length && !rm.length) {
        this.$message.warning(this.$t('imageDb.message.fillTags'))
        return
      }
      this.$api.image.batchTags({
        image_ids: this.selected, add, remove: rm
      }).then(() => {
        this.$message.success(this.$t('imageDb.message.tagsUpdated'))
        this.batchDialog.tags = false
        this.batchForm.addTags = ''
        this.batchForm.removeTags = ''
        this.refresh()
      }).catch(() => {})
    },
    onBatchProject () {
      this.$api.image.batchProject({
        image_ids: this.selected,
        project_id: this.batchForm.projectId || null
      }).then(() => {
        this.$message.success(this.$t('imageDb.message.projectUpdated'))
        this.batchDialog.project = false
        this.refresh()
      }).catch(() => {})
    },
    onBatchStatus () {
      if (!this.batchForm.status) {
        this.$message.warning(this.$t('imageDb.batch.selectStatus'))
        return
      }
      this.$api.image.batchStatus({
        image_ids: this.selected,
        status: this.batchForm.status,
        force: this.batchForm.force
      }).then(() => {
        this.$message.success(this.$t('imageDb.message.batchStatusDone'))
        this.batchDialog.status = false
        this.refresh()
      }).catch(() => {})
    },
    onBatchDelete () {
      this.$confirm(
        this.$t('imageDb.message.confirmDelete', { count: this.selected.length }),
        this.$t('imageDb.message.confirmTitle'),
        { type: 'warning' }
      ).then(() => {
        return this.$api.image.batchDelete({ image_ids: this.selected })
      }).then(() => {
        this.$message.success(this.$t('imageDb.message.deleted'))
        this.clearSelection()
        this.refresh()
      }).catch(() => {})
    },
    onBatchPartition () {
      this.$api.image.batchPartition({
        image_ids: this.selected,
        admin_partition: this.batchForm.adminPartition || null
      }).then(() => {
        this.$message.success(this.$t('imageDb.message.partitionUpdated'))
        this.batchDialog.partition = false
        this.refresh()
      }).catch(() => {})
    },
    onExportAnnotations (command) {
      if (!this.selected || !this.selected.length) {
        this.$message.warning(this.$t('imageDb.message.selectFirst'))
        return
      }
      // command looks like labelme / labelme_no_image / coco / coco_no_image / yolo / yolo_no_image
      const includeImages = !String(command).endsWith('_no_image')
      const fmt = String(command).replace('_no_image', '')
      this.exportingAnnotations = true
      const stamp = new Date().toISOString().replace(/[:T]/g, '-').slice(0, 19)
      const filename = `emview-annotations-${fmt}-${stamp}.zip`
      this.$api.image.exportAnnotations({
        image_ids: [...this.selected],
        format: fmt,
        include_images: includeImages
      }).then((resp) => {
        const blob = resp && resp.data
        const headers = (resp && resp.headers) || {}
        const imgN = headers['x-emview-export-images'] || '?'
        const lblN = headers['x-emview-export-labels'] || '?'
        if (openBlobDownload(blob, filename)) {
          this.$message.success(this.$t('imageDb.message.exportDone', {
            images: imgN,
            labels: lblN,
            format: fmt
          }))
        }
      }).catch((err) => {
        const detail = (err && err.response && err.response.data) || null
        const msg = detail && detail.message ? detail.message : this.$t('imageDb.message.exportFailed')
        this.$message.error(msg)
      }).finally(() => { this.exportingAnnotations = false })
    },
  }
}
