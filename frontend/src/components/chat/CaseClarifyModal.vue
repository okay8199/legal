<script setup>
import { ref, computed, watch } from 'vue'

const props = defineProps({
  open: { type: Boolean, default: false },
  initialType: { type: String, default: 'labor' },
})
const emit = defineEmits(['close', 'submit'])

const SCENARIO_TABS = [
  { id: 'labor', label: '职场欠薪/辞退' },
  { id: 'loan', label: '借钱不还' },
  { id: 'rent', label: '租房纠纷' },
  { id: 'family', label: '婚姻家事' },
  { id: 'consumer', label: '网购消费' },
  { id: 'traffic', label: '交通事故' },
  { id: 'other', label: '其他纠纷（通用）' },
]

const FORM_CONFIG = {
  labor: {
    issueLabel: '遇到的主要问题',
    issueType: 'select',
    issueOptions: ['公司拖欠工资', '被公司突然辞退', '公司逼我自己写辞职信', '未签劳动合同/未缴社保'],
    field2Label: '在公司工作时长',
    field2Placeholder: '例如：1年8个月',
    field2Default: '',
    field3Label: '涉及拖欠/争议金额（元，选填）',
    field3Placeholder: '例如：16000',
    field3Default: '',
    evidenceLabel: '手头已有的证据（可多选）',
    evidenceOptions: ['劳动合同', '工资银行流水', '考勤打卡记录', '微信聊天记录', '工牌/工作证'],
  },
  loan: {
    issueLabel: '借款情况',
    issueType: 'select',
    issueOptions: ['朋友/亲戚借钱到期不还', '对方拉黑失联', '只还了一部分余款拖欠'],
    field2Label: '借款金额（元）',
    field2Placeholder: '例如：30000',
    field2Default: '',
    field3Label: '大概借款时间（选填）',
    field3Placeholder: '例如：2024年6月',
    field3Default: '',
    evidenceLabel: '手头已有的证据（可多选）',
    evidenceOptions: ['纸质借条', '微信/支付宝转账凭证', '催款聊天记录', '知道对方身份证号'],
  },
  rent: {
    issueLabel: '租房纠纷类型',
    issueType: 'select',
    issueOptions: ['退租房东找借口扣押金', '房屋漏水/设施损坏房东不修', '中介欺诈或乱收费用', '房东中途违约涨租/赶人'],
    field2Label: '押金或争议金额（元）',
    field2Placeholder: '例如：3500',
    field2Default: '',
    field3Label: '租期/入住情况（选填）',
    field3Placeholder: '例如：已租满1年准备退租',
    field3Default: '',
    evidenceLabel: '手头已有的证据（可多选）',
    evidenceOptions: ['租房合同', '转账凭证', '入住/退房视频照片', '沟通聊天记录'],
  },
  family: {
    issueLabel: '婚姻家事问题',
    issueType: 'select',
    issueOptions: ['离婚财产分割', '孩子抚养权/抚养费', '彩礼退还纠纷', '怀疑对方转移婚内财产'],
    field2Label: '结婚或共同生活时长',
    field2Placeholder: '例如：3年',
    field2Default: '',
    field3Label: '是否有子女（选填）',
    field3Placeholder: '例如：有一个4岁孩子',
    field3Default: '',
    evidenceLabel: '核心关注点（可多选）',
    evidenceOptions: ['婚前/婚后房产', '存款与共同债务', '抚养费标准', '协议/诉讼离婚流程'],
  },
  consumer: {
    issueLabel: '消费维权类型',
    issueType: 'select',
    issueOptions: ['网购买到假货/三无产品', '健身房/教培机构跑路退费', '商家拒绝七天无理由退货', '宣传与实物严重不符'],
    field2Label: '消费金额（元）',
    field2Placeholder: '例如：2800',
    field2Default: '',
    field3Label: '购买渠道（选填）',
    field3Placeholder: '例如：某电商平台/线下门店',
    field3Default: '',
    evidenceLabel: '手头已有的证据（可多选）',
    evidenceOptions: ['订单/付款截图', '开箱视频/照片', '客服聊天记录', '宣传页面截图'],
  },
  traffic: {
    issueLabel: '交通事故情况',
    issueType: 'select',
    issueOptions: ['对方全责怎么算各项赔偿', '对方不肯垫付医药费', '对交警责任认定不服', '轻微刮蹭协商理赔'],
    field2Label: '已产生医药费/车损（元）',
    field2Placeholder: '例如：8500',
    field2Default: '',
    field3Label: '伤情或责任划分（选填）',
    field3Placeholder: '例如：对方全责，轻微骨折',
    field3Default: '',
    evidenceLabel: '已有材料（可多选）',
    evidenceOptions: ['交通事故认定书', '医院病历与发票', '误工证明/工资流水', '对方交强险信息'],
  },
  other: {
    issueLabel: '一句话说明发生了什么纠纷',
    issueType: 'text',
    issuePlaceholder: '例如：邻居家装修把我家天花板震裂漏水 / 合伙开店退股扯皮',
    field2Label: '大概发生时间与涉及金额',
    field2Placeholder: '例如：上个月发生，维修费约 6000 元',
    field2Default: '',
    field3Label: '您最想达成的结果（选填）',
    field3Placeholder: '例如：要求对方赔偿维修费并修复',
    field3Default: '',
    evidenceLabel: '手头已有的证据（可多选）',
    evidenceOptions: ['现场照片/视频', '微信/短信聊天记录', '转账/发票凭证', '物业/居委/警方记录'],
  },
}

const activeType = ref('labor')
const issueValue = ref('')
const field2 = ref('')
const field3 = ref('')
const checkedEvidences = ref([])

const currentConfig = computed(() => FORM_CONFIG[activeType.value] || FORM_CONFIG.labor)

function resetFieldsFor(type) {
  const cfg = FORM_CONFIG[type] || FORM_CONFIG.labor
  activeType.value = type
  issueValue.value = cfg.issueType === 'select' ? cfg.issueOptions[0] : ''
  field2.value = cfg.field2Default || ''
  field3.value = cfg.field3Default || ''
  checkedEvidences.value = cfg.evidenceOptions.slice(0, 2)
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      resetFieldsFor(props.initialType || 'labor')
    }
  }
)

function toggleEvidence(item) {
  if (checkedEvidences.value.includes(item)) {
    checkedEvidences.value = checkedEvidences.value.filter((x) => x !== item)
  } else {
    checkedEvidences.value = [...checkedEvidences.value, item]
  }
}

const generatedPrompt = computed(() => {
  const ev = checkedEvidences.value.length ? checkedEvidences.value.join('、') : '暂无书面证据'
  const f2 = field2.value.trim()
  const f3 = field3.value.trim()
  const issue = issueValue.value.trim() || '法律纠纷'

  if (activeType.value === 'labor') {
    return `我遇到【${issue}】问题${f2 ? `，已在公司工作 ${f2}` : ''}${f3 ? `，涉及金额约 ${f3} 元` : ''}。目前手头有：${ev}。请问我该如何维权？能主张哪些工资或经济补偿？`
  }
  if (activeType.value === 'loan') {
    return `我遇到【${issue}】问题${f2 ? `，借款金额约 ${f2} 元` : ''}${f3 ? `，借款时间 ${f3}` : ''}。目前手头有：${ev}。请问怎么合法把钱要回来？`
  }
  if (activeType.value === 'rent') {
    return `我遇到租房纠纷【${issue}】${f2 ? `，涉及押金/金额约 ${f2} 元` : ''}${f3 ? `，情况为：${f3}` : ''}。目前保留了：${ev}。请问下一步怎么维权最有效？`
  }
  if (activeType.value === 'family') {
    return `我想咨询【${issue}】问题${f2 ? `，时长约 ${f2}` : ''}${f3 ? `，子女情况：${f3}` : ''}。重点想了解：${ev}。请问法律上一般怎么处理？`
  }
  if (activeType.value === 'consumer') {
    return `我遇到消费维权【${issue}】${f2 ? `，消费金额约 ${f2} 元` : ''}${f3 ? `，购买渠道：${f3}` : ''}。已保存证据：${ev}。请问能否退赔？去哪里投诉最管用？`
  }
  if (activeType.value === 'traffic') {
    return `我遇到交通事故【${issue}】${f2 ? `，已产生损失约 ${f2} 元` : ''}${f3 ? `，基本情况：${f3}` : ''}。已有材料：${ev}。请问如何主张全额赔偿？`
  }
  return `我遇到一起纠纷：【${issue}】${f2 ? `，时间与金额：${f2}` : ''}${f3 ? `，希望达成：${f3}` : ''}。目前手头证据有：${ev}。请问法律上如何定责？我下一步该怎么维权？`
})

function handleSubmit() {
  emit('submit', generatedPrompt.value)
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
        class="w-full max-w-lg rounded-2xl border overflow-hidden flex flex-col max-h-[90vh]"
        :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', boxShadow: 'var(--shadow-lg)' }"
      >
        <div class="px-4 py-3 border-b flex items-center justify-between" :style="{ borderColor: 'var(--border)' }">
          <div class="flex items-center gap-2 text-sm font-semibold" :style="{ color: 'var(--text)' }">
            <svg class="w-4 h-4" :style="{ color: 'var(--primary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" />
            </svg>
            <span>帮我理清案情</span>
          </div>
          <button @click="$emit('close')" class="p-1 rounded-md cursor-pointer border-none bg-transparent" :style="{ color: 'var(--text-muted)' }">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        <div class="p-4 space-y-3.5 overflow-y-auto text-xs">
          <!-- 场景 Tab -->
          <div class="flex gap-1.5 overflow-x-auto pb-1">
            <button
              v-for="tab in SCENARIO_TABS"
              :key="tab.id"
              @click="resetFieldsFor(tab.id)"
              class="px-3 py-1 rounded-full text-xs font-medium whitespace-nowrap border cursor-pointer transition-colors"
              :style="activeType === tab.id
                ? { backgroundColor: 'var(--primary)', borderColor: 'var(--primary)', color: '#fff' }
                : { backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
            >
              {{ tab.label }}
            </button>
          </div>

          <!-- 字段 1 -->
          <div>
            <label class="block mb-1 font-medium" :style="{ color: 'var(--text-secondary)' }">{{ currentConfig.issueLabel }}</label>
            <select
              v-if="currentConfig.issueType === 'select'"
              v-model="issueValue"
              class="w-full px-3 py-2 rounded-lg border text-xs outline-none"
              :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }"
            >
              <option v-for="opt in currentConfig.issueOptions" :key="opt" :value="opt">{{ opt }}</option>
            </select>
            <input
              v-else
              v-model="issueValue"
              type="text"
              :placeholder="currentConfig.issuePlaceholder"
              class="w-full px-3 py-2 rounded-lg border text-xs outline-none"
              :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <!-- 字段 2 & 3 -->
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <div>
              <label class="block mb-1 font-medium" :style="{ color: 'var(--text-secondary)' }">{{ currentConfig.field2Label }}</label>
              <input
                v-model="field2"
                type="text"
                :placeholder="currentConfig.field2Placeholder"
                class="w-full px-3 py-2 rounded-lg border text-xs outline-none"
                :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }"
              />
            </div>
            <div>
              <label class="block mb-1 font-medium" :style="{ color: 'var(--text-secondary)' }">{{ currentConfig.field3Label }}</label>
              <input
                v-model="field3"
                type="text"
                :placeholder="currentConfig.field3Placeholder"
                class="w-full px-3 py-2 rounded-lg border text-xs outline-none"
                :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }"
              />
            </div>
          </div>

          <!-- 证据多选 -->
          <div>
            <label class="block mb-1.5 font-medium" :style="{ color: 'var(--text-secondary)' }">{{ currentConfig.evidenceLabel }}</label>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="ev in currentConfig.evidenceOptions"
                :key="ev"
                type="button"
                @click="toggleEvidence(ev)"
                class="px-2.5 py-1 rounded-lg border text-xs cursor-pointer transition-colors"
                :style="checkedEvidences.includes(ev)
                  ? { backgroundColor: 'rgba(30,58,110,0.1)', borderColor: 'var(--primary)', color: 'var(--primary)', fontWeight: 500 }
                  : { backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
              >
                {{ ev }}
              </button>
            </div>
          </div>

          <!-- 预览 -->
          <div class="p-3 rounded-xl border space-y-1" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }">
            <div class="text-[11px] font-medium" :style="{ color: 'var(--text-muted)' }">自动生成的提问预览</div>
            <div class="text-xs leading-relaxed" :style="{ color: 'var(--text)' }">{{ generatedPrompt }}</div>
          </div>
        </div>

        <div class="px-4 py-3 border-t flex justify-end gap-2" :style="{ borderColor: 'var(--border)' }">
          <button
            @click="$emit('close')"
            class="px-3.5 py-1.5 rounded-lg border text-xs cursor-pointer"
            :style="{ borderColor: 'var(--border)', color: 'var(--text-secondary)', backgroundColor: 'transparent' }"
          >
            取消
          </button>
          <button
            @click="handleSubmit"
            class="px-4 py-1.5 rounded-lg text-xs font-medium text-white cursor-pointer"
            :style="{ backgroundColor: 'var(--primary)' }"
          >
            一键发送咨询
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
