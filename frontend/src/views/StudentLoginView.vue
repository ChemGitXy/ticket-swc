<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { apiRequest, HttpApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { useToastStore } from '@/stores/toast'
import type { PublicEventInfo } from '@/types/api'
import {
  formatShanghaiDateTime,
  sanitizeInvisibleText,
  validatePersonName,
  validateStudentId,
} from '@/utils/format'
import { HelpCircle, MapPin, CalendarClock, Ticket, ChevronDown, ChevronUp } from 'lucide-vue-next'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()
const toast = useToastStore()

const eventInfo = ref<PublicEventInfo | null>(null)
const name = ref('')
const studentId = ref('')
const credential = ref('')
const errorMessage = ref('')
const showHelp = ref(false)
const bannerLoaded = ref(true)

onMounted(async () => {
  try {
    eventInfo.value = await apiRequest<PublicEventInfo>('/event', {
      scope: 'public',
      skipAutoRedirectOn401: true,
    })
  } catch {
    // 若首次请求异常允许页面仍可展示登录表单
  }
})

async function handleSubmit() {
  errorMessage.value = ''
  const rawName = sanitizeInvisibleText(name.value)
  const rawSid = sanitizeInvisibleText(studentId.value)
  const cleanCred = sanitizeInvisibleText(credential.value)

  if (!rawName || !rawSid || !cleanCred) {
    errorMessage.value = '请完整填写姓名、学号与邮件中的登录凭证'
    return
  }

  const nameRes = validatePersonName(rawName, '学生姓名')
  if (nameRes.error) {
    errorMessage.value = nameRes.error
    return
  }
  const sidRes = validateStudentId(rawSid, '学号')
  if (sidRes.error) {
    errorMessage.value = sidRes.error
    return
  }
  const cleanName = nameRes.value
  const cleanSid = sidRes.value

  try {
    await authStore.login({
      name: cleanName,
      student_id: cleanSid,
      credential: cleanCred,
    })
    toast.success('登录成功，欢迎查看您的晚会电子票')
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/tickets'
    router.replace(redirect.startsWith('/') ? redirect : '/tickets')
  } catch (err) {
    if (err instanceof HttpApiError) {
      errorMessage.value = err.message
    } else {
      errorMessage.value = '登录失败，请检查网络后重试'
    }
  }
}
</script>

<template>
  <div class="min-h-dvh bg-gala-paper">
    <div class="mx-auto flex min-h-dvh w-full max-w-[468px] flex-col justify-between bg-gala-paper sm:border-x sm:border-gala-border/70">
      <div>
        <!-- 晚会主视觉横幅 -->
        <div class="relative overflow-hidden bg-[#BA2612]">
          <img
            v-if="eventInfo?.banner_url && bannerLoaded"
            :src="eventInfo.banner_url"
            :alt="eventInfo.title"
            class="block aspect-[1416/791] w-full object-cover"
            @error="bannerLoaded = false"
          />
          <div v-else class="px-6 py-10 text-[#FFF8EB]">
            <p class="text-xs font-medium tracking-widest opacity-85">东北大学软件学院</p>
            <h1 class="mt-2 font-serif text-2xl font-bold tracking-wide">
              {{ eventInfo?.theme || '吉羊献瑞 码绘华章' }}
            </h1>
            <p class="mt-1 text-sm opacity-90">
              {{ eventInfo?.title || '2027 年元旦晚会电子票务' }}
            </p>
          </div>
          <div class="h-1 w-full bg-gradient-to-r from-[#C82814] via-[#E5B45B] to-[#C82814]" />
        </div>

        <div class="px-5 pt-5 pb-6">
          <!-- 活动题头信息 -->
          <div class="mb-5">
            <div class="inline-flex items-center gap-1.5 rounded-md bg-gala-crimson/10 px-2.5 py-1 text-xs font-semibold text-gala-crimson">
              <Ticket class="h-3.5 w-3.5" />
              <span>电子入场券查票与转票平台</span>
            </div>
            <h1 class="mt-2.5 text-xl font-bold tracking-tight text-gala-ink">
              {{ eventInfo?.title || '东北大学软件学院 2027 年元旦晚会' }}
            </h1>
            <div v-if="eventInfo" class="mt-2.5 space-y-1 text-xs text-gala-inkMuted">
              <p class="flex items-center gap-1.5">
                <CalendarClock class="h-3.5 w-3.5 shrink-0 text-gala-amber" />
                <span>举办时间：{{ formatShanghaiDateTime(eventInfo.starts_at) }}</span>
              </p>
              <p class="flex items-center gap-1.5">
                <MapPin class="h-3.5 w-3.5 shrink-0 text-gala-amber" />
                <span>举办地点：{{ eventInfo.venue }}</span>
              </p>
            </div>
          </div>

          <!-- 登录票卡容器 -->
          <form
            class="ticket-stub-card p-5 shadow-ticket"
            novalidate
            @submit.prevent="handleSubmit"
          >
            <h2 class="text-base font-semibold text-gala-ink">持票学生身份验证</h2>
            <p class="mt-1 text-xs leading-relaxed text-gala-inkMuted">
              请输入报名姓名、本人学号及通知邮件中发放的随机登录凭证。
            </p>

            <div
              v-if="errorMessage"
              role="alert"
              class="mt-4 rounded-lg border border-red-200 bg-[#FFF5F4] px-3.5 py-2.5 text-xs leading-relaxed text-red-800"
            >
              {{ errorMessage }}
            </div>

            <div class="mt-4 space-y-3.5">
              <div>
                <label for="login-name" class="block text-xs font-medium text-gala-ink">
                  学生姓名
                </label>
                <input
                  id="login-name"
                  v-model="name"
                  type="text"
                  autocomplete="name"
                  placeholder="请输入真实姓名"
                  class="mt-1.5 block min-h-[44px] w-full rounded-lg border border-gala-border bg-white px-3.5 text-sm text-gala-ink placeholder:text-stone-400 focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15"
                />
              </div>

              <div>
                <label for="login-sid" class="block text-xs font-medium text-gala-ink">
                  学号
                </label>
                <input
                  id="login-sid"
                  v-model="studentId"
                  type="text"
                  inputmode="numeric"
                  maxlength="8"
                  autocomplete="username"
                  placeholder="请输入 7~8 位数字学号（保留前导0）"
                  class="mt-1.5 block min-h-[44px] w-full rounded-lg border border-gala-border bg-white px-3.5 font-mono text-sm text-gala-ink placeholder:font-sans placeholder:text-stone-400 focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15"
                />
              </div>

              <div>
                <label for="login-cred" class="block text-xs font-medium text-gala-ink">
                  登录凭证
                </label>
                <input
                  id="login-cred"
                  v-model="credential"
                  type="password"
                  autocomplete="current-password"
                  placeholder="粘贴邮件中的22位随机登录凭证"
                  class="mt-1.5 block min-h-[44px] w-full rounded-lg border border-gala-border bg-white px-3.5 font-mono text-sm text-gala-ink placeholder:font-sans placeholder:text-stone-400 focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15"
                />
              </div>
            </div>

            <button
              type="submit"
              :disabled="authStore.loading"
              class="mt-5 flex min-h-[46px] w-full items-center justify-center rounded-lg bg-gala-crimson px-4 text-sm font-semibold text-white transition hover:bg-gala-crimsonDark disabled:cursor-not-allowed disabled:opacity-60"
            >
              {{ authStore.loading ? '正在验证身份…' : '登录查看电子票' }}
            </button>
          </form>

          <!-- 联系管理员与帮助说明 -->
          <div class="mt-4 rounded-xl border border-gala-border/80 bg-[#FFFDF9] px-4 py-3">
            <button
              type="button"
              class="flex min-h-[36px] w-full items-center justify-between text-left text-xs font-medium text-gala-inkMuted hover:text-gala-ink"
              @click="showHelp = !showHelp"
            >
              <span class="inline-flex items-center gap-1.5">
                <HelpCircle class="h-4 w-4 text-gala-crimson" />
                <span>忘记登录凭证或未收到通知邮件？联系管理员</span>
              </span>
              <ChevronUp v-if="showHelp" class="h-4 w-4" />
              <ChevronDown v-else class="h-4 w-4" />
            </button>
            <div v-if="showHelp" class="mt-2.5 border-t border-gala-border/60 pt-2.5 text-xs leading-relaxed text-gala-inkMuted space-y-1.5">
              <p>
                本系统不开放公开注册或自助密码找回。若遗失登录凭证，请由本人携带学生证联系管理员核实身份与邮箱后重新发放，原凭证将自动作废。
              </p>
              <p class="font-medium text-gala-ink">
                {{ eventInfo?.contact_info || '请联系软件学院晚会票务工作组核验身份。' }}
              </p>
            </div>
          </div>
        </div>
      </div>

      <footer class="px-5 py-4 text-center text-[11px] text-gala-inkMuted safe-bottom">
        东北大学软件学院 · 吉羊献瑞 码绘华章
      </footer>
    </div>
  </div>
</template>
