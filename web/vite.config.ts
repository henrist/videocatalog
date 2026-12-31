import { readFileSync, writeFileSync } from "node:fs"
import react from "@vitejs/plugin-react"
import { defineConfig, type Plugin } from "vite"

const outDir = "../videocatalog/web"

/** Tells the service worker which files make up this build. */
function precache(): Plugin {
  return {
    name: "precache",
    apply: "build",
    writeBundle(_, bundle) {
      const files = Object.keys(bundle).filter((f) => !/\.(html|map)$/.test(f))
      const path = `${outDir}/sw.js`
      writeFileSync(
        path,
        readFileSync(path, "utf8").replace(
          "[/* BUILD */]",
          JSON.stringify(files.map((f) => `/${f}`)),
        ),
      )
    },
  }
}

export default defineConfig({
  plugins: [react(), precache()],
  build: { outDir, emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/media": "http://127.0.0.1:8000" } },
})
