<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import type { AdminEventInfo, TemplateConfig } from '@/types/api'
import { fromDatetimeLocalToIso, toDatetimeLocalValue } from '@/utils/format'
import { Save, Upload, RefreshCw } from 'lucide-vue-next'

const toast = useToastStore()
const loading = ref(true)
const savingBasic = ref(false)
const savingTemplate = ref(false)
const eventInfo = ref<AdminEventInfo | null>(null)
const previewStamp = ref(Date.now())
const selectedBgFile = ref<File | null>(null)

const basicForm = reactive({
  title: '',
  theme: '',
  venue: '',
  description: '',
  contact_info: '',
  starts_at_local: '',
  transfer_deadline_local: '',
  ticket_min: 1,
  ticket_max: 1500,
  ticket_width: 4,
  reason: '',
})

const tplForm = reactive<TemplateConfig>({
  layout_mode: 'poster_with_stub',
  canvas_width: 1080,
  canvas_height: 1620,
  poster_height: 604,
  ticket_no_x: 84,
  ticket_no_y: 1150,
  ticket_no_font_size: 84,
  ticket_no_color: '#C82814',
  qr_x: 676,
  qr_y: 1044,
  qr_size: 320,
  show_holder_info: true,
  holder_x: 84,
  holder_y: 1308,
  holder_font_size: 30,
  holder_color: '#4A352D',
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
  basicForm.ticket_min = data.ticket_min
  basicForm.ticket_max = data.ticket_max
  basicForm.ticket_width = data.ticket_width
  basicForm.reason = ''
  Object.assign(tplForm, data.template_config)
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

function onFileSelected(ev: Event) {
  const input = ev.target as HTMLInputElement
  selectedBgFile.value = input.files?.[0] ?? null
}

async function handleSaveTemplate() {
  savingTemplate.value = true
  try {
    const fd = new FormData()
    fd.append('template_config', JSON.stringify(tplForm))
    if (selectedBgFile.value) {
      fd.append('background', selectedBgFile.value)
    }
    const res = await apiRequest<AdminEventInfo>('/admin/template', {
      method: 'POST',
      scope: 'admin',
      body: fd,
    })
    selectedBgFile.value = null
    populateForms(res)
    toast.success('电子票背景与坐标配置已更新，实时预览已刷新')
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '更新票面配置失败')
  } finally {
    savingTemplate.value = false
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

      <!-- 第二部分：电子票背景上传、坐标配置与实时预览 -->
      <div class="grid gap-6 lg:grid-cols-12">
        <form
          class="rounded-xl border border-gala-border bg-[#FFFDF9] p-6 shadow-panel space-y-4 lg:col-span-7"
          @submit.prevent="handleSaveTemplate"
        >
          <h3 class="text-base font-bold text-gala-ink">2. 电子票背景图片与元素坐标配置</h3>

          <div class="grid gap-4 sm:grid-cols-2">
            <div>
              <label class="block text-xs font-medium text-gala-ink">票面布局模式</label>
              <select
                v-model="tplForm.layout_mode"
                class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 text-sm"
              >
                <option value="poster_with_stub">横版主视觉 + 底部入场券票根（推荐）</option>
                <option value="full_overlay">整张竖版背景图直接坐标叠加</option>
              </select>
            </div>

            <div>
              <label class="block text-xs font-medium text-gala-ink">更换主视觉/背景图（PNG/JPEG ≤10MB）</label>
              <label class="mt-1 flex min-h-[40px] cursor-pointer items-center gap-2 rounded-lg border border-dashed border-gala-border bg-white px-3 text-xs text-gala-inkMuted hover:border-gala-crimson">
                <Upload class="h-4 w-4 shrink-0 text-gala-crimson" />
                <span class="truncate">{{ selectedBgFile ? selectedBgFile.name : '点击选择新图片（留空保留当前主视觉）' }}</span>
                <input type="file" accept="image/png,image/jpeg" class="hidden" @change="onFileSelected" />
              </label>
            </div>
          </div>

          <div class="grid grid-cols-3 gap-3">
            <div>
              <label class="block text-xs text-gala-inkMuted">画布宽度 (px)</label>
              <input v-model.number="tplForm.canvas_width" type="number" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-2 font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs text-gala-inkMuted">画布高度 (px)</label>
              <input v-model.number="tplForm.canvas_height" type="number" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-2 font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs text-gala-inkMuted">顶部主视觉高度</label>
              <input v-model.number="tplForm.poster_height" type="number" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-2 font-mono text-xs" />
            </div>
          </div>

          <div class="grid grid-cols-4 gap-3 border-t border-gala-border/60 pt-3">
            <div>
              <label class="block text-xs text-gala-inkMuted">票号 X</label>
              <input v-model.number="tplForm.ticket_no_x" type="number" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-2 font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs text-gala-inkMuted">票号 Y</label>
              <input v-model.number="tplForm.ticket_no_y" type="number" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-2 font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs text-gala-inkMuted">票号字号</label>
              <input v-model.number="tplForm.ticket_no_font_size" type="number" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-2 font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs text-gala-inkMuted">票号颜色</label>
              <input v-model="tplForm.ticket_no_color" type="text" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-2 font-mono text-xs" />
            </div>
          </div>

          <div class="grid grid-cols-3 gap-3 border-t border-gala-border/60 pt-3">
            <div>
              <label class="block text-xs text-gala-inkMuted">二维码 X</label>
              <input v-model.number="tplForm.qr_x" type="number" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-2 font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs text-gala-inkMuted">二维码 Y</label>
              <input v-model.number="tplForm.qr_y" type="number" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-2 font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs text-gala-inkMuted">二维码边长 (px)</label>
              <input v-model.number="tplForm.qr_size" type="number" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-2 font-mono text-xs" />
            </div>
          </div>

          <div class="flex items-center justify-between border-t border-gala-border/60 pt-3">
            <label class="inline-flex items-center gap-2 text-xs text-gala-ink">
              <input v-model="tplForm.show_holder_info" type="checkbox" class="h-4 w-4 rounded text-gala-crimson" />
              <span>在票面展示脱敏持票人姓名与学号</span>
            </label>
            <button
              type="submit"
              :disabled="savingTemplate"
              class="inline-flex min-h-[42px] items-center gap-1.5 rounded-lg bg-gala-crimson px-5 text-xs font-semibold text-white hover:bg-gala-crimsonDark disabled:opacity-60"
            >
              <Save class="h-4 w-4" />
              <span>{{ savingTemplate ? '正在渲染更新…' : '保存票面模板并刷新预览' }}</span>
            </button>
          </div>
        </form>

        <!-- 右侧服务端真实合成预览 -->
        <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel lg:col-span-5">
          <div class="flex items-center justify-between pb-3">
            <div>
              <h3 class="text-sm font-bold text-gala-ink">服务端合成效果预览</h3>
              <p class="text-xs text-gala-inkMuted">模板版本 v{{ eventInfo.template_version }}（示例数据：张三,20230001）</p>
            </div>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-md border border-gala-border px-2.5 py-1 text-xs text-gala-inkMuted hover:text-gala-ink"
              @click="previewStamp = Date.now()"
            >
              <RefreshCw class="h-3 w-3" />
              <span>刷新</span>
            </button>
          </div>
          <div class="overflow-hidden rounded-xl border border-gala-border bg-gala-paper p-2">
            <img
              :src="`/api/v1/admin/template/preview?t=${previewStamp}`"
              alt="电子票模板合成预览"
              class="mx-auto max-h-[540px] w-auto rounded-lg shadow"
            />
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
