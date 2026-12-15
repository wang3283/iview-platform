<template>
  <aside v-if="vm.focusMode" class="focus-tool-rail" aria-label="focus tools">
    <el-button
      class="focus-rail-btn"
      size="small"
      type="primary"
      :title="$t('annotation.editorUi.exitFocusModeHint')"
      @click="vm.exitFocusMode"
    >
      {{ $t('annotation.editorUi.exitFocusShort') }}
    </el-button>
    <div class="focus-rail-divider" />
    <el-button
      class="focus-rail-btn"
      size="small"
      :type="vm.editMode === 'pick' ? 'primary' : 'default'"
      :disabled="vm.samModeActive"
      :title="$t('annotation.editorUi.modePick')"
      @click="vm.setFocusEditMode('pick')"
    >
      {{ $t('annotation.editorUi.modePickShort') }}
    </el-button>
    <el-button
      class="focus-rail-btn"
      size="small"
      :type="vm.editMode === 'create' ? 'primary' : 'default'"
      :disabled="vm.samModeActive"
      :title="$t('annotation.editorUi.modeCreate')"
      @click="vm.setFocusEditMode('create')"
    >
      {{ $t('annotation.editorUi.modeCreateShort') }}
    </el-button>
    <el-button
      class="focus-rail-btn"
      size="small"
      :type="vm.editMode === 'edit' ? 'primary' : 'default'"
      :disabled="vm.samModeActive || !vm.editObject"
      :title="$t('annotation.editorUi.modeEdit')"
      @click="vm.setFocusEditMode('edit')"
    >
      {{ $t('annotation.editorUi.modeEditShort') }}
    </el-button>
    <div class="focus-rail-divider" />
    <el-button
      class="focus-rail-btn"
      size="small"
      :disabled="!vm.canUndoEdit"
      :title="$t('annotation.editorUi.undoHint')"
      @click="vm.undoEdit"
    >
      {{ $t('annotation.editorUi.undo') }}
    </el-button>
    <el-button
      class="focus-rail-btn"
      size="small"
      :disabled="!vm.canRedoEdit"
      :title="$t('annotation.editorUi.redoHint')"
      @click="vm.redoEdit"
    >
      {{ $t('annotation.editorUi.redo') }}
    </el-button>
    <div class="focus-rail-divider" />
    <el-button
      class="focus-rail-btn"
      size="small"
      :type="vm.imageAdjustOpen || vm.imageAdjustParams ? 'primary' : 'default'"
      :disabled="!vm.previewImageUrl"
      :title="$t('imageDb.detailPage.adjustTitle')"
      @click="vm.imageAdjustOpen = !vm.imageAdjustOpen"
    >
      {{ $t('imageDb.detailPage.adjustToggleShort') }}
    </el-button>
    <el-button
      class="focus-rail-btn"
      size="small"
      :type="vm.focusFloatOpen ? 'primary' : 'default'"
      :title="$t('annotation.editorUi.toggleFloatTools')"
      @click="vm.focusFloatOpen = !vm.focusFloatOpen"
    >
      {{ $t('annotation.editorUi.floatToolsShort') }}
    </el-button>
    <el-button
      class="focus-rail-btn"
      size="small"
      :type="vm.sideTab === 'ai' && vm.focusFloatOpen ? 'success' : 'default'"
      :title="$t('annotation.xalPanel.title')"
      @click="vm.openFocusSideTab('ai')"
    >
      AI
    </el-button>
    <el-button
      class="focus-rail-btn"
      size="small"
      :type="vm.sideTab === 'objects' && vm.focusFloatOpen ? 'success' : 'default'"
      :title="vm.objectsTabLabel"
      @click="vm.openFocusSideTab('objects')"
    >
      {{ $t('annotation.editorUi.objectsShort') }}
    </el-button>
  </aside>

  <!-- Fullscreen mode: floating class bar at the top -->
  <div v-if="vm.focusMode" class="focus-top-float">
    <div class="toolbar-group toolbar-group--class">
      <span class="toolbar-label">{{ $t('annotation.editorUi.canvasTargetLabel') }}</span>
      <el-radio-group v-model="vm.classPickMode" size="small" class="class-mode-inline">
        <el-radio-button value="dict">{{ $t('annotation.editorUi.dict') }}</el-radio-button>
        <el-radio-button value="custom">{{ $t('annotation.editorUi.custom') }}</el-radio-button>
      </el-radio-group>
      <el-select
        v-if="vm.classPickMode === 'dict'"
        v-model="vm.currentClass"
        filterable
        clearable
        size="small"
        :placeholder="$t('annotation.editorUi.canvasTargetPlaceholder')"
        class="toolbar-class-input"
      >
        <el-option v-for="o in vm.classOptions" :key="o.code" :label="o.label" :value="o.code" />
      </el-select>
      <el-input
        v-else
        v-model="vm.customClassCode"
        size="small"
        :placeholder="$t('annotation.editorUi.customCodePlaceholder')"
        class="toolbar-class-input em-mono-input"
      />
      <el-tag v-if="vm.effectiveClass" size="small" type="success" effect="plain">
        {{ vm.classLabelText(vm.effectiveClass) }}
      </el-tag>
      <el-color-picker
        v-if="vm.effectiveClass"
        :model-value="vm.effectiveClassColor"
        size="small"
        class="toolbar-class-color"
        :disabled="vm.classColorSaving"
        :title="$t('annotation.editorUi.classColorHint')"
        @change="vm.onClassColorChange"
      />
    </div>
    <div v-if="vm.imageNavVisible" class="toolbar-group toolbar-group--image">
      <el-button-group>
        <el-button size="small" :disabled="!vm.canGoPrevImage" :loading="vm.imageNavLoading" @click="vm.goPrevImage">
          {{ $t('annotation.editorUi.prevImage') }}
        </el-button>
        <el-button size="small" :disabled="!vm.canGoNextImage" :loading="vm.imageNavLoading" @click="vm.goNextImage">
          {{ $t('annotation.editorUi.nextImage') }}
        </el-button>
      </el-button-group>
      <span class="image-nav-pos em-muted">{{ vm.imageNavPositionText }}</span>
      <el-select
        v-if="vm.imageNavMode === 'task'"
        v-model="vm.currentImageId"
        filterable
        size="small"
        class="toolbar-image-select"
        @change="vm.onImagePick"
      >
        <el-option v-for="id in vm.taskImageIds" :key="id" :label="id" :value="id" />
      </el-select>
    </div>
    <span v-if="vm.canvasStatusText" class="canvas-status em-muted">{{ vm.canvasStatusText }}</span>
  </div>
</template>

<script>
export default {
  name: 'AnnotationEditorFocusChrome',
  props: {
    vm: { type: Object, required: true }
  }
}
</script>
