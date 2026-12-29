<script setup>
import { useRouter } from 'vue-router'

const props = defineProps({
  sources: { type: Array, default: () => [] },
  selected: { type: Object, default: null },
  mobileOpen: { type: Boolean, default: false },
})
const emit = defineEmits(['select', 'back', 'close'])

const router = useRouter()

function goToCaseLibrary(source) {
  const q = source?.case_number || source?.title || ''
  router.push({ name: 'Cases', query: q ? { q } : {} })
}
</script>

<template>
  <!-- 移动端/中小屏遮罩 -->
  <div
    v-if="mobileOpen"
    class="fixed inset-0 bg-black/40 z-40 lg:hidden"
    @click="$emit('close')"
  ></div>

  <aside
    class="flex-col w-72 xl:w-80 flex-shrink-0 border-l h-full"
    :class="mobileOpen ? 'fixed top-14 right-0 bottom-0 z-50 flex shadow-xl lg:static lg:shadow-none' : 'hidden lg:flex'"
    :style="{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-secondary)' }"
  >
    <div
      class="px-4 py-3 text-[13px] font-semibold border-b flex items-center justify-between gap-2"
      :style="{ borderColor: 'var(--border)', color: 'var(--text)' }"
    >
      <div class="flex items-center gap-2 min-w-0">
        <svg class="w-4 h-4 flex-shrink-0" :style="{ color: 'var(--primary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253" />
        </svg>
        <span class="truncate">{{ selected ? '参考判例详情' : '本页参考判例' }}</span>
        <span
          v-if="!selected"
          class="text-[11px] font-normal px-1.5 rounded"
          :style="{ color: 'var(--accent)', backgroundColor: 'rgba(47,93,158,0.12)', fontFamily: 'Consolas, monospace' }"
        >
          {{ sources.length }}
        </span>
      </div>

      <div class="flex items-center gap-1.5 flex-shrink-0">
        <button
          v-if="selected"
          @click="$emit('back')"
          class="text-xs font-medium cursor-pointer border-none bg-transparent"
          :style="{ color: 'var(--primary)' }"
        >
          返回列表
        </button>
        <button
          @click="$emit('close')"
          class="lg:hidden p-1 rounded cursor-pointer border-none bg-transparent"
          :style="{ color: 'var(--text-muted)' }"
          title="关闭"
        >
          <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      </div>
    </div>

    <!-- 详情视图 -->
    <div v-if="selected" class="flex-1 overflow-y-auto p-3 space-y-3 text-xs">
      <div class="p-3 rounded-xl border space-y-1.5" :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)' }">
        <span
          v-if="selected.case_type"
          class="inline-block px-2 py-0.5 rounded text-[11px] font-medium"
          :style="{ backgroundColor: 'rgba(47,93,158,0.12)', color: 'var(--primary)' }"
        >
          {{ selected.case_type }}
        </span>
        <div class="text-[13px] font-semibold leading-snug" :style="{ color: 'var(--text)' }">
          {{ selected.title || '参考判例' }}
        </div>
        <div class="space-y-0.5 pt-1 text-[11px]" :style="{ color: 'var(--text-secondary)' }">
          <div v-if="selected.case_number">案号：{{ selected.case_number }}</div>
          <div v-if="selected.court">审理法院：{{ selected.court }}</div>
          <div v-if="selected.date">裁判日期：{{ selected.date }}</div>
        </div>
      </div>

      <div v-if="selected.content" class="p-3 rounded-xl border space-y-1.5" :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)' }">
        <div class="font-semibold" :style="{ color: 'var(--text)' }">裁判要旨 / 核心摘要</div>
        <div class="leading-relaxed whitespace-pre-wrap" :style="{ color: 'var(--text-secondary)' }">
          {{ selected.content }}
        </div>
      </div>

      <div v-if="selected.laws && selected.laws.length" class="p-3 rounded-xl border space-y-1.5" :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)' }">
        <div class="font-semibold" :style="{ color: 'var(--text)' }">引用法条</div>
        <ul class="space-y-1 pl-3 list-disc" :style="{ color: 'var(--text-secondary)' }">
          <li v-for="(law, idx) in selected.laws" :key="idx">{{ law }}</li>
        </ul>
      </div>

      <button
        @click="goToCaseLibrary(selected)"
        class="w-full py-2 rounded-xl text-xs font-medium text-white cursor-pointer flex items-center justify-center gap-1.5"
        :style="{ backgroundColor: 'var(--primary)' }"
      >
        <span>在案例库查看完整判例</span>
        <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
        </svg>
      </button>
    </div>

    <!-- 列表视图 -->
    <div v-else class="flex-1 overflow-y-auto p-2.5 space-y-2">
      <div
        v-for="(s, i) in sources"
        :key="i"
        @click="$emit('select', s)"
        class="p-3 rounded-xl border cursor-pointer transition-colors space-y-1"
        :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)' }"
        @mouseenter="$event.currentTarget.style.borderColor = 'var(--accent)'"
        @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
      >
        <div class="flex items-center justify-between gap-2">
          <span
            class="text-[11px] font-semibold px-1.5 py-0.5 rounded"
            :style="{ backgroundColor: 'rgba(47,93,158,0.12)', color: 'var(--accent)' }"
          >
            引用 {{ i + 1 }}
          </span>
          <span v-if="s.date" class="text-[11px]" :style="{ color: 'var(--text-muted)' }">{{ s.date }}</span>
        </div>
        <div class="text-xs font-medium leading-snug" :style="{ color: 'var(--text)' }">
          {{ s.title || `来源 ${i + 1}` }}
        </div>
        <div v-if="s.court || s.case_number" class="text-[11px] truncate" :style="{ color: 'var(--text-muted)' }">
          {{ [s.court, s.case_number].filter(Boolean).join(' · ') }}
        </div>
        <div v-if="s.content" class="text-[11px] leading-relaxed line-clamp-2" :style="{ color: 'var(--text-secondary)' }">
          {{ s.content }}
        </div>
        <div class="text-[11px] font-medium pt-0.5" :style="{ color: 'var(--primary)' }">查看详情</div>
      </div>

      <div v-if="sources.length === 0" class="text-xs text-center py-10 px-4" :style="{ color: 'var(--text-muted)' }">
        发起法律咨询后，AI 引用的法院判例与法律依据将展示在这里，点击可就地查看详情。
      </div>
    </div>
  </aside>
</template>
