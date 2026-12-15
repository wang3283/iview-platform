export default {
  methods: {
handleUploadChange(uploadFile) {
      if (!uploadFile || !uploadFile.raw) {
        return
      }
      this.uploadLoading = true
      this.sbfsem.stack.uploadSlice(uploadFile.raw)
        .then((response) => {
          this.stackInfo = response.data
          if (typeof this.syncStackMetadataFromStackInfo === 'function') {
            this.syncStackMetadataFromStackInfo()
          }
          this.alignmentInfo = response.data.alignment || null
          this.$message.success(this.$t('sbfsem.messages.uploadComplete'))
          this.refreshPreview()
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.uploadLoading = false
        })
    },
deleteSlice(fileName) {
      this.sbfsem.stack.deleteSlice(fileName)
        .then((response) => {
          this.stackInfo = response.data
          if (typeof this.syncStackMetadataFromStackInfo === 'function') {
            this.syncStackMetadataFromStackInfo()
          }
          this.alignmentInfo = response.data.alignment || null
          this.sliceIndex = this.clampSliceIndex(this.sliceIndex)
          this.selectedSliceRows = []
          this.$message.success(this.$t('sbfsem.messages.deleteComplete'))
          this.refreshPreview()
          this.loadSegmentationMeta()
          this.$nextTick(() => {
            this.syncSliceTableCurrentRow()
          })
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },
handleSliceRowClick(row) {
      if (!row || row.sliceIndex === undefined) {
        return
      }
      this.goToSlice(row.sliceIndex)
    },
goToSlice(index) {
      if (!this.stackInfo) {
        return
      }
      const nextIndex = this.clampSliceIndex(index)
      if (nextIndex === this.sliceIndex) {
        this.syncSliceTableCurrentRow()
        return
      }
      this.changeSliceIndex(nextIndex)
    },
handleSliceSelectionChange(rows) {
      this.selectedSliceRows = rows || []
    },
deleteSelectedSlices() {
      if (!this.selectedSliceRows.length) {
        return
      }
      const fileNames = this.selectedSliceRows.map((row) => row.name)
      this.batchDeleteLoading = true
      let deleteChain = Promise.resolve()
      fileNames.forEach((fileName) => {
        deleteChain = deleteChain.then(() => {
          return this.sbfsem.stack.deleteSlice(fileName)
            .then((response) => {
              this.stackInfo = response.data
          if (typeof this.syncStackMetadataFromStackInfo === 'function') {
            this.syncStackMetadataFromStackInfo()
          }
              this.alignmentInfo = response.data.alignment || null
            })
        })
      })
      deleteChain
        .then(() => {
          this.selectedSliceRows = []
          this.sliceIndex = this.clampSliceIndex(this.sliceIndex)
          this.$message.success(this.$t('sbfsem.messages.slicesDeleted', { count: fileNames.length }))
          this.refreshPreview()
          this.loadSegmentationMeta()
          this.$nextTick(() => {
            this.syncSliceTableCurrentRow()
          })
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.batchDeleteLoading = false
        })
    },
syncSliceTableCurrentRow() {
      const table = this.sliceTableRef()
      if (!table || !this.sliceTableData.length) {
        return
      }
      const currentRow = this.sliceTableData.find((row) => row.sliceIndex === this.sliceIndex)
      if (currentRow) {
        table.setCurrentRow(currentRow)
      }
    },
sliceRowClassName({ row }) {
      if (row.sliceIndex === this.sliceIndex) {
        return 'slice-row-current'
      }
      return ''
    },
  }
}
