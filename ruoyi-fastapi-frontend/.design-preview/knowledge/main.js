import {createApp,h} from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import Page from '../../src/views/knowledge/index.vue'
import './preview.css'
const App={setup:()=>()=>h('div',{class:'preview-shell'},[
 h('aside',{class:'preview-sidebar'},[h('div',{class:'preview-brand'},'滨化 · 智慧工厂'),h('div',{class:'preview-subbrand'},'工业人员与工序协同平台'),...['▦  实时监测','▤  工业工序','◉  监测配置','◷  小智监测'].map(t=>h('div',{class:'preview-nav'},t)),h('div',{class:'preview-nav selected'},'工程知识库'),h('div',{class:'sidebar-bottom'},'BINHUA  /  ENGINEERING')]),
 h('div',{class:'preview-content'},[h('header',{class:'preview-header'},[h('span',{},'☰   小智监测  /  工程知识库'),h('span',{class:'preview-user'},'工程资料管理员')]),h('div',{class:'preview-banner'},'设计预览 · 当前为演示资料，操作不会写入正式知识库，也不代表实体设备已连接。'),h(Page)])])}
createApp(App).use(ElementPlus).mount('#app')
