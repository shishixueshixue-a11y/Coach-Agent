import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 环境变量统一放仓库根目录的 .env：后端、Compose、前端共用一份，避免两处配置漂移。
// Vite 只把 VITE_ 前缀的变量注入浏览器包，所以 AMAP_KEY（Web 服务 Key）不会泄露到前端。
const repoRoot = fileURLToPath(new URL('..', import.meta.url))

// 开发时把 /api 代理到本地 8000，前端代码里只写相对路径：
// 这样没有跨域问题，生产环境也用同一个路径（Caddy 反代），代码零改动。
export default defineConfig({
  envDir: repoRoot,
  plugins: [vue()],
  server: {
    port: 5173,
    strictPort: true,
    // 某些编辑器/工具会原子写入（先建临时目录再改名），
    // 监听器扫到已消失的临时目录会 EBUSY 崩溃，这里统一忽略。
    watch: {
      ignored: ['**/*.tmpdir/**', '**/.*.tmpdir/**', '**/node_modules/**']
    },
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true
      }
    }
  }
})
