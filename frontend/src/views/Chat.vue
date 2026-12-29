<script setup>
import { onMounted, onBeforeUnmount, watch, ref, computed, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useChatStore } from '../stores/chat'
import ChatSidebar from '../components/chat/ChatSidebar.vue'
import ChatMessage from '../components/chat/ChatMessage.vue'
import ChatInput from '../components/chat/ChatInput.vue'
import CaseClarifyModal from '../components/chat/CaseClarifyModal.vue'
import LegalCalculatorModal from '../components/chat/LegalCalculatorModal.vue'
import CiteDrawerPanel from '../components/chat/CiteDrawerPanel.vue'

const route = useRoute()
const router = useRouter()
const chat = useChatStore()
const messagesEnd = ref(null)
const chatInputRef = ref(null)

// 桌面端侧边栏常驻、默认展开；手机端是抽屉，默认收起
const showSidebar = ref(window.matchMedia('(min-width: 768px)').matches)
// 空态中央大输入框的内容
const askText = ref('')

// 弹窗与右侧抽屉状态
const showClarifyModal = ref(false)
const clarifyInitialType = ref('labor')
const showCalcModal = ref(false)
const calcInitialTab = ref('n1')
const showMobileCite = ref(false)
const selectedSource = ref(null)

// 生活化欢迎页：6 大高频场景 + 换一批
const SCENARIOS = [
  {
    id: 'labor',
    label: '职场欠薪',
    batches: [
      ['公司拖欠两个月工资不发，离职怎么要回？', '没签劳动合同被口头辞退，能要双倍工资吗？', '公司逼我自己写辞职信，怎么避免吃亏？'],
      ['试用期没买社保，被辞退有经济补偿吗？', '长期加班不给加班费，需要保留哪些证据？', '公司降薪调岗变相辞退，怎么合法维权？'],
    ],
  },
  {
    id: 'rent',
    label: '租房买房',
    batches: [
      ['退租时房东找借口扣押金不退怎么办？', '租房漏水发霉，房东一直拖着不修能退租吗？', '中介收了中介费后不办事，能要求退费吗？'],
      ['租客提前退租，押金一定不能退吗？', '房东中途违约涨房租，我可以拒绝吗？', '合租室友严重扰民且二房东不管怎么办？'],
    ],
  },
  {
    id: 'loan',
    label: '借钱欠款',
    batches: [
      ['朋友借钱不还，只有微信转账和聊天记录能起诉吗？', '借条上没写还款日期和利息，钱还能要回来吗？', '对方把我拉黑失联了，怎么向法院起诉？'],
      ['帮人做担保，现在债主找我还钱怎么办？', '对方说没钱还，赢了官司也拿不到钱吗？', '超过三年没催债，借条是不是失效了？'],
    ],
  },
  {
    id: 'family',
    label: '婚姻家事',
    batches: [
      ['一方婚前全款买的房，离婚时怎么分？', '协议离婚有30天冷静期，对方反悔怎么办？', '抚养费一般按什么标准给？对方不给怎么办？'],
      ['怀疑配偶转移婚内财产，怎么提前取证？', '全职妈妈离婚时可以要家务补偿吗？', '订婚后分手，彩礼一般能退多少？'],
    ],
  },
  {
    id: 'consumer',
    label: '网购消费',
    batches: [
      ['健身房/教培机构办卡后跑路，充值的钱怎么追回？', '网购买到假货，怎么申请“退一赔三”？', '商家以“拆封不退”拒绝七天无理由合法吗？'],
      ['快递贵重物品寄丢，只肯赔3倍运费怎么办？', '直播间宣传和实物严重不符怎么维权？', '合同里写“概不退费”这种条款有效吗？'],
    ],
  },
  {
    id: 'traffic',
    label: '交通事故',
    batches: [
      ['骑电动车被汽车撞了，对方全责怎么算误工费和营养费？', '交通事故对方不垫付医药费怎么办？', '交警判我次责不服，可以申请复核吗？'],
      ['停在路边被蹭了，对方逃逸怎么索赔？', '轻微刮蹭走私了，签协议要注意什么？', '网约车发生事故乘客受伤，谁来赔偿？'],
    ],
  },
]

const activeScenarioId = ref('labor')
const batchIndexMap = ref({})

const currentScenarioQuestions = computed(() => {
  const sc = SCENARIOS.find((s) => s.id === activeScenarioId.value) || SCENARIOS[0]
  const idx = batchIndexMap.value[sc.id] || 0
  return sc.batches[idx % sc.batches.length]
})

function shuffleQuestions() {
  const sc = SCENARIOS.find((s) => s.id === activeScenarioId.value) || SCENARIOS[0]
  const cur = batchIndexMap.value[sc.id] || 0
  batchIndexMap.value = { ...batchIndexMap.value, [sc.id]: (cur + 1) % sc.batches.length }
}

// 划词大白话解释浮动工具条
const selectionBar = ref({ visible: false, top: 0, left: 0, text: '' })

function handleMouseUp() {
  const sel = window.getSelection()
  const text = (sel ? sel.toString() : '').trim()
  if (!text || text.length < 2) {
    selectionBar.value.visible = false
    return
  }
  const anchor = sel.anchorNode?.nodeType === 3 ? sel.anchorNode.parentElement : sel.anchorNode
  if (!anchor || !anchor.closest('.ai-selectable')) {
    selectionBar.value.visible = false
    return
  }
  const rect = sel.getRangeAt(0).getBoundingClientRect()
  selectionBar.value = {
    visible: true,
    top: Math.max(12, rect.top - 44),
    left: Math.min(window.innerWidth - 260, Math.max(12, rect.left)),
    text: text.slice(0, 100),
  }
}

function handleMouseDown(e) {
  if (!selectionBar.value.visible) return
  if (e.target.closest('[data-selection-toolbar]')) return
  selectionBar.value.visible = false
}

function explainSelection() {
  const t = selectionBar.value.text
  selectionBar.value.visible = false
  if (!t || chat.isStreaming) return
  chat.sendMessage(`请用通俗易懂的大白话解释一下这句话或法律名词是什么意思：“${t}”`, { skipClarify: true })
}

function followUpSelection() {
  const t = selectionBar.value.text
  selectionBar.value.visible = false
  if (!t) return
  chat.setDraftInput(`关于“${t}”，结合我的情况具体应该怎么操作？`)
}

async function copySelection() {
  const t = selectionBar.value.text
  selectionBar.value.visible = false
  try {
    await navigator.clipboard.writeText(t)
  } catch { /* 静默 */ }
}

// 加载会话列表
onMounted(() => {
  chat.loadSessions()
  document.addEventListener('mouseup', handleMouseUp)
  document.addEventListener('mousedown', handleMouseDown)
  if (route.params.sessionId) {
    chat.loadMessages(route.params.sessionId)
  } else if (route.query.q) {
    const rawQ = Array.isArray(route.query.q) ? route.query.q[0] : route.query.q
    const q = String(rawQ || '').trim()
    router.replace({ query: { ...route.query, q: undefined } })
    if (q && !chat.isStreaming) chat.sendMessage(q)
  }
})

onBeforeUnmount(() => {
  document.removeEventListener('mouseup', handleMouseUp)
  document.removeEventListener('mousedown', handleMouseDown)
})

watch(
  () => route.params.sessionId,
  (newVal) => {
    if (newVal) {
      selectedSource.value = null
      chat.loadMessages(newVal)
    }
  }
)

watch(
  () => chat.currentSessionId,
  () => {
    selectedSource.value = null
  }
)

watch(
  () => chat.messages.length,
  async () => {
    await nextTick()
    messagesEnd.value?.scrollIntoView({ behavior: 'smooth' })
  }
)

function sendAsk(text, options = {}) {
  const t = (text || askText.value).trim()
  if (!t || chat.isStreaming) return
  askText.value = ''
  chat.sendMessage(t, options)
}

function openClarify(type = 'labor') {
  clarifyInitialType.value = type
  showClarifyModal.value = true
}

function openCalc(tab = 'n1') {
  calcInitialTab.value = tab
  showCalcModal.value = true
}

function handleOpenDocFromChat(answerContent) {
  // 提取简短上下文跳转文书生成页
  const lastUser = [...chat.messages].reverse().find((m) => m.role === 'user')
  const brief = (lastUser?.content || answerContent || '').replace(/\s+/g, ' ').slice(0, 220)
  router.push({ name: 'Documents', query: brief ? { q: brief } : {} })
}

function handleSelectSource(src) {
  selectedSource.value = src
  showMobileCite.value = true
}

function exportSessionMarkdown() {
  if (!chat.messages.length) return
  const title = chat.currentSession?.title || '法律咨询记录'
  const md =
    `# ${title}\n\n` +
    chat.messages
      .map((m) => `## ${m.role === 'user' ? '我的提问' : 'AI 法律分析'}\n\n${m.content || ''}\n`)
      .join('\n---\n\n')
  const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${title.slice(0, 24)}.md`
  a.click()
  URL.revokeObjectURL(url)
}

// 汇总当前会话所有 AI 消息的引用来源（按标题/案号去重）
const citeList = computed(() => {
  const seen = new Set()
  const list = []
  for (const m of chat.messages) {
    for (const s of m.sources || []) {
      const key = s.case_number || s.title || (s.content || '').slice(0, 30)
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
    <!-- 左侧会话侧边栏 -->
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
      class="md:hidden fixed bottom-24 left-4 z-10 w-10 h-10 rounded-full shadow-lg flex items-center justify-center cursor-pointer"
      :style="{ backgroundColor: 'var(--primary)', color: '#fff' }"
      title="会话列表"
    >
      <svg v-if="showSidebar" class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
      </svg>
      <svg v-else class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16" />
      </svg>
    </button>

    <!-- 右半部分：聊天区 + 引用详情抽屉 -->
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

        <!-- 对话顶部轻量工具栏（有消息时展示） -->
        <div
          v-if="chat.messages.length > 0"
          class="px-4 py-2 border-b flex items-center justify-between gap-2 text-xs"
          :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)' }"
        >
          <div class="font-medium truncate" :style="{ color: 'var(--text)' }">
            {{ chat.currentSession?.title || '当前法律咨询' }}
          </div>
          <div class="flex items-center gap-1.5 flex-shrink-0">
            <button
              @click="exportSessionMarkdown"
              class="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border cursor-pointer"
              :style="{ borderColor: 'var(--border)', color: 'var(--text-secondary)', backgroundColor: 'var(--bg-secondary)' }"
            >
              <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
              </svg>
              <span class="hidden sm:inline">导出咨询</span>
            </button>
            <button
              v-if="citeList.length > 0"
              @click="showMobileCite = !showMobileCite"
              class="lg:hidden inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border cursor-pointer"
              :style="{ borderColor: 'var(--primary)', color: 'var(--primary)', backgroundColor: 'rgba(30,58,110,0.06)' }"
            >
              <span>参考判例 ({{ citeList.length }})</span>
            </button>
          </div>
        </div>

        <!-- 消息列表 / 欢迎页 -->
        <div class="flex-1 overflow-y-auto" :style="{ backgroundColor: 'var(--bg)' }">
          <!-- 生活化欢迎页 -->
          <div
            v-if="chat.messages.length === 0"
            class="max-w-3xl mx-auto px-4 py-8 sm:py-12 space-y-6"
          >
            <div class="text-center space-y-1.5">
              <div class="font-serif text-xl sm:text-2xl font-bold" :style="{ color: 'var(--text)' }">
                您好，我是您的 AI 法律咨询助手
              </div>
              <p class="text-[13px]" :style="{ color: 'var(--text-secondary)' }">
                不用懂法律术语，像聊天一样说出您遇到的麻烦，我会结合真实判例与现行法条为您支招
              </p>
            </div>

            <!-- 中央大提问框 -->
            <div
              class="w-full max-w-2xl mx-auto flex items-center gap-2 p-1.5 pl-3.5 rounded-xl"
              :style="{ backgroundColor: 'var(--bg)', border: '1.5px solid var(--primary)', boxShadow: 'var(--shadow-md)' }"
            >
              <svg class="w-4 h-4 flex-shrink-0" style="color: var(--text-muted)" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
              </svg>
              <input
                v-model="askText"
                type="text"
                placeholder="描述您的法律问题，例如：公司拖欠两个月工资不发怎么办？"
                class="flex-1 min-w-0 border-none outline-none text-sm bg-transparent"
                :style="{ color: 'var(--text)' }"
                @keydown.enter="sendAsk()"
              />
              <button
                class="px-4 py-2 rounded-lg text-sm font-semibold text-white cursor-pointer flex-shrink-0 transition-all hover:opacity-95"
                :style="{ background: 'var(--grad)' }"
                @click="sendAsk()"
              >
                发送
              </button>
            </div>

            <!-- 4 个任务型技能入口卡（简洁单色线框图标） -->
            <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              <button
                @click="openClarify('labor')"
                class="p-3.5 rounded-xl border text-left cursor-pointer transition-colors space-y-1.5"
                :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }"
                @mouseenter="$event.currentTarget.style.borderColor = 'var(--primary)'"
                @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
              >
                <svg class="w-5 h-5" :style="{ color: 'var(--primary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.75" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" />
                </svg>
                <div class="text-xs font-semibold" :style="{ color: 'var(--text)' }">帮我理清案情</div>
                <div class="text-[11px] leading-snug" :style="{ color: 'var(--text-muted)' }">不会提问？点选填空自动生成</div>
              </button>

              <button
                @click="chatInputRef?.triggerFileSelect()"
                class="p-3.5 rounded-xl border text-left cursor-pointer transition-colors space-y-1.5"
                :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }"
                @mouseenter="$event.currentTarget.style.borderColor = 'var(--primary)'"
                @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
              >
                <svg class="w-5 h-5" :style="{ color: 'var(--primary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.75" d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />
                </svg>
                <div class="text-xs font-semibold" :style="{ color: 'var(--text)' }">合同 / 借条排雷</div>
                <div class="text-[11px] leading-snug" :style="{ color: 'var(--text-muted)' }">上传 PDF/Word，揪出霸王条款</div>
              </button>

              <button
                @click="openCalc('n1')"
                class="p-3.5 rounded-xl border text-left cursor-pointer transition-colors space-y-1.5"
                :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }"
                @mouseenter="$event.currentTarget.style.borderColor = 'var(--primary)'"
                @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
              >
                <svg class="w-5 h-5" :style="{ color: 'var(--primary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.75" d="M9 7h6m0 10v-3m-3 3h.01M9 17h.01M9 14h.01M12 14h.01M15 11h.01M12 11h.01M9 11h.01M7 21h10a2 2 0 002-2V5a2 2 0 00-2-2H7a2 2 0 00-2 2v14a2 2 0 002 2z" />
                </svg>
                <div class="text-xs font-semibold" :style="{ color: 'var(--text)' }">赔偿与诉讼费计算</div>
                <div class="text-[11px] leading-snug" :style="{ color: 'var(--text-muted)' }">N+1 补偿、诉讼费、逾期利息</div>
              </button>

              <button
                @click="router.push({ name: 'Documents' })"
                class="p-3.5 rounded-xl border text-left cursor-pointer transition-colors space-y-1.5"
                :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }"
                @mouseenter="$event.currentTarget.style.borderColor = 'var(--primary)'"
                @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
              >
                <svg class="w-5 h-5" :style="{ color: 'var(--primary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.75" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                </svg>
                <div class="text-xs font-semibold" :style="{ color: 'var(--text)' }">帮写维权文书</div>
                <div class="text-[11px] leading-snug" :style="{ color: 'var(--text-muted)' }">起诉状、律师函、解除通知书</div>
              </button>
            </div>

            <!-- 6 大生活场景分类 + 换一批 -->
            <div class="rounded-xl border p-4 space-y-3" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }">
              <div class="flex items-center justify-between gap-2">
                <div class="flex items-center gap-1.5 overflow-x-auto pb-0.5">
                  <button
                    v-for="sc in SCENARIOS"
                    :key="sc.id"
                    @click="activeScenarioId = sc.id"
                    class="px-3 py-1 rounded-full text-xs font-medium whitespace-nowrap cursor-pointer transition-colors border"
                    :style="activeScenarioId === sc.id
                      ? { backgroundColor: 'var(--primary)', borderColor: 'var(--primary)', color: '#fff' }
                      : { backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
                  >
                    {{ sc.label }}
                  </button>
                </div>
                <button
                  @click="shuffleQuestions"
                  class="flex-shrink-0 inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-xs cursor-pointer"
                  :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
                >
                  <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
                  </svg>
                  <span>换一批</span>
                </button>
              </div>

              <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <button
                  v-for="q in currentScenarioQuestions"
                  :key="q"
                  @click="sendAsk(q)"
                  class="p-3 rounded-xl border text-left text-xs leading-relaxed cursor-pointer transition-colors flex items-start justify-between gap-2"
                  :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
                  @mouseenter="$event.currentTarget.style.borderColor = 'var(--primary)'"
                  @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
                >
                  <span>{{ q }}</span>
                  <svg class="w-3.5 h-3.5 flex-shrink-0 mt-0.5" :style="{ color: 'var(--text-muted)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7" />
                  </svg>
                </button>
              </div>
            </div>
          </div>

          <!-- 消息列表 -->
          <div v-else class="max-w-3xl mx-auto">
            <ChatMessage
              v-for="(msg, i) in chat.messages"
              :key="i"
              :message="msg"
              :index="i"
              :is-last="i === chat.messages.length - 1"
              :streaming="chat.isStreaming && i === chat.messages.length - 1"
              @regenerate="chat.regenerateFromMessage($event)"
              @edit-resend="chat.setDraftInput($event)"
              @followup="chat.sendMessage($event, { skipClarify: true })"
              @select-source="handleSelectSource"
              @submit-clarify="chat.sendMessage($event, { skipClarify: true })"
              @skip-clarify="chat.sendMessage('暂不补充更多细节，请直接根据我刚才的问题给出通用的法律分析与维权步骤。', { skipClarify: true })"
              @open-calc="openCalc($event || 'n1')"
              @open-doc="handleOpenDocFromChat"
            />
            <div ref="messagesEnd"></div>
          </div>
        </div>

        <!-- 输入区 -->
        <ChatInput
          ref="chatInputRef"
          @open-clarify="openClarify('labor')"
          @open-calc="openCalc('n1')"
        />
      </div>

      <!-- 右侧参考判例交互抽屉 -->
      <CiteDrawerPanel
        v-if="citeList.length > 0"
        :sources="citeList"
        :selected="selectedSource"
        :mobile-open="showMobileCite"
        @select="selectedSource = $event"
        @back="selectedSource = null"
        @close="showMobileCite = false"
      />
    </div>

    <!-- 划词大白话解释浮动工具条 -->
    <Teleport to="body">
      <div
        v-if="selectionBar.visible"
        data-selection-toolbar
        class="fixed z-50 rounded-xl border px-1.5 py-1 flex items-center gap-1 text-xs"
        :style="{
          top: `${selectionBar.top}px`,
          left: `${selectionBar.left}px`,
          backgroundColor: 'var(--bg)',
          borderColor: 'var(--border)',
          boxShadow: 'var(--shadow-lg)',
          color: 'var(--text)',
        }"
      >
        <button
          @click="explainSelection"
          class="px-2 py-1 rounded-lg border-none bg-transparent font-medium cursor-pointer"
          :style="{ color: 'var(--primary)' }"
        >
          大白话解释
        </button>
        <span :style="{ color: 'var(--border)' }">|</span>
        <button
          @click="followUpSelection"
          class="px-2 py-1 rounded-lg border-none bg-transparent cursor-pointer"
          :style="{ color: 'var(--text)' }"
        >
          针对此句追问
        </button>
        <span :style="{ color: 'var(--border)' }">|</span>
        <button
          @click="copySelection"
          class="px-2 py-1 rounded-lg border-none bg-transparent cursor-pointer"
          :style="{ color: 'var(--text-secondary)' }"
        >
          复制
        </button>
      </div>
    </Teleport>

    <!-- 理清案情引导表单弹窗 -->
    <CaseClarifyModal
      :open="showClarifyModal"
      :initial-type="clarifyInitialType"
      @close="showClarifyModal = false"
      @submit="sendAsk($event, { skipClarify: true })"
    />

    <!-- 实用法律计算器弹窗 -->
    <LegalCalculatorModal
      :open="showCalcModal"
      :initial-tab="calcInitialTab"
      @close="showCalcModal = false"
      @ask="sendAsk($event, { skipClarify: true })"
    />
  </div>
</template>
