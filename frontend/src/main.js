import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'

import App from './App.vue'
import router from './router'
import { installToastDefaults } from './utils/toast'
import './styles/main.css'

// 必须在任何页面发提示之前改默认时长：各页面 import 的是同一个 ElMessage 对象
installToastDefaults()

createApp(App).use(router).use(ElementPlus).mount('#app')
