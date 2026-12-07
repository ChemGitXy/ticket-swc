<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useAdminAuthStore } from '@/stores/adminAuth'
import { useToastStore } from '@/stores/toast'
import type { AdminEventInfo, TemplateConfig } from '@/types/api'
import {
  Save,
  RotateCcw,
  Upload,
  Download,
  RefreshCw,
  Maximize2,
  X,
} from 'lucide-vue-next'

const DEFAULT_TEMPLATE: TemplateConfig = {
  qr_display_mode: 'after_transfer_deadline',
  layout_mode: 'poster_with_stub',
  canvas_width: 1080,
  canvas_height: 1620,
  poster_height: 604,
  paper_bg_color: '#FAF3E6',
  show_outer_frame: true,
  frame_margin: 28,
  frame_color: '#DEC398',

  info_x: 76,
  info_y_offset: 56,

  show_badge: true,
  badge_text: '晚会电子入场券',
  badge_bg_color: '#C82814',
  badge_text_color: '#FFF8EE',
  badge_font_size: 22,
  badge_bottom_gap: 60,

  title_override: '',
  title_font_size: 40,
  title_color: '#261714',
  title_line_gap: 10,

  show_theme_line: true,
  theme_prefix: '主题｜',
  theme_override: '',
  theme_font_size: 28,
  theme_color: '#B53218',
  theme_bottom_gap: 52,

  show_starts_at: true,
  starts_prefix: '时间｜',
  starts_override: '',
  show_venue: true,
  venue_prefix: '地点｜',
  venue_override: '',
  meta_font_size: 25,
  meta_color: '#5C463C',
  meta_line_gap: 40,

  show_perforation: true,
  perforation_y: 988,
  perforation_color: '#D5B88B',

  show_ticket_label: true,
  ticket_label_text: '票号 / 现场抽奖号码',
  ticket_label_font_size: 24,
  ticket_label_color: '#8A6552',
  ticket_label_offset_y: 44,

  ticket_no_prefix: 'NO.',
  ticket_no_x: 84,
  ticket_no_y: 1150,
  ticket_no_font_size: 84,
  ticket_no_color: '#C82814',

  show_holder_info: true,
  holder_prefix: '持票人：',
  holder_x: 84,
  holder_y: 1308,
  holder_font_size: 30,
  holder_color: '#4A352D',

  show_security_tip: true,
  security_tip_text: '凭此二维码核验入场 · 含个人信息请勿公开传播',
  security_tip_font_size: 22,
  security_tip_color: '#8C7265',
  security_tip_gap: 18,

  qr_x: 676,
  qr_y: 1044,
  qr_size: 320,
  qr_pad: 12,
  show_qr_caption: true,
  qr_caption_text: '检票扫码区',
  qr_caption_font_size: 22,
  qr_caption_color: '#6E564C',
}

const adminStore = useAdminAuthStore()
const toast = useToastStore()

const loading = ref(true)
const saving = ref(false)
const renderingPreview = ref(false)
const previewError = ref('')
const eventInfo = ref<AdminEventInfo | null>(null)
const activeTab = ref<'canvas' | 'upper' | 'stub' | 'qr'>('upper')

const tplForm = reactive<TemplateConfig>({ ...DEFAULT_TEMPLATE })
const selectedBgFile = ref<File | null>(null)

const sampleData = reactive({
  sample_name: '张三',
  sample_student_id: '20230001',
  sample_ticket_no: '0086',
})

const previewBlobUrl = ref<string>('')
const showLargeModal = ref(false)
let debounceTimer: ReturnType<typeof setTimeout> | null = null

function revokeCurrentBlob() {
  if (previewBlobUrl.value.startsWith('blob:')) {
    URL.revokeObjectURL(previewBlobUrl.value)
  }
}

async function renderDraftPreview() {
  if (loading.value) return
  renderingPreview.value = true
  previewError.value = ''
  try {
    const resp = await fetch('/api/v1/admin/template/preview-render', {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        ...(adminStore.csrfToken ? { 'X-CSRF-Token': adminStore.csrfToken } : {}),
      },
      body: JSON.stringify({
        template_config: tplForm,
        sample_name: sampleData.sample_name || '张三',
        sample_student_id: sampleData.sample_student_id || '20230001',
        sample_ticket_no: sampleData.sample_ticket_no || '0086',
      }),
    })
    if (!resp.ok) {
      let msg = '预览参数超出范围，请检查坐标是否在画布宽高之内'
      try {
        const j = await resp.json()
        if (j?.field_errors?.length) {
          msg = j.field_errors.map((e: { message: string }) => e.message).join('；')
        } else if (j?.message) {
          msg = j.message
        }
      } catch {
        // ignore
      }
      previewError.value = msg
      return
    }
    const blob = await resp.blob()
    revokeCurrentBlob()
    previewBlobUrl.value = URL.createObjectURL(blob)
  } catch {
    previewError.value = '实时预览请求失败，请检查网络连接'
  } finally {
    renderingPreview.value = false
  }
}

function schedulePreview() {
  if (loading.value) return
  if (debounceTimer) clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => {
    renderDraftPreview()
  }, 260)
}

watch(tplForm, schedulePreview, { deep: true })
watch(sampleData, schedulePreview, { deep: true })

async function loadInitialConfig() {
  loading.value = true
  try {
    const res = await apiRequest<AdminEventInfo>('/admin/event', { scope: 'admin' })
    eventInfo.value = res
    Object.assign(tplForm, DEFAULT_TEMPLATE, res.template_config)
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '加载票面配置失败')
  } finally {
    loading.value = false
  }
  await renderDraftPreview()
}

function handleBgFileSelect(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  selectedBgFile.value = file
  if (file) {
    toast.info(`已选择新底图「${file.name}」，点击右上角保存后将正式替换主视觉并刷新预览`)
  }
}

function handleResetDefault() {
  Object.assign(tplForm, DEFAULT_TEMPLATE)
  selectedBgFile.value = null
  toast.info('已恢复默认票面参数（尚未保存，确认满意后请点击保存）')
}

function downloadPreviewPng() {
  if (!previewBlobUrl.value) return
  const link = document.createElement('a')
  link.href = previewBlobUrl.value
  link.download = `票面设计预览_${sampleData.sample_ticket_no || '0086'}.png`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
}

async function handleSaveAndApply() {
  saving.value = true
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
    eventInfo.value = res
    selectedBgFile.value = null
    Object.assign(tplForm, DEFAULT_TEMPLATE, res.template_config)
    await renderDraftPreview()
    toast.success(`票面设计已保存生效（模板版本 v${res.template_version}），全站电子票已同步更新`)
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '保存票面设计失败')
  } finally {
    saving.value = false
  }
}

onMounted(loadInitialConfig)
onBeforeUnmount(() => {
  if (debounceTimer) clearTimeout(debounceTimer)
  revokeCurrentBlob()
})
</script>

<template>
  <div class="space-y-6">
    <!-- 顶部标题与全局操作栏 -->
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold tracking-tight text-gala-ink">电子票票面视觉与排版设计</h2>
        <p class="mt-1 text-sm text-gala-inkMuted">
          自由微调票面每一行文字、字号、颜色、行距与二维码坐标；右侧实时生成真实高清预览，点击保存前不会影响学生已领票面。
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-gala-border bg-[#FFFDF9] px-3.5 text-xs font-semibold text-gala-ink hover:bg-gala-paperWarm"
          @click="handleResetDefault"
        >
          <RotateCcw class="h-3.5 w-3.5" />
          <span>恢复默认排版</span>
        </button>

        <button
          type="button"
          :disabled="!previewBlobUrl"
          class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-gala-border bg-[#FFFDF9] px-3.5 text-xs font-semibold text-gala-ink hover:bg-gala-paperWarm disabled:opacity-50"
          @click="downloadPreviewPng"
        >
          <Download class="h-3.5 w-3.5" />
          <span>下载预览图</span>
        </button>

        <button
          type="button"
          :disabled="saving"
          class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg bg-gala-crimson px-5 text-xs font-semibold text-white hover:bg-gala-crimsonDark disabled:opacity-60"
          @click="handleSaveAndApply"
        >
          <Save class="h-4 w-4" />
          <span>{{ saving ? '正在保存应用…' : '保存并应用到全站票面' }}</span>
        </button>
      </div>
    </div>

    <div v-if="loading" class="h-96 animate-pulse rounded-xl border border-gala-border bg-[#FFFDF9]" />

    <div v-else class="grid items-start gap-6 lg:grid-cols-12">
      <!-- 左侧分栏参数精调面板 -->
      <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel space-y-5 lg:col-span-7">
        <!-- 四大区块切换标签 -->
        <div class="grid grid-cols-2 gap-1.5 rounded-xl bg-gala-paper p-1.5 sm:grid-cols-4">
          <button
            type="button"
            class="min-h-[38px] rounded-lg px-2 text-xs font-semibold transition"
            :class="activeTab === 'upper' ? 'bg-gala-crimson text-white' : 'text-gala-inkMuted hover:text-gala-ink'"
            @click="activeTab = 'upper'"
          >
            1. 活动文案与行距
          </button>
          <button
            type="button"
            class="min-h-[38px] rounded-lg px-2 text-xs font-semibold transition"
            :class="activeTab === 'stub' ? 'bg-gala-crimson text-white' : 'text-gala-inkMuted hover:text-gala-ink'"
            @click="activeTab = 'stub'"
          >
            2. 撕票线与票号区
          </button>
          <button
            type="button"
            class="min-h-[38px] rounded-lg px-2 text-xs font-semibold transition"
            :class="activeTab === 'qr' ? 'bg-gala-crimson text-white' : 'text-gala-inkMuted hover:text-gala-ink'"
            @click="activeTab = 'qr'"
          >
            3. 持票人与二维码
          </button>
          <button
            type="button"
            class="min-h-[38px] rounded-lg px-2 text-xs font-semibold transition"
            :class="activeTab === 'canvas' ? 'bg-gala-crimson text-white' : 'text-gala-inkMuted hover:text-gala-ink'"
            @click="activeTab = 'canvas'"
          >
            4. 画布与主视觉底图
          </button>
        </div>

        <!-- Tab 1：活动文案与行距 -->
        <div v-show="activeTab === 'upper'" class="space-y-5">
          <div class="grid gap-3 sm:grid-cols-2">
            <div>
              <label class="block text-xs font-medium text-gala-ink">上半区文字左缩进 X (px)</label>
              <input v-model.number="tplForm.info_x" type="number" min="16" max="600" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-3 py-2 font-mono text-xs" />
            </div>
            <div>
              <label class="block text-xs font-medium text-gala-ink">距主视觉底部上边距 (px)</label>
              <input v-model.number="tplForm.info_y_offset" type="number" min="12" max="500" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-3 py-2 font-mono text-xs" />
            </div>
          </div>

          <!-- 顶部红底徽标 -->
          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <div class="flex items-center justify-between">
              <span class="text-xs font-bold text-gala-ink">顶部角标徽章</span>
              <label class="inline-flex items-center gap-1.5 text-xs">
                <input v-model="tplForm.show_badge" type="checkbox" class="h-4 w-4 rounded text-gala-crimson" />
                <span>显示角标</span>
              </label>
            </div>
            <div v-if="tplForm.show_badge" class="grid gap-3 sm:grid-cols-4">
              <div class="sm:col-span-2">
                <label class="block text-xs text-gala-inkMuted">角标文字</label>
                <input v-model="tplForm.badge_text" type="text" maxlength="32" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-3 py-1.5 text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">字号 (px)</label>
                <input v-model.number="tplForm.badge_font_size" type="number" min="14" max="60" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">下方间距 (px)</label>
                <input v-model.number="tplForm.badge_bottom_gap" type="number" min="24" max="200" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div class="sm:col-span-2">
                <label class="block text-xs text-gala-inkMuted">角标底色</label>
                <div class="mt-1 flex items-center gap-2">
                  <input v-model="tplForm.badge_bg_color" type="color" class="h-8 w-10 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                  <input v-model="tplForm.badge_bg_color" type="text" class="flex-1 rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
                </div>
              </div>
              <div class="sm:col-span-2">
                <label class="block text-xs text-gala-inkMuted">角标文字颜色</label>
                <div class="mt-1 flex items-center gap-2">
                  <input v-model="tplForm.badge_text_color" type="color" class="h-8 w-10 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                  <input v-model="tplForm.badge_text_color" type="text" class="flex-1 rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
                </div>
              </div>
            </div>
          </div>

          <!-- 晚会主标题 -->
          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <span class="text-xs font-bold text-gala-ink">票面主标题</span>
            <div>
              <label class="block text-xs text-gala-inkMuted">
                票面标题覆盖文案（留空则自动使用晚会名称：{{ eventInfo?.title }}）
              </label>
              <input
                v-model="tplForm.title_override"
                type="text"
                placeholder="留空默认跟随晚会名称，也可单独定制票面主标题"
                class="mt-1 w-full rounded-lg border border-gala-border bg-white px-3 py-1.5 text-xs"
              />
            </div>
            <div class="grid grid-cols-3 gap-3">
              <div>
                <label class="block text-xs text-gala-inkMuted">标题字号 (px)</label>
                <input v-model.number="tplForm.title_font_size" type="number" min="20" max="96" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">折行间距 (px)</label>
                <input v-model.number="tplForm.title_line_gap" type="number" min="2" max="60" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">标题颜色</label>
                <div class="mt-1 flex items-center gap-1.5">
                  <input v-model="tplForm.title_color" type="color" class="h-8 w-9 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                  <input v-model="tplForm.title_color" type="text" class="w-full rounded-lg border border-gala-border bg-white px-2 py-1.5 font-mono text-xs" />
                </div>
              </div>
            </div>
          </div>

          <!-- 主题副标题行 -->
          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <div class="flex items-center justify-between">
              <span class="text-xs font-bold text-gala-ink">晚会主题行</span>
              <label class="inline-flex items-center gap-1.5 text-xs">
                <input v-model="tplForm.show_theme_line" type="checkbox" class="h-4 w-4 rounded text-gala-crimson" />
                <span>显示主题行</span>
              </label>
            </div>
            <div v-if="tplForm.show_theme_line" class="space-y-3">
              <div class="grid gap-3 sm:grid-cols-3">
                <div>
                  <label class="block text-xs text-gala-inkMuted">前缀</label>
                  <input v-model="tplForm.theme_prefix" type="text" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 text-xs" />
                </div>
                <div class="sm:col-span-2">
                  <label class="block text-xs text-gala-inkMuted">整行自定义覆盖（留空显示“前缀 + {{ eventInfo?.theme }}”）</label>
                  <input v-model="tplForm.theme_override" type="text" placeholder="留空自动拼接" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 text-xs" />
                </div>
              </div>
              <div class="grid grid-cols-3 gap-3">
                <div>
                  <label class="block text-xs text-gala-inkMuted">字号 (px)</label>
                  <input v-model.number="tplForm.theme_font_size" type="number" min="16" max="72" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
                </div>
                <div>
                  <label class="block text-xs text-gala-inkMuted">下方间距 (px)</label>
                  <input v-model.number="tplForm.theme_bottom_gap" type="number" min="20" max="180" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
                </div>
                <div>
                  <label class="block text-xs text-gala-inkMuted">颜色</label>
                  <div class="mt-1 flex items-center gap-1.5">
                    <input v-model="tplForm.theme_color" type="color" class="h-8 w-9 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                    <input v-model="tplForm.theme_color" type="text" class="w-full rounded-lg border border-gala-border bg-white px-2 py-1.5 font-mono text-xs" />
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- 时间与地点行 -->
          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="text-xs font-bold text-gala-ink">时间与地点信息行</span>
              <div class="flex items-center gap-4 text-xs">
                <label class="inline-flex items-center gap-1.5">
                  <input v-model="tplForm.show_starts_at" type="checkbox" class="h-4 w-4 rounded text-gala-crimson" />
                  <span>显示时间</span>
                </label>
                <label class="inline-flex items-center gap-1.5">
                  <input v-model="tplForm.show_venue" type="checkbox" class="h-4 w-4 rounded text-gala-crimson" />
                  <span>显示地点</span>
                </label>
              </div>
            </div>

            <div v-if="tplForm.show_starts_at" class="grid gap-3 sm:grid-cols-3">
              <div>
                <label class="block text-xs text-gala-inkMuted">时间前缀</label>
                <input v-model="tplForm.starts_prefix" type="text" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 text-xs" />
              </div>
              <div class="sm:col-span-2">
                <label class="block text-xs text-gala-inkMuted">自定义时间整行文字（留空自动格式化活动时间）</label>
                <input v-model="tplForm.starts_override" type="text" placeholder="如：时间｜2026年12月27日 18:00入场 / 18:30开演" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 text-xs" />
              </div>
            </div>

            <div v-if="tplForm.show_venue" class="grid gap-3 sm:grid-cols-3">
              <div>
                <label class="block text-xs text-gala-inkMuted">地点前缀</label>
                <input v-model="tplForm.venue_prefix" type="text" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 text-xs" />
              </div>
              <div class="sm:col-span-2">
                <label class="block text-xs text-gala-inkMuted">自定义地点整行文字（留空自动读取活动场地）</label>
                <input v-model="tplForm.venue_override" type="text" placeholder="留空默认跟随晚会场地" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 text-xs" />
              </div>
            </div>

            <div class="grid grid-cols-3 gap-3">
              <div>
                <label class="block text-xs text-gala-inkMuted">字号 (px)</label>
                <input v-model.number="tplForm.meta_font_size" type="number" min="14" max="64" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">时间与地点行距 (px)</label>
                <input v-model.number="tplForm.meta_line_gap" type="number" min="18" max="140" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">文字颜色</label>
                <div class="mt-1 flex items-center gap-1.5">
                  <input v-model="tplForm.meta_color" type="color" class="h-8 w-9 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                  <input v-model="tplForm.meta_color" type="text" class="w-full rounded-lg border border-gala-border bg-white px-2 py-1.5 font-mono text-xs" />
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Tab 2：撕票线与票号区 -->
        <div v-show="activeTab === 'stub'" class="space-y-5">
          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <div class="flex items-center justify-between">
              <span class="text-xs font-bold text-gala-ink">撕票虚线与半圆齿孔</span>
              <label class="inline-flex items-center gap-1.5 text-xs">
                <input v-model="tplForm.show_perforation" type="checkbox" class="h-4 w-4 rounded text-gala-crimson" />
                <span>显示撕票虚线</span>
              </label>
            </div>
            <div v-if="tplForm.show_perforation" class="grid gap-4 sm:grid-cols-3">
              <div class="sm:col-span-2">
                <label class="block text-xs text-gala-inkMuted">撕票虚线纵坐标 Y ({{ tplForm.perforation_y }} px)</label>
                <div class="mt-1.5 flex items-center gap-3">
                  <input v-model.number="tplForm.perforation_y" type="range" :min="tplForm.poster_height + 100" :max="tplForm.canvas_height - 120" class="flex-1 accent-gala-crimson" />
                  <input v-model.number="tplForm.perforation_y" type="number" class="w-24 rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
                </div>
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">虚线颜色</label>
                <div class="mt-1 flex items-center gap-1.5">
                  <input v-model="tplForm.perforation_color" type="color" class="h-8 w-9 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                  <input v-model="tplForm.perforation_color" type="text" class="w-full rounded-lg border border-gala-border bg-white px-2 py-1.5 font-mono text-xs" />
                </div>
              </div>
            </div>
          </div>

          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <div class="flex items-center justify-between">
              <span class="text-xs font-bold text-gala-ink">票号上方说明小标题</span>
              <label class="inline-flex items-center gap-1.5 text-xs">
                <input v-model="tplForm.show_ticket_label" type="checkbox" class="h-4 w-4 rounded text-gala-crimson" />
                <span>显示小标题</span>
              </label>
            </div>
            <div v-if="tplForm.show_ticket_label" class="grid gap-3 sm:grid-cols-4">
              <div class="sm:col-span-2">
                <label class="block text-xs text-gala-inkMuted">小标题文字</label>
                <input v-model="tplForm.ticket_label_text" type="text" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">字号 (px)</label>
                <input v-model.number="tplForm.ticket_label_font_size" type="number" min="14" max="64" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">距票号上移量 (px)</label>
                <input v-model.number="tplForm.ticket_label_offset_y" type="number" min="16" max="160" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div class="sm:col-span-2">
                <label class="block text-xs text-gala-inkMuted">小标题颜色</label>
                <div class="mt-1 flex items-center gap-1.5">
                  <input v-model="tplForm.ticket_label_color" type="color" class="h-8 w-9 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                  <input v-model="tplForm.ticket_label_color" type="text" class="w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
                </div>
              </div>
            </div>
          </div>

          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <span class="text-xs font-bold text-gala-ink">唯一票号（现场抽奖号码）</span>
            <div class="grid gap-3 sm:grid-cols-5">
              <div>
                <label class="block text-xs text-gala-inkMuted">前缀</label>
                <input v-model="tplForm.ticket_no_prefix" type="text" placeholder="NO." class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">横坐标 X</label>
                <input v-model.number="tplForm.ticket_no_x" type="number" min="0" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">纵坐标 Y</label>
                <input v-model.number="tplForm.ticket_no_y" type="number" min="0" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">票号字号</label>
                <input v-model.number="tplForm.ticket_no_font_size" type="number" min="20" max="200" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">票号颜色</label>
                <div class="mt-1 flex items-center gap-1">
                  <input v-model="tplForm.ticket_no_color" type="color" class="h-8 w-8 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                  <input v-model="tplForm.ticket_no_color" type="text" class="w-full rounded-lg border border-gala-border bg-white px-1.5 py-1.5 font-mono text-xs" />
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Tab 3：持票人与二维码 -->
        <div v-show="activeTab === 'qr'" class="space-y-5">
          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <div class="flex items-center justify-between">
              <span class="text-xs font-bold text-gala-ink">脱敏持票人信息行</span>
              <label class="inline-flex items-center gap-1.5 text-xs">
                <input v-model="tplForm.show_holder_info" type="checkbox" class="h-4 w-4 rounded text-gala-crimson" />
                <span>展示脱敏姓名与学号</span>
              </label>
            </div>
            <div v-if="tplForm.show_holder_info" class="grid gap-3 sm:grid-cols-5">
              <div>
                <label class="block text-xs text-gala-inkMuted">前缀</label>
                <input v-model="tplForm.holder_prefix" type="text" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">横坐标 X</label>
                <input v-model.number="tplForm.holder_x" type="number" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">纵坐标 Y</label>
                <input v-model.number="tplForm.holder_y" type="number" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">字号 (px)</label>
                <input v-model.number="tplForm.holder_font_size" type="number" min="14" max="96" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">文字颜色</label>
                <div class="mt-1 flex items-center gap-1">
                  <input v-model="tplForm.holder_color" type="color" class="h-8 w-8 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                  <input v-model="tplForm.holder_color" type="text" class="w-full rounded-lg border border-gala-border bg-white px-1.5 py-1.5 font-mono text-xs" />
                </div>
              </div>
            </div>
          </div>

          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <div class="flex items-center justify-between">
              <span class="text-xs font-bold text-gala-ink">底部防传播温馨提示语</span>
              <label class="inline-flex items-center gap-1.5 text-xs">
                <input v-model="tplForm.show_security_tip" type="checkbox" class="h-4 w-4 rounded text-gala-crimson" />
                <span>显示提示语</span>
              </label>
            </div>
            <div v-if="tplForm.show_security_tip" class="space-y-3">
              <div>
                <label class="block text-xs text-gala-inkMuted">提示语文字</label>
                <input v-model="tplForm.security_tip_text" type="text" maxlength="80" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-3 py-1.5 text-xs" />
              </div>
              <div class="grid grid-cols-3 gap-3">
                <div>
                  <label class="block text-xs text-gala-inkMuted">字号 (px)</label>
                  <input v-model.number="tplForm.security_tip_font_size" type="number" min="12" max="60" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
                </div>
                <div>
                  <label class="block text-xs text-gala-inkMuted">距上一行间距 (px)</label>
                  <input v-model.number="tplForm.security_tip_gap" type="number" min="4" max="120" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
                </div>
                <div>
                  <label class="block text-xs text-gala-inkMuted">颜色</label>
                  <div class="mt-1 flex items-center gap-1.5">
                    <input v-model="tplForm.security_tip_color" type="color" class="h-8 w-9 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                    <input v-model="tplForm.security_tip_color" type="text" class="w-full rounded-lg border border-gala-border bg-white px-2 py-1.5 font-mono text-xs" />
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <span class="text-xs font-bold text-gala-ink">检票二维码位置、尺寸与下方说明</span>
            <div class="grid grid-cols-4 gap-3">
              <div>
                <label class="block text-xs text-gala-inkMuted">二维码 X</label>
                <input v-model.number="tplForm.qr_x" type="number" min="0" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">二维码 Y</label>
                <input v-model.number="tplForm.qr_y" type="number" min="0" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">边长尺寸 (px)</label>
                <input v-model.number="tplForm.qr_size" type="number" min="140" max="900" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">白底外框留白</label>
                <input v-model.number="tplForm.qr_pad" type="number" min="4" max="60" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
            </div>

            <div class="flex items-center justify-between pt-2">
              <label class="inline-flex items-center gap-1.5 text-xs font-medium text-gala-ink">
                <input v-model="tplForm.show_qr_caption" type="checkbox" class="h-4 w-4 rounded text-gala-crimson" />
                <span>显示二维码底部说明字</span>
              </label>
            </div>
            <div v-if="tplForm.show_qr_caption" class="grid grid-cols-3 gap-3">
              <div>
                <label class="block text-xs text-gala-inkMuted">说明文字</label>
                <input v-model="tplForm.qr_caption_text" type="text" maxlength="32" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">字号 (px)</label>
                <input v-model.number="tplForm.qr_caption_font_size" type="number" min="12" max="56" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">颜色</label>
                <div class="mt-1 flex items-center gap-1.5">
                  <input v-model="tplForm.qr_caption_color" type="color" class="h-8 w-9 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                  <input v-model="tplForm.qr_caption_color" type="text" class="w-full rounded-lg border border-gala-border bg-white px-2 py-1.5 font-mono text-xs" />
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Tab 4：画布与主视觉底图 -->
        <div v-show="activeTab === 'canvas'" class="space-y-5">
          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <span class="text-xs font-bold text-gala-ink">布局模式与主视觉背景图</span>
            <div class="grid gap-4 sm:grid-cols-2">
              <div>
                <label class="block text-xs text-gala-inkMuted">合成布局模式</label>
                <select
                  v-model="tplForm.layout_mode"
                  class="mt-1 block min-h-[38px] w-full rounded-lg border border-gala-border bg-white px-3 text-xs"
                >
                  <option value="poster_with_stub">横版主视觉 + 底部入场券票根（推荐）</option>
                  <option value="full_overlay">整张竖版底图直接坐标叠加</option>
                </select>
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">上传新主视觉/底图（PNG/JPEG ≤10MB）</label>
                <label class="mt-1 flex min-h-[38px] cursor-pointer items-center gap-2 rounded-lg border border-dashed border-gala-border bg-white px-3 text-xs text-gala-inkMuted hover:border-gala-crimson">
                  <Upload class="h-4 w-4 shrink-0 text-gala-crimson" />
                  <span class="truncate">{{ selectedBgFile ? selectedBgFile.name : '选择新图片（点击右上角保存后替换）' }}</span>
                  <input type="file" accept="image/png,image/jpeg" class="hidden" @change="handleBgFileSelect" />
                </label>
              </div>
            </div>
          </div>

          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/50 p-4 space-y-3">
            <span class="text-xs font-bold text-gala-ink">画布分辨率与票纸边框</span>
            <div class="grid grid-cols-3 gap-3">
              <div>
                <label class="block text-xs text-gala-inkMuted">画布宽度 (px)</label>
                <input v-model.number="tplForm.canvas_width" type="number" min="600" max="3000" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">画布高度 (px)</label>
                <input v-model.number="tplForm.canvas_height" type="number" min="600" max="4000" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">顶部主视觉高度</label>
                <input v-model.number="tplForm.poster_height" type="number" min="200" max="2400" class="mt-1 w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
              </div>
            </div>

            <div class="grid gap-3 pt-1 sm:grid-cols-3">
              <div>
                <label class="block text-xs text-gala-inkMuted">票根纸面底色</label>
                <div class="mt-1 flex items-center gap-1.5">
                  <input v-model="tplForm.paper_bg_color" type="color" class="h-8 w-9 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                  <input v-model="tplForm.paper_bg_color" type="text" class="w-full rounded-lg border border-gala-border bg-white px-2 py-1.5 font-mono text-xs" />
                </div>
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">装饰线框边距 (px)</label>
                <div class="mt-1 flex items-center gap-2">
                  <input v-model="tplForm.show_outer_frame" type="checkbox" class="h-4 w-4 rounded text-gala-crimson" title="是否显示外框线" />
                  <input v-model.number="tplForm.frame_margin" type="number" min="0" max="160" class="w-full rounded-lg border border-gala-border bg-white px-2.5 py-1.5 font-mono text-xs" />
                </div>
              </div>
              <div>
                <label class="block text-xs text-gala-inkMuted">装饰线框颜色</label>
                <div class="mt-1 flex items-center gap-1.5">
                  <input v-model="tplForm.frame_color" type="color" class="h-8 w-9 cursor-pointer rounded border border-gala-border bg-white p-0.5" />
                  <input v-model="tplForm.frame_color" type="text" class="w-full rounded-lg border border-gala-border bg-white px-2 py-1.5 font-mono text-xs" />
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 右侧固定实时高清预览区 -->
      <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel space-y-4 lg:sticky lg:top-6 lg:col-span-5">
        <div class="flex items-center justify-between">
          <div>
            <h3 class="text-sm font-bold text-gala-ink">
              实时高清草稿预览
              <span v-if="renderingPreview" class="ml-1.5 text-xs font-normal text-gala-amber">生成中…</span>
            </h3>
            <p class="text-xs text-gala-inkMuted">
              当前线上版本 v{{ eventInfo?.template_version || 1 }} ｜ 画布 {{ tplForm.canvas_width }}×{{ tplForm.canvas_height }}
            </p>
          </div>
          <div class="flex items-center gap-1.5">
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-md border border-gala-border px-2.5 py-1 text-xs text-gala-inkMuted hover:text-gala-ink"
              @click="renderDraftPreview"
            >
              <RefreshCw class="h-3 w-3" />
              <span>刷新</span>
            </button>
            <button
              v-if="previewBlobUrl"
              type="button"
              class="inline-flex items-center gap-1 rounded-md border border-gala-border px-2.5 py-1 text-xs text-gala-inkMuted hover:text-gala-ink"
              @click="showLargeModal = true"
            >
              <Maximize2 class="h-3 w-3" />
              <span>放大</span>
            </button>
          </div>
        </div>

        <div
          v-if="previewError"
          class="rounded-lg border border-red-200 bg-[#FFF5F4] px-3 py-2 text-xs text-red-800"
        >
          {{ previewError }}
        </div>

        <div class="relative overflow-hidden rounded-xl border border-gala-border bg-gala-paper p-3">
          <img
            v-if="previewBlobUrl"
            :src="previewBlobUrl"
            alt="实时电子票设计预览"
            class="mx-auto max-h-[560px] w-auto rounded-lg shadow transition-opacity duration-150"
            :class="renderingPreview ? 'opacity-75' : 'opacity-100'"
          />
          <div v-else class="flex h-96 items-center justify-center text-xs text-gala-inkMuted">
            正在渲染预览图…
          </div>
        </div>

        <!-- 示例测试数据输入 -->
        <div class="rounded-lg border border-gala-border/70 bg-gala-paper/60 p-3 space-y-2">
          <span class="block text-[11px] font-semibold text-gala-inkMuted">
            预览测试数据（可用于测试长姓名或不同票号显示效果，不写入数据库）
          </span>
          <div class="grid grid-cols-3 gap-2">
            <input
              v-model="sampleData.sample_name"
              type="text"
              placeholder="示例姓名"
              class="rounded border border-gala-border bg-white px-2 py-1 text-xs"
            />
            <input
              v-model="sampleData.sample_student_id"
              type="text"
              placeholder="示例学号"
              class="rounded border border-gala-border bg-white px-2 py-1 font-mono text-xs"
            />
            <input
              v-model="sampleData.sample_ticket_no"
              type="text"
              placeholder="示例票号"
              class="rounded border border-gala-border bg-white px-2 py-1 font-mono text-xs"
            />
          </div>
        </div>
      </div>
    </div>

    <!-- 原尺寸大图查看弹窗 -->
    <div
      v-if="showLargeModal && previewBlobUrl"
      class="fixed inset-0 z-50 flex flex-col bg-black/85 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div class="flex items-center justify-between pb-3 text-white">
        <span class="text-xs font-medium">票面 1:1 高清预览（可直接用手机或扫码设备对准二维码测试识别）</span>
        <button
          type="button"
          class="inline-flex h-9 w-9 items-center justify-center rounded-full bg-white/15 text-white hover:bg-white/25"
          @click="showLargeModal = false"
        >
          <X class="h-5 w-5" />
        </button>
      </div>
      <div class="flex flex-1 items-center justify-center overflow-auto">
        <img :src="previewBlobUrl" alt="放大票面预览" class="max-h-full max-w-full rounded-lg object-contain" />
      </div>
    </div>
  </div>
</template>
