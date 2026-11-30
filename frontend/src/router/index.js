import { createRouter, createWebHistory } from 'vue-router'

// 路由表就是"页面清单"：
// /chat      对话（教练的主入口）
// /schedule  排课（表单 + 结果，信息多，必须独立页面）
// /calendar  日历（查看某天/某周的行程）
// /confirm   学员通过短信链接打开的确认页（不需要登录）
// /login     教练登录
const routes = [
  { path: '/', redirect: '/chat' },
  { path: '/chat', name: 'chat', component: () => import('../pages/ChatPage.vue') },
  { path: '/schedule', name: 'schedule', component: () => import('../pages/SchedulePage.vue') },
  { path: '/calendar', name: 'calendar', component: () => import('../pages/CalendarPage.vue') },
  { path: '/confirm/:token', name: 'confirm', component: () => import('../pages/ConfirmPage.vue') },
  { path: '/login', name: 'login', component: () => import('../pages/LoginPage.vue') }
]

export default createRouter({
  history: createWebHistory(),
  routes
})
