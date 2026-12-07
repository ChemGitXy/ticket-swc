<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import type { AdminEventInfo } from '@/types/api'
import { fromDatetimeLocalToIso, toDatetimeLocalValue } from '@/utils/format'
import { Save, Palette, ArrowRight } from 'lucide-vue-next'

const toast = useToastStore()
const loading = ref(true)
const savingBasic = ref(false)
const eventInfo = ref<AdminEventInfo | null>(null)
const previewStamp = ref(Date.now())

const basicForm = reactive({
  title: '',
  theme: '',
  venue: '',
  description: '',
  contact_info: '',
  starts_at_local: '',
  transfer_deadline_local: '',
  qr_display_mode: 'after_transfer_deadline' as 'after_transfer_deadline' | 'always' | 'hidden',
  ticket_min: 1,
  ticket_max: 1500,
  ticket_width: 4,
  checkin_enabled: false,
  checkin_passcode: '',
  reason: '',
})

function populateForms(data: AdminEventInfo) {
  eventInfo.value = data
  basicForm.title = data.title
  basicForm.theme = data.theme
  basicForm.venue = data.venue
  basicForm.description = data.description
  basicForm.contact_info = data.contact_info
  basicForm.starts_at_local = toDatetimeLocalValue(data.starts_at)
  basicForm.transfer_deadline_local = toDatetimeLocalValue(data.transfer_deadline)
  basicForm.qr_display_mode = data.qr_display_mode || 'after_transfer_deadline'
  basicForm.ticket_min = data.ticket_min
  basicForm.ticket_max = data.ticket_max
  basicForm.ticket_width = data.ticket_width
  basicForm.checkin_enabled = Boolean(data.checkin_enabled)
  basicForm.checkin_passcode = ''
  basicForm.reason = ''
  previewStamp.value = Date.now()
}

async function loadEvent() {
  loading.value = true
  try {
    const res = await apiRequest<AdminEventInfo>('/admin/event', { scope: 'admin' })
    populateForms(res)
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '读取活动配置失败')
  } finally {
    loading.value = false
  }
}

async function handleSaveBasic() {
  savingBasic.value = true
  try {
    const payload: Record<string, unknown> = {
      title: basicForm.title,
      theme: basicForm.theme,
      venue: basicForm.venue,
      description: basicForm.description,
      contact_info: basicForm.contact_info,
      starts_at: fromDatetimeLocalToIso(basicForm.starts_at_local),
      transfer_deadline: fromDatetimeLocalToIso(basicForm.transfer_deadline_local),
      qr_display_mode: basicForm.qr_display_mode,
      checkin_enabled: basicForm.checkin_enabled,
      checkin_passcode: basicForm.checkin_passcode.trim() || undefined,
      reason: basicForm.reason || undefined,
    }
    if (!eventInfo.value?.range_locked) {
      payload.ticket_min = Number(basicForm.ticket_min)
      payload.ticket_max = Number(basicForm.ticket_max)
      payload.ticket_width = Number(basicForm.ticket_width)
    }
    const res = await apiRequest<AdminEventInfo>('/admin/event', {
      method: 'PATCH',
      scope: 'admin',
      body: payload,
    })
    populateForms(res)
    toast.success('晚会基础信息、票号范围与截止时间已保存')
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '保存失败')
  } finally {
    savingBasic.value = false
  }
}

onMounted(loadEvent)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h2 class="text-2xl font-bold tracking-tight text-gala-ink">晚会基础信息与电子票模板配置</h2>
      <p class="mt-1 text-sm text-gala-inkMuted">
        配置晚会名称、主题、时间地点、票号池区间、全局转票截止时间，以及电子票背景图与二维码叠加位置。
      </p>
    </div>

    <div v-if="loading" class="h-72 animate-pulse rounded-xl border border-gala-border bg-[#FFFDF9]" />

    <template v-else-if="eventInfo">
      <!-- 第一部分：活动信息、票号范围与截止时间 -->
      <form
        class="rounded-xl border border-gala-border bg-[#FFFDF9] p-6 shadow-panel space-y-5"
        @submit.prevent="handleSaveBasic"
      >
        <h3 class="text-base font-bold text-gala-ink">1. 晚会基础信息与转票截止设置</h3>

        <div class="grid gap-4 sm:grid-cols-2">
          <div>
            <label class="block text-xs font-medium text-gala-ink">晚会正式名称</label>
            <input
              v-model="basicForm.title"
              type="text"
              required
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 text-sm"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">晚会主题</label>
            <input
              v-model="basicForm.theme"
              type="text"
              required
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 text-sm"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">举办场地</label>
            <input
              v-model="basicForm.venue"
              type="text"
              required
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 text-sm"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">晚会开始时间（北京时间）</label>
            <input
              v-model="basicForm.starts_at_local"
              type="datetime-local"
              required
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-sm"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">全局转票截止时间（北京时间）</label>
            <input
              v-model="basicForm.transfer_deadline_local"
              type="datetime-local"
              required
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-sm"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">检票二维码开放策略</label>
            <select
              v-model="basicForm.qr_display_mode"
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 text-sm"
            >
              <option value="after_transfer_deadline">转票截止后自动开放（推荐 · 防转票前旧码截图）</option>
              <option value="always">立即向持票学生开放二维码</option>
              <option value="hidden">暂不开放二维码（手动锁定）</option>
            </select>
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">调整截止时间备注原因（记入审计日志）</label>
            <input
              v-model="basicForm.reason"
              type="text"
              placeholder="如：按晚会组委会通知统一设定截止时间"
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 text-sm"
            />
          </div>
        </div>

        <div class="grid gap-4 border-t border-gala-border/60 pt-4 sm:grid-cols-3">
          <div>
            <label class="block text-xs font-medium text-gala-ink">
              起始票号
              <span v-if="eventInfo.range_locked" class="text-gala-crimson">（已发票锁定）</span>
            </label>
            <input
              v-model.number="basicForm.ticket_min"
              type="number"
              min="1"
              :disabled="eventInfo.range_locked"
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-sm disabled:bg-stone-100 disabled:text-stone-500"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">结束票号</label>
            <input
              v-model.number="basicForm.ticket_max"
              type="number"
              min="1"
              :disabled="eventInfo.range_locked"
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-sm disabled:bg-stone-100 disabled:text-stone-500"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">票号显示位数（前导零填充）</label>
            <input
              v-model.number="basicForm.ticket_width"
              type="number"
              min="1"
              max="12"
              :disabled="eventInfo.range_locked"
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-sm disabled:bg-stone-100 disabled:text-stone-500"
            />
          </div>
        </div>

        <div class="grid gap-4 sm:grid-cols-2">
          <div>
            <label class="block text-xs font-medium text-gala-ink">入场须知与活动说明</label>
            <textarea
              v-model="basicForm.description"
              rows="3"
              class="mt-1 block w-full rounded-lg border border-gala-border bg-white p-3 text-sm"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">管理员联系信息（展示于登录页帮助区）</label>
            <textarea
              v-model="basicForm.contact_info"
              rows="3"
              class="mt-1 block w-full rounded-lg border border-gala-border bg-white p-3 text-sm"
            />
          </div>
        </div>

        <!-- 现场在线检票开关与志愿者检票口令 -->
        <div class="rounded-xl border border-gala-border/80 bg-gala-paper/50 p-4 space-y-3">
          <div>
            <h4 class="text-sm font-bold text-gala-ink">现场在线检票开关与志愿者检票口令</h4>
            <p class="mt-0.5 text-xs text-gala-inkMuted">
              开启并设置口令后，现场志愿者可访问独立检票台（/checkin）输入口令和入口名扫码检票；重置口令或关闭开关会立即让旧口令失效。
            </p>
          </div>

          <div class="grid gap-4 sm:grid-cols-2">
            <label class="flex items-center gap-2.5 rounded-lg border border-gala-border bg-white px-3.5 py-2.5 text-xs font-semibold text-gala-ink">
              <input
                v-model="basicForm.checkin_enabled"
                type="checkbox"
                class="h-4 w-4 rounded text-gala-crimson"
              />
              <span>开启现场在线检票（允许扫码核验入场）</span>
            </label>
            <div>
              <input
                v-model="basicForm.checkin_passcode"
                type="text"
                maxlength="64"
                :placeholder="
                  eventInfo.checkin_passcode_configured
                    ? '已设置口令；留空保持不变，填写 4 位以上新口令即覆盖重置'
                    : '请设置 4 位以上志愿者检票口令（如 SwcCheckin2027）'
                "
                class="block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-xs"
              />
            </div>
          </div>
        </div>

        <div class="flex justify-end">
          <button
            type="submit"
            :disabled="savingBasic"
            class="inline-flex min-h-[42px] items-center gap-1.5 rounded-lg bg-gala-crimson px-5 text-xs font-semibold text-white hover:bg-gala-crimsonDark disabled:opacity-60"
          >
            <Save class="h-4 w-4" />
            <span>{{ savingBasic ? '保存中…' : '保存基础与号段配置' }}</span>
          </button>
        </div>
      </form>

      <!-- 票面视觉与排版精细设计快捷跳转卡片 -->
      <section class="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-gala-border bg-[#FFFDF9] p-6 shadow-panel">
        <div class="flex items-start gap-3.5">
          <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gala-crimson/10 text-gala-crimson">
            <Palette class="h-5 w-5" />
          </div>
          <div>
            <h3 class="text-base font-bold text-gala-ink">需要微调票面里的文字内容、字号、间距或二维码排版？</h3>
            <p class="mt-1 text-xs leading-relaxed text-gala-inkMuted">
              当前模板版本 v{{ eventInfo.template_version }}。前往独立的「票面视觉设计」页面即可自由调整每一处文字、字号、行距、撕票虚线高度及底图，并实时查看高清预览。
            </p>
          </div>
        </div>
        <RouterLink
          to="/admin/ticket-design"
          class="inline-flex min-h-[42px] items-center gap-1.5 rounded-lg bg-gala-crimson px-5 text-xs font-semibold text-white hover:bg-gala-crimsonDark"
        >
          <span>打开票面视觉设计页</span>
          <ArrowRight class="h-4 w-4" />
        </RouterLink>
      </section>
    </template>
  </div>
</template>
