import solid from "@solidjs/vite-plugin";
import { defineConfig } from "vite-plus";

export default defineConfig({
  plugins: [solid()],
  optimizeDeps: { exclude: ["@ui-sdk/core"] },
  server: { proxy: { "/api": "http://127.0.0.1:7420" } },
  build: {
    outDir: "../dist",
    emptyOutDir: true,
    // dist 進版控：檔名固定，每次編譯只改同一批檔案
    rolldownOptions: {
      output: {
        entryFileNames: "app.js",
        chunkFileNames: "[name].js",
        assetFileNames: "app[extname]",
      },
    },
  },
  // src/bloub/ 是原樣複製的外部程式
  fmt: { ignorePatterns: ["src/bloub/**"] },
  lint: { ignorePatterns: ["src/bloub/**"], options: { typeAware: true, typeCheck: true } },
  test: { environment: "jsdom" },
});
