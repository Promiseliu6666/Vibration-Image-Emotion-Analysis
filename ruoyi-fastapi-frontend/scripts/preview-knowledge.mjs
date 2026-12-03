// Isolated design preview: the production component with explicitly marked in-memory fixtures.
import {createServer} from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'node:path'
const root=path.resolve(import.meta.dirname,'..')
process.chdir(root)
const preview=path.join(root,'.design-preview/knowledge')
const server=await createServer({configFile:false,root,optimizeDeps:{entries:['.design-preview/knowledge/index.html']},plugins:[vue()],resolve:{alias:[
 {find:'@/store/modules/user',replacement:path.join(preview,'user.js')},
 {find:'@/api/knowledge',replacement:path.join(preview,'api.js')},
 {find:'@',replacement:path.join(root,'src')}
]},server:{host:'127.0.0.1',port:5188,strictPort:true,open:false}})
await server.listen()
console.log('Knowledge design preview: http://127.0.0.1:5188/.design-preview/knowledge/')
