<script setup>
import { onMounted, watch, ref, computed, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useChatStore } from '../stores/chat'
import ChatSidebar from '../components/chat/ChatSidebar.vue'
import ChatMessage from '../components/chat/ChatMessage.vue'
import ChatInput from '../components/chat/ChatInput.vue'

const route = useRoute()
const router = useRouter()
const chat = useChatStore()
const messagesEnd = ref(null)
// 桌面端侧边栏常驻、默认展开；手机端是抽屉，默认收起（否则一进页面遮罩就盖住聊天区）
const showSidebar = ref(window.matchMedia('(min-width: 768px)').matches)
// 空态中央大输入框的内容
const askText = ref('')

const suggestChips = [
  '租房漏水，房东不维修怎么办',
  '离职时公司拖欠工资如何维权',
  '买卖合同纠纷起诉流程',
  '交通事故赔偿标准是什么',
  '离婚财产怎么分割',
  '借出去的钱不还怎么办',
]

// 加载会话列表
onMounted(() => {
  chat.loadSessions()
  // 如果路由有 sessionId，加载对应会话
  if (route.params.sessionId) {
    chat.loadMessages(route.params.sessionId)
  } else if (route.query.q) {
    // 首页提问框带过来的问题：一次性消费后立即清除 URL 上的 q，
    // 防止刷新页面或会话过期重新登录回跳时重复创建新会话发送旧问题
    const rawQ = Array.isArray(route.query.q) ? route.query.q[0] : route.query.q
    const q = String(rawQ || '').trim()
    router.replace({ query: { ...route.query, q: undefined } })
    if (q && !chat.isStreaming) chat.sendMessage(q)
  }
})

// 如果路由参数变化，加载对应会话
watch(() => route.params.sessionId, (newVal) => {
  if (newVal) {
    chat.loadMessages(newVal)
  }
})

// 自动滚动到底部
watch(
  () => chat.messages.length,
  async () => {
    await nextTick()
    messagesEnd.value?.scrollIntoView({ behavior: 'smooth' })
  }
)

// 空态大输入框：发送后消息列表出现，空态自动消失
function sendAsk(text) {
  const t = (text || askText.value).trim()
  if (!t || chat.isStreaming) return
  askText.value = ''
  chat.sendMessage(t)
}

// 汇总当前会话所有 AI 消息的引用来源（按标题去重），供右侧「本页引用」面板展示
const citeList = computed(() => {
  const seen = new Set()
  const list = []
  for (const m of chat.messages) {
    for (const s of m.sources || []) {
      const key = s.title || (s.content || '').slice(0, 30)
      if (!key || seen.has(key)) continue
      seen.add(key)
      list.push(s)
    }
  }
  return list
})
</script>

<template>
  <div class="flex h-[calc(100vh-3.5rem)]">
    <!--
      侧边栏：桌面端常驻；移动端是从左侧滑出的抽屉（点遮罩或选中会话后关闭）。
      外层同时控制「显示/隐藏」和「移动端抽屉 / 桌面端常驻」两种形态：
      之前外层写死 hidden md:block，开关按钮只能改行内 display，盖不住小屏下的 hidden，
      导致手机上侧边栏永远打不开。
    -->
    <div
      class="fixed md:static top-14 inset-x-0 bottom-0 z-40 md:inset-auto md:z-auto"
      :class="showSidebar ? 'flex' : 'hidden md:flex'"
    >
      <div class="absolute inset-0 bg-black/40 md:hidden" @click="showSidebar = false"></div>
      <div class="relative md:static h-full w-72 md:w-auto shadow-xl md:shadow-none">
        <ChatSidebar @close="showSidebar = false" />
      </div>
    </div>
    <!-- 移动端侧边栏切换 -->
    <button
      @click="showSidebar = !showSidebar"
      class="md:hidden fixed bottom-20 left-4 z-10 w-10 h-10 rounded-full shadow-lg flex items-center justify-center text-sm cursor-pointer"
      :style="{ backgroundColor: 'var(--primary)', color: '#fff' }"
    >
      {{ showSidebar ? '✕' : '☰' }}
    </button>

    <!-- 右半部分：聊天区 + 引用侧栏 -->
    <div class="flex-1 flex min-w-0">
      <div class="flex-1 flex flex-col min-w-0">
        <!-- 已归档会话顶部状态栏 -->
        <div
          v-if="chat.currentSession?.is_archived"
          class="px-5 py-2.5 border-b flex items-center justify-between text-xs"
          :style="{ backgroundColor: 'rgba(47,93,158,0.07)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
        >
          <span>该会话当前处于「已归档」状态</span>
          <button
            @click="chat.toggleArchiveSession(chat.currentSession.session_id, false)"
            class="px-3 py-1 rounded-md text-xs font-medium text-white cursor-pointer"
            :style="{ backgroundColor: 'var(--primary)' }"
          >
            取消归档
          </button>
        </div>

        <!-- 消息列表 -->
        <div class="flex-1 overflow-y-auto" :style="{ backgroundColor: 'var(--bg)' }">
          <!-- 空状态：中央大输入框 + 推荐问题（替代原"图标+欢迎语"） -->
          <div
            v-if="chat.messages.length === 0"
            class="flex flex-col items-center justify-center h-full text-center px-4"
          >
            <div class="font-serif text-xl font-bold mb-1.5" :style="{ color: 'var(--text)' }">您好，我是您的 AI 法律助手</div>
            <p class="text-[13px] mb-6" :style="{ color: 'var(--text-secondary)' }">描述你遇到的问题，我会给出带法律依据的分析</p>

            <div
              class="w-full max-w-xl flex items-center gap-2 p-1.5 pl-3.5 rounded-xl bg-white"
              :style="{ border: '1.5px solid var(--primary)', boxShadow: 'var(--shadow-md)' }"
            >
              <svg class="w-4 h-4 flex-shrink-0" style="color: var(--text-muted)" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
              </svg>
              <input
                v-model="askText"
                type="text"
                placeholder="描述你的法律问题…"
                class="flex-1 min-w-0 border-none outline-none text-sm bg-transparent"
                :style="{ color: 'var(--text)' }"
                @keydown.enter="sendAsk()"
              />
              <button
                class="px-4 py-2 rounded-lg text-sm font-semibold text-white cursor-pointer flex-shrink-0 transition-all hover:shadow-lg"
                :style="{ background: 'var(--grad)' }"
                @click="sendAsk()"
              >
                发送
              </button>
            </div>

            <div class="mt-5 text-xs" :style="{ color: 'var(--text-muted)' }">试试这些常见问题</div>
            <div class="flex flex-wrap gap-2.5 justify-center mt-2.5 max-w-xl">
              <button
                v-for="c in suggestChips"
                :key="c"
                class="px-3.5 py-1.5 rounded-full text-[13px] cursor-pointer transition-colors"
                :style="{ color: 'var(--text-secondary)', backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }"
                @mouseenter="$event.currentTarget.style.borderColor = 'var(--accent)'"
                @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
                @click="sendAsk(c)"
              >
                {{ c }}
              </button>
            </div>
          </div>

          <!-- 消息列表 -->
          <div v-else class="max-w-3xl mx-auto">
            <ChatMessage
              v-for="(msg, i) in chat.messages"
              :key="i"
              :message="msg"
              :streaming="chat.isStreaming && i === chat.messages.length - 1"
            />
            <div ref="messagesEnd"></div>
          </div>
        </div>

        <!-- 输入区 -->
        <ChatInput />
      </div>

      <!-- 本页引用侧栏：宽屏显示，聚合当前会话全部来源 -->
      <aside
        v-if="citeList.length > 0"
        class="hidden xl:flex flex-col w-72 flex-shrink-0 border-l"
        :style="{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-secondary)' }"
      >
        <div class="px-4 py-3.5 text-[13px] font-semibold border-b flex items-center gap-2" :style="{ borderColor: 'var(--border)', color: 'var(--text)' }">
          本页引用
          <span class="text-[11px] font-normal px-1.5 rounded" :style="{ color: 'var(--accent)', backgroundColor: 'rgba(47,93,158,0.12)', fontFamily: 'Consolas, monospace' }">
            {{ citeList.length }}
          </span>
        </div>
        <div class="flex-1 overflow-y-auto p-2.5">
          <div
            v-for="(s, i) in citeList"
            :key="i"
            class="p-2.5 rounded-lg border mb-2 cursor-pointer transition-colors"
            :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)' }"
            @mouseenter="$event.currentTarget.style.borderColor = 'var(--accent)'"
            @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
          >
            <div class="text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">{{ s.title || `来源 ${i + 1}` }}</div>
            <div v-if="s.content" class="text-[11px] leading-relaxed line-clamp-3" :style="{ color: 'var(--text-muted)' }">{{ s.content }}</div>
          </div>
        </div>
      </aside>
    </div>
  </div>
</template>
