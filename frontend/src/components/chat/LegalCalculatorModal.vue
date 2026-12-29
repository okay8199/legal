<script setup>
import { ref, computed, watch } from 'vue'

const props = defineProps({
  open: { type: Boolean, default: false },
  initialTab: { type: String, default: 'n1' },
})
const emit = defineEmits(['close', 'ask'])

const activeTab = ref('n1')

// 1. 劳动补偿金
const salary = ref(8000)
const years = ref(2.6)
const nType = ref('N1')

// 2. 民事诉讼费
const feeAmount = ref(50000)
const feeSimple = ref(true)

// 3. 借贷逾期利息
const principal = ref(30000)
const overdueDays = ref(180)
const annualRate = ref(3.1)

watch(
  () => props.open,
  (val) => {
    if (val && props.initialTab) activeTab.value = props.initialTab
  }
)

const n1Calc = computed(() => {
  const s = Math.max(0, Number(salary.value) || 0)
  const y = Math.max(0, Number(years.value) || 0)
  const full = Math.floor(y)
  const rem = y - full
  const n = full + (rem === 0 ? 0 : rem < 0.5 ? 0.5 : 1)
  let mult = n
  if (nType.value === 'N1') mult = n + 1
  if (nType.value === '2N') mult = n * 2
  const total = Math.round(s * mult)
  return { n, mult, total }
})

const feeCalc = computed(() => {
  const amt = Math.max(0, Number(feeAmount.value) || 0)
  let fee = 50
  if (amt > 10000 && amt <= 100000) fee = 50 + (amt - 10000) * 0.025
  else if (amt > 100000 && amt <= 200000) fee = 2300 + (amt - 100000) * 0.02
  else if (amt > 200000 && amt <= 500000) fee = 4300 + (amt - 200000) * 0.015
  else if (amt > 500000) fee = 8800 + (amt - 500000) * 0.01
  return Math.round(feeSimple.value ? fee / 2 : fee)
})

const interestCalc = computed(() => {
  const p = Math.max(0, Number(principal.value) || 0)
  const d = Math.max(0, Number(overdueDays.value) || 0)
  const r = Math.max(0, Number(annualRate.value) || 0)
  const interest = Math.round(p * (r / 100) * (d / 365))
  return { interest, total: p + interest }
})

function askWithResult() {
  let q = ''
  if (activeTab.value === 'n1') {
    q = `我离职前平均月薪 ${salary.value} 元、工作了 ${years.value} 年，按 ${nType.value} 算折合 ${n1Calc.value.mult} 个月工资（约 ${n1Calc.value.total.toLocaleString()} 元），如果公司不肯按这个标准赔，我该怎么维权？`
  } else if (activeTab.value === 'fee') {
    q = `我的纠纷涉案金额约 ${Number(feeAmount.value).toLocaleString()} 元，估算诉讼费约 ${feeCalc.value.toLocaleString()} 元，请问起诉立案需要准备哪些材料？胜诉后诉讼费是由对方承担吗？`
  } else {
    q = `借款本金 ${Number(principal.value).toLocaleString()} 元已逾期 ${overdueDays.value} 天，按年利率 ${annualRate.value}% 算逾期利息约 ${interestCalc.value.interest.toLocaleString()} 元，起诉时这笔利息法院会支持吗？`
  }
  emit('ask', q)
  emit('close')
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-50 bg-black/45 flex items-center justify-center p-3"
      @click.self="$emit('close')"
    >
      <div
        class="w-full max-w-md rounded-2xl border overflow-hidden"
        :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', boxShadow: 'var(--shadow-lg)' }"
      >
        <div class="px-4 py-3 border-b flex items-center justify-between" :style="{ borderColor: 'var(--border)' }">
          <div class="flex items-center gap-2 text-sm font-semibold" :style="{ color: 'var(--text)' }">
            <svg class="w-4 h-4" :style="{ color: 'var(--primary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M9 7h6m0 10v-3m-3 3h.01M9 17h.01M9 14h.01M12 14h.01M15 11h.01M12 11h.01M9 11h.01M7 21h10a2 2 0 002-2V5a2 2 0 00-2-2H7a2 2 0 00-2 2v14a2 2 0 002 2z" />
            </svg>
            <span>实用法律计算器</span>
          </div>
          <button @click="$emit('close')" class="p-1 rounded-md cursor-pointer border-none bg-transparent" :style="{ color: 'var(--text-muted)' }">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        <div class="p-4 space-y-3.5 text-xs">
          <div class="grid grid-cols-3 gap-1 p-1 rounded-xl border" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }">
            <button
              @click="activeTab = 'n1'"
              class="py-1.5 rounded-lg font-medium cursor-pointer transition-colors"
              :style="activeTab === 'n1' ? { backgroundColor: 'var(--primary)', color: '#fff' } : { color: 'var(--text-secondary)' }"
            >
              劳动补偿
            </button>
            <button
              @click="activeTab = 'fee'"
              class="py-1.5 rounded-lg font-medium cursor-pointer transition-colors"
              :style="activeTab === 'fee' ? { backgroundColor: 'var(--primary)', color: '#fff' } : { color: 'var(--text-secondary)' }"
            >
              民事诉讼费
            </button>
            <button
              @click="activeTab = 'interest'"
              class="py-1.5 rounded-lg font-medium cursor-pointer transition-colors"
              :style="activeTab === 'interest' ? { backgroundColor: 'var(--primary)', color: '#fff' } : { color: 'var(--text-secondary)' }"
            >
              逾期利息
            </button>
          </div>

          <!-- 劳动补偿金 -->
          <div v-if="activeTab === 'n1'" class="space-y-2.5">
            <div>
              <label class="block mb-1" :style="{ color: 'var(--text-secondary)' }">离职前12个月平均月薪（元）</label>
              <input v-model.number="salary" type="number" class="w-full px-3 py-2 rounded-lg border outline-none" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }" />
            </div>
            <div>
              <label class="block mb-1" :style="{ color: 'var(--text-secondary)' }">在本公司工作年限（年，如 2.6）</label>
              <input v-model.number="years" type="number" step="0.1" class="w-full px-3 py-2 rounded-lg border outline-none" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }" />
            </div>
            <div>
              <label class="block mb-1" :style="{ color: 'var(--text-secondary)' }">解除情形</label>
              <select v-model="nType" class="w-full px-3 py-2 rounded-lg border outline-none" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }">
                <option value="N">协商一致 / 合法裁员（N）</option>
                <option value="N1">未提前30天通知解除（N+1）</option>
                <option value="2N">公司违法辞退赔偿金（2N）</option>
              </select>
            </div>
            <div class="p-3 rounded-xl border space-y-1" :style="{ backgroundColor: 'rgba(30,58,110,0.06)', borderColor: 'var(--border)' }">
              <div :style="{ color: 'var(--text-secondary)' }">折算月数：<strong>{{ n1Calc.mult }} 个月</strong>（N = {{ n1Calc.n }}）</div>
              <div class="text-base font-bold" :style="{ color: 'var(--primary)' }">预计可主张：¥ {{ n1Calc.total.toLocaleString() }} 元</div>
              <div class="text-[11px]" :style="{ color: 'var(--text-muted)' }">依据《劳动合同法》第47条（满6个月按1年算，不满6个月按半个月算）</div>
            </div>
          </div>

          <!-- 民事诉讼费 -->
          <div v-else-if="activeTab === 'fee'" class="space-y-2.5">
            <div>
              <label class="block mb-1" :style="{ color: 'var(--text-secondary)' }">涉案标的金额（元，如欠款/索赔总额）</label>
              <input v-model.number="feeAmount" type="number" class="w-full px-3 py-2 rounded-lg border outline-none" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }" />
            </div>
            <label class="flex items-center gap-2 cursor-pointer" :style="{ color: 'var(--text)' }">
              <input v-model="feeSimple" type="checkbox" class="accent-[#1e3a6e]" />
              <span>适用简易程序 / 调解结案（诉讼费减半收取）</span>
            </label>
            <div class="p-3 rounded-xl border space-y-1" :style="{ backgroundColor: 'rgba(30,58,110,0.06)', borderColor: 'var(--border)' }">
              <div class="text-base font-bold" :style="{ color: 'var(--primary)' }">预估诉讼费：¥ {{ feeCalc.toLocaleString() }} 元</div>
              <div class="text-[11px]" :style="{ color: 'var(--text-muted)' }">依据《诉讼费用交纳办法》财产案件标准，胜诉后一般由败诉方承担</div>
            </div>
          </div>

          <!-- 逾期利息 -->
          <div v-else class="space-y-2.5">
            <div>
              <label class="block mb-1" :style="{ color: 'var(--text-secondary)' }">借款本金（元）</label>
              <input v-model.number="principal" type="number" class="w-full px-3 py-2 rounded-lg border outline-none" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }" />
            </div>
            <div class="grid grid-cols-2 gap-2.5">
              <div>
                <label class="block mb-1" :style="{ color: 'var(--text-secondary)' }">逾期天数（天）</label>
                <input v-model.number="overdueDays" type="number" class="w-full px-3 py-2 rounded-lg border outline-none" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }" />
              </div>
              <div>
                <label class="block mb-1" :style="{ color: 'var(--text-secondary)' }">年利率（%，LPR约3.1%）</label>
                <input v-model.number="annualRate" type="number" step="0.1" class="w-full px-3 py-2 rounded-lg border outline-none" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }" />
              </div>
            </div>
            <div class="p-3 rounded-xl border space-y-1" :style="{ backgroundColor: 'rgba(30,58,110,0.06)', borderColor: 'var(--border)' }">
              <div class="text-base font-bold" :style="{ color: 'var(--primary)' }">预估逾期利息：¥ {{ interestCalc.interest.toLocaleString() }} 元</div>
              <div class="text-[11px]" :style="{ color: 'var(--text-muted)' }">本息合计：¥ {{ interestCalc.total.toLocaleString() }} 元（受4倍LPR司法保护上限约束）</div>
            </div>
          </div>
        </div>

        <div class="px-4 py-3 border-t flex items-center justify-between text-xs" :style="{ borderColor: 'var(--border)' }">
          <span :style="{ color: 'var(--text-muted)' }">结果仅供参考</span>
          <button
            @click="askWithResult"
            class="px-4 py-1.5 rounded-lg font-medium text-white cursor-pointer"
            :style="{ backgroundColor: 'var(--primary)' }"
          >
            带着结果去问 AI
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
