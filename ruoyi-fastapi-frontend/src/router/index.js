import { createWebHistory, createRouter } from 'vue-router'
/* Layout */
import Layout from '@/layout'

/**
 * Note: 路由配置项
 *
 * hidden: true                     // 当设置 true 的时候该路由不会再侧边栏出现 如401，login等页面，或者如一些编辑页面/edit/1
 * alwaysShow: true                 // 当你一个路由下面的 children 声明的路由大于1个时，自动会变成嵌套的模式--如组件页面
 *                                  // 只有一个时，会将那个子路由当做根路由显示在侧边栏--如引导页面
 *                                  // 若你想不管路由下面的 children 声明的个数都显示你的根路由
 *                                  // 你可以设置 alwaysShow: true，这样它就会忽略之前定义的规则，一直显示根路由
 * redirect: noRedirect             // 当设置 noRedirect 的时候该路由在面包屑导航中不可被点击
 * name:'router-name'               // 设定路由的名字，一定要填写不然使用<keep-alive>时会出现各种问题
 * query: '{"id": 1, "name": "ry"}' // 访问路由的默认传递参数
 * roles: ['admin', 'common']       // 访问路由的角色权限
 * permissions: ['a:a:a', 'b:b:b']  // 访问路由的菜单权限
 * meta : {
    noCache: true                   // 如果设置为true，则不会被 <keep-alive> 缓存(默认 false)
    title: 'title'                  // 设置该路由在侧边栏和面包屑中展示的名字
    icon: 'svg-name'                // 设置该路由的图标，对应路径src/assets/icons/svg
    breadcrumb: false               // 如果设置为false，则不会在breadcrumb面包屑中显示
    activeMenu: '/system/user'      // 当路由设置了该属性，则会高亮相对应的侧边栏。
  }
 */

// 公共路由
export const constantRoutes = [
  {path:'/industrial',component:Layout,redirect:'/industrial/processes',children:[
    {path:'processes',component:()=>import('@/views/industrial/index.vue'),name:'IndustrialProcesses',meta:{title:'工业工序',icon:'tree',noCache:true}}
  ]},
  {path:'/',redirect:'/monitor/druid',hidden:true},
  {path:'/camera/live',redirect:'/monitor/druid',hidden:true},
  {path:'/camera/overview',redirect:'/monitor/druid',hidden:true},
  {path:'',component:Layout,redirect:'/monitor/druid',children:[
    {path:'/monitor/druid',component:()=>import('@/views/monitor/druid/index.vue'),name:'ConfiguredVideoMonitor',meta:{title:'实时监测',icon:'monitor',noCache:true,affix:true}}
  ]},
  {path:'',component:Layout,redirect:'/monitor/druid',alwaysShow:true,meta:{title:'监测配置',icon:'tool'},children:[
    {path:'/cameras',component:()=>import('@/views/cameras/index.vue'),name:'CameraAssignments',meta:{title:'设备配置',icon:'monitor',noCache:true}},
    {path:'/algorithms',component:()=>import('@/views/algorithms/index.vue'),name:'AnalysisAlgorithms',meta:{title:'算法配置',icon:'list',noCache:true}}
  ]},
  {
    path: '/redirect',
    component: Layout,
    hidden: true,
    children: [
      {
        path: '/redirect/:path(.*)',
        component: () => import('@/views/redirect/index.vue')
      }
    ]
  },
  {
    path: '/login',
    component: () => import('@/views/login'),
    hidden: true
  },
  {
    path: '/register',
    component: () => import('@/views/register'),
    hidden: true
  },
  {
    path: "/:pathMatch(.*)*",
    component: () => import('@/views/error/404'),
    hidden: true
  },
  {
    path: '/401',
    component: () => import('@/views/error/401'),
    hidden: true
  },
  {
    path: '/index',
    redirect: '/monitor/druid',
    hidden: true
  },
  {
    path: '',
    component: Layout,
    redirect: '/monitor/druid',
    hidden: true,
    children: [
      {
        path: '/fatigue',
        component: () => import('@/views/fatigue/index'),
        name: 'FatigueDetection',
        meta: {
          title: '疲劳检测',
          icon: 'timer',
          activeMenu: '/index',
          noCache: true
        }
      }
    ]
  },
  {
    path: '',
    component: Layout,
    redirect: '/monitor/druid',
    children: [
      {
        path: '/people',
        component: () => import('@/views/binhua/people/index'),
        name: 'people',
        meta: { title: '人脸信息上传', icon: 'dashboard', affix: true }
      }
    ]
  },
  {
    path: '',
    component: Layout,
    redirect: '/monitor/druid',
    hidden: true,
    children: [
      {
        path: '/analysis',
        component: () => import('@/views/binhua/analysis/index'),
        name: 'analysis',
        meta: { title: '分析列表', icon: 'dashboard', affix: true }
      }
    ]
  },
  {
    path: '',
    component: Layout,
    redirect: '/monitor/druid',
    children: [
      {
        path: '/agent',
        component: () => import('@/views/binhua/agent/index'),
        name: 'agent',
        meta: { title: 'AI agent分析', icon: 'dashboard', affix: true }
      }
    ]
  },
  {
    path: '/user',
    component: Layout,
    hidden: true,
    redirect: 'noredirect',
    children: [
      {
        path: 'profile',
        component: () => import('@/views/system/user/profile/index'),
        name: 'Profile',
        meta: { title: '个人中心', icon: 'user' }
      }
    ]
  },

  {path:'/xiaozhi',component:Layout,redirect:'/xiaozhi/live',alwaysShow:true,meta:{title:'小智监测',icon:'monitor'},children:[
    {path:'live',component:()=>import('@/views/xiaozhi/index'),name:'XiaozhiLive',meta:{title:'实时监测',icon:'monitor',xiaozhiView:'live',noCache:true}},
    {path:'history',component:()=>import('@/views/xiaozhi/index'),name:'XiaozhiHistory',meta:{title:'健康记录',icon:'documentation',xiaozhiView:'history',noCache:true}},
    {path:'analytics',component:()=>import('@/views/xiaozhi/index'),name:'XiaozhiAnalytics',meta:{title:'数据分析',icon:'chart',xiaozhiView:'analytics',noCache:true}},
    {path:'knowledge',component:()=>import('@/views/knowledge/index.vue'),name:'KnowledgeLibrary',meta:{title:'工程知识库',icon:'documentation',noCache:true}},
    {path:'rest',component:()=>import('@/views/interactive-rest/index'),name:'InteractiveRest',meta:{title:'互动休息室',icon:'time',noCache:true}},
    {path:'devices',component:()=>import('@/views/xiaozhi/index'),name:'XiaozhiDevices',meta:{title:'设备管理',icon:'tool',xiaozhiView:'settings',noCache:true}}
  ]},


]

// 动态路由，基于用户权限动态去加载
export const dynamicRoutes = [
  {
    path: '/system/user-auth',
    component: Layout,
    hidden: true,
    permissions: ['system:user:edit'],
    children: [
      {
        path: 'role/:userId(\\d+)',
        component: () => import('@/views/system/user/authRole'),
        name: 'AuthRole',
        meta: { title: '分配角色', activeMenu: '/system/user' }
      }
    ]
  },
  {
    path: '/system/role-auth',
    component: Layout,
    hidden: true,
    permissions: ['system:role:edit'],
    children: [
      {
        path: 'user/:roleId(\\d+)',
        component: () => import('@/views/system/role/authUser'),
        name: 'AuthUser',
        meta: { title: '分配用户', activeMenu: '/system/role' }
      }
    ]
  },
  {
    path: '/system/dict-data',
    component: Layout,
    hidden: true,
    permissions: ['system:dict:list'],
    children: [
      {
        path: 'index/:dictId(\\d+)',
        component: () => import('@/views/system/dict/data'),
        name: 'Data',
        meta: { title: '字典数据', activeMenu: '/system/dict' }
      }
    ]
  },
  {
    path: '/monitor/job-log',
    component: Layout,
    hidden: true,
    permissions: ['monitor:job:list'],
    children: [
      {
        path: 'index/:jobId(\\d+)',
        component: () => import('@/views/monitor/job/log'),
        name: 'JobLog',
        meta: { title: '调度日志', activeMenu: '/monitor/job' }
      }
    ]
  },
  {
    path: '/tool/gen-edit',
    component: Layout,
    hidden: true,
    permissions: ['tool:gen:edit'],
    children: [
      {
        path: 'index/:tableId(\\d+)',
        component: () => import('@/views/tool/gen/editTable'),
        name: 'GenEdit',
        meta: { title: '修改生成配置', activeMenu: '/tool/gen' }
      }
    ]
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes: constantRoutes,
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) {
      return savedPosition
    }
    return { top: 0 }
  },
});

export default router;
