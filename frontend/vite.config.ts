import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

export default defineConfig({
  plugins: [vue()],
  // 部署在站点子路径 /deep-research/ 下（根路径由个人作品集占用）
  base: "/deep-research/",
  server: {
    port: 5174
  }
});
