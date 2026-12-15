import { createVmShellRefsMethods } from '../../../utils/vmShellRefs.js'

export default {
  methods: {
    ...createVmShellRefsMethods([
      'annotationTabTasks',
      'annotationTabDataset',
      'annotationTabTraining',
      'annotationExtras'
    ])
  }
}
