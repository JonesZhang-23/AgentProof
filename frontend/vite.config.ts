import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import tailwind from '@tailwindcss/vite';
export default defineConfig({
  plugins: [vue(), tailwind()],
  server: {
    port: 3000,
    strictPort: true,
    proxy: {
      '/api': { target: process.env.API_ORIGIN || 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('/echarts/')) return 'charts';
          if (id.includes('/zrender/')) return 'renderer';
          if (id.includes('element-plus')) return 'elements';
        },
      },
    },
  },
});
