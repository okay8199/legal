<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { searchCases, getCaseDetail } from '../api/cases'

const route = useRoute()
const query = ref('')
const activeQuery = ref('')
const courtFilter = ref('')
const caseTypeFilter = ref('')
const results = ref([])
const total = ref(0)
const loading = ref(false)
const error = ref('')
// 是否已经搜过：没搜之前不显示「未找到相关案例」
const searched = ref(false)

// 详情抽屉
const showDetail = ref(false)
const detailLoading = ref(false)
const detail = ref(null)

const courtOptions = ['最高人民法院', '高级人民法院', '中级人民法院', '基层人民法院']
const caseTypeOptions = ['民事', '刑事', '行政', '劳动争议', '知识产权', '海事海商']
// 热门搜索：前端固定词，点击即搜（后端暂无热搜统计接口）
const hotSearches = ['租房押金退还', '拖欠工资 劳动仲裁', '买卖合同违约金', '交通事故 全责赔偿', '民间借贷 利率上限']

const pageSize = 10
const currentPage = ref(1)
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))

async function doSearch(page = 1) {
  const q = query.value.trim()

  error.value = ''
  loading.value = true

  try {
    const params = { q, limit: pageSize, offset: (page - 1) * pageSize }
    if (courtFilter.value) params.court = courtFilter.value
    if (caseTypeFilter.value) params.case_type = caseTypeFilter.value
    const data = await searchCases(params)
    results.value = data.cases || []
    total.value = data.total || 0      // 满足条件的总数（后端返回的总数不受本页条数影响）
    activeQuery.value = q
    searched.value = true
    // 数据变少后请求的页码可能越界（比如停在第 3 页时只剩 2 页数据）：退回最后一页
    if (results.value.length === 0 && total.value > 0 && page > totalPages.value) {
      await doSearch(totalPages.value)
      return
    }
    currentPage.value = page
  } catch (e) {
    error.value = e.response?.data?.detail || '搜索失败，请重试'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  if (route.query.q) {
    query.value = String(Array.isArray(route.query.q) ? route.query.q[0] : route.query.q).trim()
  }
  doSearch(1)
})

function searchHot(word) {
  query.value = word
  doSearch()
}

async function openDetail(caseId) {
  detailLoading.value = true
  showDetail.value = true
  detail.value = null
  try {
    detail.value = await getCaseDetail(caseId)
  } catch {
    detail.value = null
  } finally {
    detailLoading.value = false
  }
}

function closeDetail() {
  showDetail.value = false
  detail.value = null
}

function handleKeydown(e) {
  // 输入法选词时按的回车不是搜索（部分浏览器此时 e.key 也是 Enter）
  if (e.isComposing || e.keyCode === 229) return
  if (e.key === 'Enter') doSearch()
}
</script>

<template>
  <div class="max-w-5xl mx-auto px-4 py-8">
    <!-- 搜索区：大输入框 + 热门搜索（替代原"普通输入框+两个下拉"） -->
    <div class="p-5 rounded-2xl border mb-5" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }">
      <div class="flex gap-3">
        <input
          v-model="query"
          @keydown="handleKeydown"
          type="text"
          placeholder="输入案由、关键词或完整案情描述…"
          class="flex-1 px-4 py-3 rounded-xl border text-[15px] outline-none"
          :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
        />
        <button
          @click="doSearch()"
          :disabled="loading"
          class="px-7 py-3 rounded-xl text-white font-semibold text-sm transition-all disabled:opacity-50 cursor-pointer hover:shadow-lg"
          :style="{ background: 'var(--grad)', boxShadow: '0 4px 14px rgba(30,58,110,0.3)' }"
        >
          检 索
        </button>
      </div>
      <div class="flex items-center gap-2 mt-3 flex-wrap text-xs" :style="{ color: 'var(--text-muted)' }">
        热门搜索：
        <button
          v-for="w in hotSearches"
          :key="w"
          @click="searchHot(w)"
          class="px-3 py-1 rounded-full cursor-pointer text-xs transition-colors"
          :style="{ color: 'var(--text-secondary)', backgroundColor: 'var(--bg)', border: '1px dashed var(--border)' }"
          @mouseenter="$event.currentTarget.style.borderColor = 'var(--accent)'"
          @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
        >
          {{ w }}
        </button>
      </div>
    </div>

    <!-- 结果布局：左侧筛选面板 + 右侧结果（窄屏筛选面板折叠到上方） -->
    <div class="grid md:grid-cols-[232px_1fr] gap-5 items-start">

      <!-- 筛选面板（radio 单选，选择即重新搜索；与后端 court/case_type 参数一一对应） -->
      <div class="rounded-xl border p-4 md:sticky md:top-[72px]" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }">
        <div class="flex items-center justify-between mb-3">
          <span class="text-[13px] font-semibold" :style="{ color: 'var(--text)' }">筛选条件</span>
          <button
            class="text-[11px] cursor-pointer border-none bg-transparent p-0"
            :style="{ color: 'var(--accent)' }"
            @click="courtFilter = ''; caseTypeFilter = ''; doSearch(1)"
          >重置</button>
        </div>

        <div class="py-2.5 border-t" :style="{ borderColor: 'var(--border)' }">
          <div class="text-xs mb-1.5" :style="{ color: 'var(--text-muted)' }">案件类型</div>
          <label class="flex items-center gap-1.5 text-[13px] py-0.5 cursor-pointer" :style="{ color: 'var(--text-secondary)' }">
            <input type="radio" value="" v-model="caseTypeFilter" @change="doSearch(1)" class="accent-[#1e3a6e]" /> 全部
          </label>
          <label v-for="t in caseTypeOptions" :key="t" class="flex items-center gap-1.5 text-[13px] py-0.5 cursor-pointer" :style="{ color: 'var(--text-secondary)' }">
            <input type="radio" :value="t" v-model="caseTypeFilter" @change="doSearch(1)" class="accent-[#1e3a6e]" /> {{ t }}
          </label>
        </div>

        <div class="py-2.5 border-t" :style="{ borderColor: 'var(--border)' }">
          <div class="text-xs mb-1.5" :style="{ color: 'var(--text-muted)' }">法院层级</div>
          <label class="flex items-center gap-1.5 text-[13px] py-0.5 cursor-pointer" :style="{ color: 'var(--text-secondary)' }">
            <input type="radio" value="" v-model="courtFilter" @change="doSearch(1)" class="accent-[#1e3a6e]" /> 全部
          </label>
          <label v-for="c in courtOptions" :key="c" class="flex items-center gap-1.5 text-[13px] py-0.5 cursor-pointer" :style="{ color: 'var(--text-secondary)' }">
            <input type="radio" :value="c" v-model="courtFilter" @change="doSearch(1)" class="accent-[#1e3a6e]" /> {{ c }}
          </label>
        </div>
      </div>

      <!-- 右侧：结果 -->
      <div class="min-w-0">
        <!-- 错误提示 -->
        <div v-if="error" class="text-sm p-3 rounded-lg mb-4" style="color: #b91c1c; background-color: rgba(185, 28, 28, 0.08);">
          {{ error }}
        </div>

        <!-- 初始态：还没搜索 -->
        <div v-if="!searched && !loading" class="text-center py-14">
          <div class="text-4xl mb-3">🔍</div>
          <p class="text-sm" :style="{ color: 'var(--text-secondary)' }">支持案由、关键词组合搜索，也可以直接粘贴一段案情描述</p>
        </div>

        <!-- 加载中 -->
        <div v-else-if="loading" class="text-center py-14">
          <div class="text-sm" :style="{ color: 'var(--text-secondary)' }">搜索中...</div>
        </div>

        <!-- 空结果 -->
        <div v-else-if="searched && results.length === 0" class="text-center py-14">
          <div class="text-4xl mb-3">🔍</div>
          <p class="text-sm mb-4" :style="{ color: 'var(--text-secondary)' }">未找到相关案例，试试减少筛选条件或换个关键词</p>
          <button
            class="px-4 py-2 rounded-lg text-white text-sm font-medium cursor-pointer"
            :style="{ backgroundColor: 'var(--primary)' }"
            @click="courtFilter = ''; caseTypeFilter = ''; doSearch()"
          >清空筛选条件</button>
        </div>

        <!-- 结果列表 -->
        <template v-else-if="results.length > 0">
          <div class="text-xs mb-2" :style="{ color: 'var(--text-muted)', fontFamily: 'Consolas, monospace' }">
            <template v-if="activeQuery">共 {{ total }} 条结果</template>
            <template v-else>共 {{ total }} 条案例（按标题首字母排序）</template>
          </div>

          <div
            v-for="(caseItem, i) in results"
            :key="caseItem.id || i"
            @click="openDetail(caseItem.id)"
            class="p-4 rounded-xl border cursor-pointer transition-all hover:shadow-md mb-2.5"
            :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)' }"
            @mouseenter="$event.currentTarget.style.borderColor = 'var(--primary-light)'"
            @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
          >
            <div class="flex items-start justify-between gap-3 mb-2">
              <h3 class="font-semibold text-[15px] leading-relaxed m-0" :style="{ color: 'var(--text)' }">{{ caseItem.title || '无标题' }}</h3>
              <span class="flex-shrink-0 text-xs px-2 py-0.5 rounded" :style="{ color: 'var(--primary)', backgroundColor: 'rgba(30,58,110,0.07)' }">
                {{ caseItem.case_type || '其他' }}
              </span>
            </div>
            <div class="flex flex-wrap gap-x-4 gap-y-1 text-xs mb-2" :style="{ color: 'var(--text-secondary)' }">
              <span style="font-family: Consolas, monospace">案号：{{ caseItem.case_number || '-' }}</span>
              <span>{{ caseItem.court || '-' }}</span>
              <span>{{ caseItem.judgment_date || '-' }}</span>
            </div>
            <p class="text-[12.5px] line-clamp-2 m-0 leading-relaxed" :style="{ color: 'var(--text-secondary)' }">
              {{ caseItem.summary || '暂无摘要' }}
            </p>
          </div>

          <!-- 翻页（总数超过一页时才显示） -->
          <div
            v-if="!loading && total > pageSize"
            class="flex items-center justify-center gap-4 mt-5 text-sm"
          >
            <button
              @click="doSearch(currentPage - 1)"
              :disabled="currentPage <= 1"
              class="px-4 py-2 rounded-lg border cursor-pointer transition-opacity disabled:opacity-40 disabled:cursor-default"
              :style="{ color: 'var(--text)', borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }"
            >
              上一页
            </button>
            <span :style="{ color: 'var(--text-secondary)' }">第 {{ currentPage }} / {{ totalPages }} 页</span>
            <button
              @click="doSearch(currentPage + 1)"
              :disabled="currentPage >= totalPages"
              class="px-4 py-2 rounded-lg border cursor-pointer transition-opacity disabled:opacity-40 disabled:cursor-default"
              :style="{ color: 'var(--text)', borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }"
            >
              下一页
            </button>
          </div>
        </template>
      </div>
    </div>

    <!-- 案例详情抽屉（从右侧滑出，替代原居中弹窗：看详情时不丢检索列表上下文） -->
    <Teleport to="body">
      <div
        v-if="showDetail"
        @click.self="closeDetail"
        class="fixed inset-0 z-50 flex justify-end"
        style="background-color: rgba(20,42,82,0.45);"
      >
        <div
          class="w-full sm:w-[560px] h-full overflow-y-auto p-6 sm:p-7"
          :style="{ backgroundColor: 'var(--bg)', color: 'var(--text)', boxShadow: '-12px 0 40px rgba(20,42,82,0.25)' }"
        >
          <div class="flex items-start justify-between gap-3 pb-3.5 mb-4 border-b" :style="{ borderColor: 'var(--border)' }">
            <h3 class="font-serif text-base font-bold leading-relaxed m-0">{{ detail?.title || '案例详情' }}</h3>
            <button
              @click="closeDetail"
              class="flex-shrink-0 w-7 h-7 rounded-lg border-none cursor-pointer text-xs"
              :style="{ backgroundColor: 'var(--bg-tertiary)', color: 'var(--text-secondary)' }"
            >✕</button>
          </div>

          <div v-if="detailLoading" class="text-center py-8">
            <div class="text-sm" :style="{ color: 'var(--text-secondary)' }">加载中...</div>
          </div>

          <div v-else-if="detail" class="space-y-4">
            <div class="grid grid-cols-2 gap-3 p-4 rounded-xl" :style="{ backgroundColor: 'var(--bg-secondary)' }">
              <div>
                <div class="text-[11px] mb-0.5" :style="{ color: 'var(--text-muted)' }">案号</div>
                <div class="text-sm" style="font-family: Consolas, monospace">{{ detail.case_number || '-' }}</div>
              </div>
              <div>
                <div class="text-[11px] mb-0.5" :style="{ color: 'var(--text-muted)' }">审理法院</div>
                <div class="text-sm">{{ detail.court || '-' }}</div>
              </div>
              <div>
                <div class="text-[11px] mb-0.5" :style="{ color: 'var(--text-muted)' }">裁判日期</div>
                <div class="text-sm">{{ detail.judgment_date || '-' }}</div>
              </div>
              <div>
                <div class="text-[11px] mb-0.5" :style="{ color: 'var(--text-muted)' }">案件类型</div>
                <div class="text-sm">{{ detail.case_type || '-' }}</div>
              </div>
            </div>
            <div>
              <div class="text-sm font-semibold mb-1.5">裁判要旨</div>
              <div class="text-sm leading-relaxed" :style="{ color: 'var(--text-secondary)' }">{{ detail.summary }}</div>
            </div>
            <div v-if="detail.laws && detail.laws.length > 0">
              <div class="text-sm font-semibold mb-1.5">引用法条</div>
              <div>
                <span
                  v-for="(law, i) in detail.laws"
                  :key="i"
                  class="inline-flex px-2.5 py-1 rounded-md mr-1.5 mb-1.5 text-xs"
                  :style="{ backgroundColor: 'rgba(30,58,110,0.06)', border: '1px solid rgba(30,58,110,0.15)', color: 'var(--primary)' }"
                >{{ law }}</span>
              </div>
            </div>
            <div v-if="detail.content">
              <div class="text-sm font-semibold mb-1.5">裁判文书全文</div>
              <div class="text-sm leading-relaxed whitespace-pre-wrap" :style="{ color: 'var(--text-secondary)' }">{{ detail.content }}</div>
            </div>
          </div>

          <div v-else class="text-center py-8">
            <div class="text-sm" :style="{ color: 'var(--text-secondary)' }">加载失败或案例不存在</div>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
