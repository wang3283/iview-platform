import { createVmShellRefsMethods } from '../../../utils/vmShellRefs.js'

export default {
  methods: {
    ...createVmShellRefsMethods([
      'annotationEditorFocusChrome',
      'annotationEditorLayout'
    ])
  }
}
