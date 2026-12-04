import { createRouter, createWebHistory } from 'vue-router'

// 路由表就是"页面清单"：
// /login     登录（演示账号）
// /chat      对话（教练的主入口）
// /students  学员档案
// /schedule  排课（表单 + 结果）
// /calendar  日历
// /me        个人中心（退出登录）
const routes = [
  { path: '/', redirect: '/chat' },
  { path: '/login', name: 'login', component: () => import('../pages/LoginPage.vue') },
  { path: '/register', name: 'register', component: () => import('../pages/RegisterPage.vue') },
  { path: '/chat', name: 'chat', component: () => import('../pages/ChatPage.vue') },
  { path: '/students', name: 'students', component: () => import('../pages/StudentsPage.vue') },
  {
    path: '/students/:id',
    name: 'student-detail',
    component: () => import('../pages/StudentDetailPage.vue')
  },
  { path: '/schedule', name: 'schedule', component: () => import('../pages/SchedulePage.vue') },
  { path: '/calendar', name: 'calendar', component: () => import('../pages/CalendarPage.vue') },
  { path: '/me', name: 'me', component: () => import('../pages/ProfilePage.vue') },
  { path: '/confirm/:token', name: 'confirm', component: () => import('../pages/ConfirmPage.vue') }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

// 简单门禁：没有 token 就去登录；已登录访问登录页则回到对话。
// 学员确认页（/confirm/:token）是公开页：学员没有教练账号，凭短信里的 token 访问。
// 这只是前端体验层，真正的鉴权在后端。
router.beforeEach((to) => {
  const token = localStorage.getItem('token')
  const isConfirm = to.path.startsWith('/confirm/')
  const isAuthPage = to.path === '/login' || to.path === '/register'
  const isPublic = isAuthPage || isConfirm
  if (!isPublic && !token) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (isAuthPage && token) {
    return { path: '/chat' }
  }
  return true
})

export default router
