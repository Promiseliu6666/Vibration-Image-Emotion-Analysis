// Build with the original config and plugins without a temporary config file.
import { build } from 'vite'
import { build as bundle } from 'esbuild'
import path from 'node:path'
const root = path.resolve(import.meta.dirname, '..')
process.chdir(root)
const bundled = await bundle({ entryPoints: [path.join(root, 'vite.config.js')], bundle: true, platform: 'node', format: 'esm', packages: 'external', write: false,
  define: { __dirname: JSON.stringify(root) } })
const code = bundled.outputFiles[0].text.replace(/from "([^".][^"]*)"/g, (match, name) => `from ${JSON.stringify(name.startsWith('node:') ? name : import.meta.resolve(name))}`)
const { default: configure } = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)
const config = configure({ mode: 'production', command: 'build' })
await build({ ...config, configFile: false, root, mode: 'production' })
