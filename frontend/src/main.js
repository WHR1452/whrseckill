import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { ElLoading } from 'element-plus'

import App from './App.vue'
import router from './router'

// Styles for imperative components (ElMessage / ElMessageBox / ElLoading)
// — these are imported programmatically, so on-demand style imports are needed.
import 'element-plus/es/components/message/style/css'
import 'element-plus/es/components/message-box/style/css'
import 'element-plus/es/components/loading/style/css'

const app = createApp(App)

// Register the v-loading directive (previously provided by app.use(ElementPlus)).
app.directive('loading', ElLoading.directive)

app.use(createPinia())
app.use(router)

app.mount('#app')
