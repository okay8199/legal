<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const auth = useAuthStore()
const askText = ref('')

// 首页提问框：有内容带着问题去咨询页直接开问，没内容就只跳过去
function startAsk() {
  const q = askText.value.trim()
  router.push(q ? { path: '/chat', query: { q } } : '/chat')
}

const quickChips = [
  '租房纠纷 · 押金退还',
  '劳动仲裁 · 拖欠工资',
  '买卖合同 · 货款追讨',
  '交通事故 · 赔偿标准',
  '遗产继承 · 公证流程',
]
</script>

<template>
  <div>
    <!-- ==================== Hero：中央提问框（替代原渐变横幅） ==================== -->
    <section
      class="relative overflow-hidden border-b"
      :style="{
        background: 'linear-gradient(180deg, rgba(30,58,110,0.04), rgba(30,58,110,0) 70%)',
        borderColor: 'var(--border)',
      }"
    >
      <!-- 天平装饰（淡到只剩轮廓） -->
      <svg
        class="absolute pointer-events-none hidden md:block"
        style="top: 24px; right: 6%; color: var(--primary); opacity: 0.06"
        width="180" height="160" viewBox="0 0 340 300" fill="none" stroke="currentColor" stroke-width="10" stroke-linecap="round"
      >
        <circle cx="170" cy="46" r="7" />
        <line x1="170" y1="53" x2="170" y2="262" />
        <line x1="110" y1="268" x2="230" y2="268" />
        <line x1="56" y1="70" x2="284" y2="70" />
        <path d="M18 150 A 38 38 0 0 0 94 150" />
        <path d="M246 150 A 38 38 0 0 0 322 150" />
      </svg>

      <div class="relative max-w-3xl mx-auto px-4 pt-16 pb-14 text-center">
        <div
          class="inline-flex items-center gap-2 px-4 py-1.5 rounded-full text-xs tracking-wider mb-6"
          :style="{
            color: 'var(--accent)',
            backgroundColor: 'rgba(47,93,158,0.1)',
            border: '1px solid rgba(47,93,158,0.35)',
          }"
        >
          <span class="w-1.5 h-1.5 rounded-full" :style="{ backgroundColor: 'var(--accent)' }"></span>
          智能法律服务系统
        </div>

        <h1 class="font-serif text-3xl md:text-4xl font-bold leading-snug mb-4" :style="{ color: 'var(--text)' }">
          说出你的法律问题<br />
          <span :style="{ color: 'var(--accent)' }">AI 为你检索依据、给出分析</span>
        </h1>
        <p class="text-base mb-9" :style="{ color: 'var(--text-secondary)' }">
          法律咨询 · 类案检索 · 文书生成，一站式完成，每个回答都标注法律依据
        </p>

        <!-- 中央提问框 -->
        <div
          class="max-w-2xl mx-auto flex items-center gap-2.5 p-2 pl-4 rounded-xl bg-white"
          :style="{ border: '2px solid var(--primary)', boxShadow: '0 8px 24px rgba(30,58,110,0.1)' }"
        >
          <svg class="w-5 h-5 flex-shrink-0" style="color: var(--text-muted)" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
          </svg>
          <input
            v-model="askText"
            type="text"
            placeholder="描述你的法律问题，如：租房漏水房东不维修，能退租吗？"
            class="flex-1 min-w-0 border-none outline-none text-[15px] bg-transparent"
            :style="{ color: 'var(--text)' }"
            @keydown.enter="startAsk"
          />
          <button
            class="px-5 py-2.5 rounded-lg text-sm font-semibold text-white cursor-pointer transition-all hover:shadow-lg flex-shrink-0"
            :style="{ background: 'var(--grad)', boxShadow: '0 6px 16px rgba(30,58,110,0.35)' }"
            @click="startAsk"
          >
            开始咨询
          </button>
        </div>

        <!-- 快捷问题 -->
        <div class="flex flex-wrap gap-2.5 justify-center mt-5">
          <button
            v-for="c in quickChips"
            :key="c"
            class="px-4 py-1.5 rounded-full text-[13px] cursor-pointer transition-colors"
            :style="{ color: 'var(--text-secondary)', backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }"
            @mouseenter="$event.currentTarget.style.borderColor = 'var(--accent)'"
            @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
            @click="askText = c.split(' · ')[0]; startAsk()"
          >
            {{ c }}
          </button>
        </div>

        <p class="mt-4 text-xs" :style="{ color: 'var(--text-muted)' }">
          基于 50,000+ 裁判案例与法律知识库 · 回答仅供参考
        </p>
      </div>
    </section>

    <!-- ==================== 数据行（内联细线式，替代原白卡） ==================== -->
    <section class="max-w-3xl mx-auto px-4 py-7 flex justify-center">
      <div class="text-center px-11">
        <div class="font-serif text-3xl font-bold" :style="{ color: 'var(--accent)' }">10,000+</div>
        <div class="text-sm mt-0.5" :style="{ color: 'var(--text-secondary)' }">累计法律服务</div>
      </div>
      <div class="text-center px-11 border-l" :style="{ borderColor: 'var(--border)' }">
        <div class="font-serif text-3xl font-bold" :style="{ color: 'var(--accent)' }">500+</div>
        <div class="text-sm mt-0.5" :style="{ color: 'var(--text-secondary)' }">法律文书模板</div>
      </div>
      <div class="text-center px-11 border-l" :style="{ borderColor: 'var(--border)' }">
        <div class="font-serif text-3xl font-bold" :style="{ color: 'var(--accent)' }">50,000+</div>
        <div class="text-sm mt-0.5" :style="{ color: 'var(--text-secondary)' }">案例库收录</div>
      </div>
    </section>

    <!-- ==================== 三步流程（新增） ==================== -->
    <section class="max-w-3xl mx-auto px-4 pb-16">
      <div class="text-center mb-10">
        <h2 class="font-serif text-2xl font-bold mb-2.5" :style="{ color: 'var(--text)' }">三步获得专业法律意见</h2>
        <div class="w-12 h-0.5 mx-auto" :style="{ backgroundColor: 'var(--accent)' }"></div>
      </div>
      <div class="grid md:grid-cols-3 gap-6">
        <div class="p-6 rounded-xl" :style="{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }">
          <div class="w-8 h-8 rounded-full flex items-center justify-center font-serif font-bold text-sm text-white mb-3.5" :style="{ backgroundColor: 'var(--accent)' }">壹</div>
          <h3 class="text-base font-semibold mb-1.5" :style="{ color: 'var(--text)' }">描述你的问题</h3>
          <p class="text-[13px] leading-relaxed" :style="{ color: 'var(--text-secondary)' }">用大白话说明发生了什么，不需要专业术语，AI 会追问关键细节。</p>
        </div>
        <div class="p-6 rounded-xl" :style="{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }">
          <div class="w-8 h-8 rounded-full flex items-center justify-center font-serif font-bold text-sm text-white mb-3.5" :style="{ backgroundColor: 'var(--accent)' }">贰</div>
          <h3 class="text-base font-semibold mb-1.5" :style="{ color: 'var(--text)' }">AI 检索法律依据</h3>
          <p class="text-[13px] leading-relaxed" :style="{ color: 'var(--text-secondary)' }">同步检索法条、司法解释与裁判案例，找出与你的案情最相近的依据。</p>
        </div>
        <div class="p-6 rounded-xl" :style="{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }">
          <div class="w-8 h-8 rounded-full flex items-center justify-center font-serif font-bold text-sm text-white mb-3.5" :style="{ backgroundColor: 'var(--accent)' }">叁</div>
          <h3 class="text-base font-semibold mb-1.5" :style="{ color: 'var(--text)' }">获得分析与建议</h3>
          <p class="text-[13px] leading-relaxed" :style="{ color: 'var(--text-secondary)' }">得到附引用来源的分析意见，可直接继续生成起诉状等法律文书。</p>
        </div>
      </div>
    </section>

    <!-- ==================== 回答示例：每个回答都带着依据来（新增） ==================== -->
    <section class="py-16" :style="{ backgroundColor: 'var(--primary-dark)' }">
      <div class="max-w-4xl mx-auto px-4">
        <div class="text-center mb-8">
          <h2 class="font-serif text-2xl font-bold text-white mb-2.5">每个回答，都带着依据来</h2>
          <p class="text-[13px]" :style="{ color: 'rgba(255,255,255,0.6)' }">AI 回答中的每一个结论都能追溯到法条、类案或知识库原文</p>
        </div>
        <div class="grid md:grid-cols-5 rounded-2xl overflow-hidden" :style="{ boxShadow: 'var(--shadow-lg)' }">
          <div class="md:col-span-3 p-6 md:p-7 text-[15px] leading-relaxed text-white" :style="{ backgroundColor: 'var(--primary)' }">
            <div class="text-xs tracking-widest mb-2" :style="{ color: 'var(--accent-light)' }">用户提问</div>
            我和房东签了一年合同，住了三个月房屋漏水严重，房东不维修，我想退租并要回押金，怎么办？
          </div>
          <div class="md:col-span-2 p-6 md:p-7 text-sm leading-relaxed bg-white" :style="{ color: 'var(--text)' }">
            <div class="text-xs tracking-widest mb-2" :style="{ color: 'var(--accent)' }">AI 回答</div>
            <strong :style="{ color: 'var(--primary)' }">你有权要求维修或解除合同。</strong>依据《民法典》第七百一十二条，出租人应当履行维修义务；经催告仍不履行的，你可以自行维修并由房东承担费用，漏水严重影响居住的还可以解除合同、要求退还押金。建议先书面催告并保留照片、聊天记录等证据。如房东拒不配合，可向房屋所在地法院起诉。
            <div class="mt-3 pt-3 text-xs space-y-1" :style="{ borderTop: '1px dashed var(--border)', color: 'var(--text-secondary)' }">
              <div><span class="inline-flex w-4 h-4 rounded items-center justify-center mr-1 text-[11px] font-semibold" :style="{ backgroundColor: 'rgba(47,93,158,0.18)', color: 'var(--accent)' }">1</span>《民法典》第七百一十二条 · 维修义务</div>
              <div><span class="inline-flex w-4 h-4 rounded items-center justify-center mr-1 text-[11px] font-semibold" :style="{ backgroundColor: 'rgba(47,93,158,0.18)', color: 'var(--accent)' }">2</span>类案 (2021)京01民终1234号 · 催告后解除合同获支持</div>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- ==================== 核心功能区（保留，卡片重绘） ==================== -->
    <section class="max-w-3xl mx-auto px-4 pt-16 pb-4 text-center">
      <h2 class="font-serif text-2xl font-bold mb-2.5" :style="{ color: 'var(--text)' }">核心法律服务</h2>
      <div class="w-12 h-0.5 mx-auto" :style="{ backgroundColor: 'var(--accent)' }"></div>
    </section>
    <section class="max-w-3xl mx-auto px-4 pt-8 pb-16 grid md:grid-cols-3 gap-6">
      <router-link
        v-for="f in [
          { to: '/chat', title: '法律咨询', desc: '与 AI 对话分析案情，回答逐条标注法条与类案来源，可追问细节。', cta: '开始咨询', icon: 'M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z' },
          { to: '/documents', title: '文书生成', desc: '起诉状、答辩状、仲裁申请书一键成稿，纸面实时预览，支持导出。', cta: '开始生成', icon: 'M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z' },
          { to: '/cases', title: '案例检索', desc: '按案由、法院层级组合筛选，快速找到与案情最相近的裁判案例。', cta: '开始检索', icon: 'M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z' },
        ]"
        :key="f.to"
        :to="f.to"
        class="group block p-7 rounded-xl no-underline transition-all duration-300 hover:-translate-y-1"
        :style="{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }"
        @mouseenter="$event.currentTarget.style.boxShadow = 'var(--shadow-lg)'"
        @mouseleave="$event.currentTarget.style.boxShadow = 'var(--shadow-sm)'"
      >
        <div class="w-12 h-12 rounded-lg flex items-center justify-center mb-4 transition-colors" :style="{ backgroundColor: 'rgba(30,58,110,0.08)', color: 'var(--primary)' }">
          <svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" :d="f.icon" />
          </svg>
        </div>
        <h3 class="text-base font-semibold mb-2" :style="{ color: 'var(--text)' }">{{ f.title }}</h3>
        <p class="text-[13px] leading-relaxed mb-3.5" :style="{ color: 'var(--text-secondary)' }">{{ f.desc }}</p>
        <div class="flex items-center gap-1 text-xs font-medium" :style="{ color: 'var(--accent)' }">
          {{ f.cta }}
          <svg class="w-3.5 h-3.5 transition-transform group-hover:translate-x-1" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 7l5 5m0 0l-5 5m5-5H6" />
          </svg>
        </div>
      </router-link>
    </section>

    <!-- ==================== 底部 CTA（深蓝色块） ==================== -->
    <section class="py-16 px-4 text-center" :style="{ backgroundColor: 'var(--primary-dark)' }">
      <h2 class="font-serif text-2xl font-bold text-white mb-3">开始您的智能法律之旅</h2>
      <p class="text-sm mb-7" :style="{ color: 'rgba(255,255,255,0.65)' }">注册即可免费体验，让专业法律帮助触手可及</p>
      <router-link
        v-if="auth.isLoggedIn"
        to="/chat"
        class="inline-flex items-center gap-2 px-7 py-3 rounded-lg text-sm font-semibold no-underline transition-all hover:shadow-xl"
        :style="{ backgroundColor: '#ffffff', color: 'var(--primary)', boxShadow: '0 6px 18px rgba(0,0,0,0.25)' }"
      >
        进入咨询
      </router-link>
      <router-link
        v-else
        to="/register"
        class="inline-flex items-center gap-2 px-7 py-3 rounded-lg text-sm font-semibold no-underline transition-all hover:shadow-xl"
        :style="{ backgroundColor: '#ffffff', color: 'var(--primary)', boxShadow: '0 6px 18px rgba(0,0,0,0.25)' }"
      >
        免费注册
      </router-link>
    </section>
  </div>
</template>
