import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import VueI18nPlugin from '@intlify/unplugin-vue-i18n/vite'
import { fileURLToPath, URL } from 'node:url'
import config from './src/api/config.js'
import { i18nPrecompileMessages } from './vite-plugin-i18n-precompile.js'

export default defineConfig({
  plugins: [
    vue(),
    // compositionOnly:false — legacy API (options API + $t)
    // include does not point to JS messages; leaf messages are compiled into MessageAST by i18nPrecompileMessages
    VueI18nPlugin({
      runtimeOnly: true,
      compositionOnly: false,
      fullInstall: true,
      strictMessage: false
    }),
    i18nPrecompileMessages()
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
      // Both production and development use runtime-only, so message-compiler (new Function) is not bundled
      'vue-i18n': 'vue-i18n/dist/vue-i18n.runtime.esm-bundler.js'
    }
  },
  define: {
    __VUE_I18N_FULL_INSTALL__: true,
    __VUE_I18N_LEGACY_API__: true,
    __INTLIFY_PROD_DEVTOOLS__: false,
    __INTLIFY_JIT_COMPILATION__: false,
    __INTLIFY_DROP_MESSAGE_COMPILER__: true
  },
  base: config.ROUTER_URL,
  build: {
    chunkSizeWarningLimit: 5000,
    rollupOptions: {
      onwarn (warning, warn) {
        if (warning.message && warning.message.includes('contains an annotation that Rollup cannot interpret')) {
          return
        }
        warn(warning)
      },
      output: {
        manualChunks (id) {
          if (!id.includes('node_modules')) return
          if (id.includes('echarts') || id.includes('zrender')) return 'vendor-echarts'
          if (id.includes('element-plus') || id.includes('@element-plus')) return 'vendor-element-plus'
          if (id.includes('@vue') || id.includes('vue-router') || id.includes('pinia')) return 'vendor-vue'
          return 'vendor'
        }
      }
    }
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      [config.API_BASE_URL]: {
        target: config.SERVER_IP,
        changeOrigin: true
      },
      [config.MEDIA_BASE_URL]: {
        target: config.SERVER_IP,
        changeOrigin: true
      }
    }
  }
})
