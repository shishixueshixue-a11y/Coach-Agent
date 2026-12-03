import { createRouter, createWebHistory } from 'vue-router'

// 路由表就是"页面清单"：
// /chat      对话（教练的主入口）
// /students  学员档案
// /schedule  排课（表单 + 结果，信息多，必须独立页面）
// /calendar  日历（查看某天的行程）
// /confirm   学员通过短信链接打开的确认页（实际由后端渲染 HTML，这里仅作占位）
const routes = [
  { path: '/', redirect: '/chat' },
  { path: '/chat', name: 'chat', component: () => import('../pages/ChatPage.vue') },
  { path: '/students', name: 'students', component: () => import('../pages/StudentsPage.vue') },
  { path: '/schedule', name: 'schedule', component: () => import('../pages/SchedulePage.vue') },
  { path: '/calendar', name: 'calendar', component: () => import('../pages/CalendarPage.vue') },
  { path: '/confirm/:token', name: 'confirm', component: () => import('../pages/ConfirmPage.vue') }
]

export default createRouter({
  history: createWebHistory(),
  routes
})
