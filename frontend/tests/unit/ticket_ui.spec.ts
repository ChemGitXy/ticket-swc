import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createRouter, createMemoryHistory } from 'vue-router'

import StatusBadge from '@/components/StatusBadge.vue'
import StudentLoginView from '@/views/StudentLoginView.vue'
import MyTicketsView from '@/views/MyTicketsView.vue'
import TransferCreateView from '@/views/TransferCreateView.vue'
import { useAuthStore } from '@/stores/auth'
import {
  formatShanghaiDateTime,
  normalizeManualTicketNo,
  ticketStatusLabel,
  transferStateLabel,
  mailStateLabel,
  validatePersonName,
  validateStudentId,
} from '@/utils/format'

function makeTestRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/login', component: StudentLoginView },
      { path: '/tickets', component: MyTicketsView },
      { path: '/tickets/:id', component: { template: '<div>detail</div>' } },
      { path: '/tickets/:id/transfer', component: TransferCreateView },
      { path: '/transfers', component: { template: '<div>history</div>' } },
    ],
  })
}

describe('格式化工具与状态徽标', () => {
  it('正确将 ISO 时间转换为北京时间并映射业务状态文案', () => {
    const text = formatShanghaiDateTime('2026-12-27T10:30:00Z')
    expect(text).toContain('2026')
    expect(text).toContain('18:30')

    expect(ticketStatusLabel('ACTIVE')).toBe('正常可用')
    expect(ticketStatusLabel('PENDING_TRANSFER')).toBe('待对方接收')
    expect(transferStateLabel('ACCEPTED')).toBe('已完成接收')
    expect(mailStateLabel('SENT')).toBe('SMTP已受理')
  })

  it('StatusBadge 根据状态渲染准确的中文标签', () => {
    const w1 = mount(StatusBadge, { props: { kind: 'ticket', value: 'PENDING_TRANSFER' } })
    expect(w1.text()).toBe('待对方接收')

    const w2 = mount(StatusBadge, { props: { kind: 'mail', value: 'FAILED' } })
    expect(w2.text()).toBe('发送失败')
  })

  it('校验7~8位纯数字学号、无数字姓名、零宽字符清理与票号补零前置解析', () => {
    expect(validateStudentId('\u200b00230001\ufeff')).toEqual({ value: '00230001', error: null })
    expect(validateStudentId('2471001')).toEqual({ value: '2471001', error: null })
    expect(validateStudentId('230001').error).toContain('7 至 8 位纯数字')
    expect(validateStudentId('2023000A').error).toContain('7 至 8 位纯数字')

    expect(validatePersonName('\u200b买买提•阿卜杜拉')).toEqual({
      value: '买买提·阿卜杜拉',
      error: null,
    })
    expect(validatePersonName('张三1').error).toContain('不能包含数字')
    expect(normalizeManualTicketNo('NO.86')).toEqual({ value: '86', error: null })
    expect(normalizeManualTicketNo('abc').error).toContain('纯数字')
  })
})

describe('学生登录表单校验与登录状态管理', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.restoreAllMocks()
  })

  it('缺少必填项时阻止请求并展示明确提示', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          data: {
            id: 'e1',
            title: '东北大学软件学院 2027 年元旦晚会',
            theme: '吉羊献瑞 码绘华章',
            venue: '浑南礼堂',
            description: '说明',
            contact_info: '联系票务组',
            starts_at: '2026-12-27T18:30:00+08:00',
            transfer_deadline: '2026-12-27T12:00:00+08:00',
            is_transfer_open: true,
            has_banner: false,
            banner_url: null,
            server_time: '2026-12-06T18:00:00+08:00',
          },
          request_id: 'r1',
        }),
      })
    )

    const router = makeTestRouter()
    await router.push('/login')
    await router.isReady()

    const wrapper = mount(StudentLoginView, {
      global: { plugins: [router] },
    })
    await flushPromises()

    await wrapper.find('form').trigger('submit')
    expect(wrapper.text()).toContain('请完整填写姓名、学号与邮件中的登录凭证')
  })

  it('登录成功后更新 Pinia 会话与 CSRF 令牌', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          data: {
            id: 'u1',
            name: '张三',
            student_id: '20230001',
            email_masked: 'zh***@example.com',
            role: 'USER',
            csrf_token: 'csrf_tok_123',
          },
          request_id: 'r2',
        }),
      })
    )

    const authStore = useAuthStore()
    await authStore.login({
      name: '张三',
      student_id: '20230001',
      credential: 'valid_credential_22chars',
    })

    expect(authStore.isAuthenticated).toBe(true)
    expect(authStore.user?.student_id).toBe('20230001')
    expect(authStore.csrfToken).toBe('csrf_tok_123')
  })
})

describe('多票据列表展示与单张转票校验', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.restoreAllMocks()
  })

  it('MyTicketsView 能准确展示多张电子票及待转让状态', async () => {
    const authStore = useAuthStore()
    authStore.applySession({
      id: 'u1',
      name: '乙同学',
      student_id: '20230002',
      email_masked: 'yi***@example.com',
      role: 'USER',
      csrf_token: 'csrf_1',
    })

    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          data: {
            event: {
              id: 'e1',
              title: '东北大学软件学院 2027 年元旦晚会',
              theme: '吉羊献瑞 码绘华章',
              venue: '学生活动中心礼堂',
              description: '',
              contact_info: '',
              starts_at: '2026-12-27T18:30:00+08:00',
              transfer_deadline: '2026-12-27T12:00:00+08:00',
              is_transfer_open: true,
              has_banner: false,
              banner_url: null,
              server_time: '2026-12-06T18:00:00+08:00',
            },
            total: 2,
            items: [
              {
                id: 't1',
                ticket_no: '0018',
                status: 'ACTIVE',
                revision: 1,
                can_transfer: true,
                revoke_reason: null,
                pending_transfer: null,
              },
              {
                id: 't2',
                ticket_no: '0086',
                status: 'PENDING_TRANSFER',
                revision: 2,
                can_transfer: false,
                revoke_reason: null,
                pending_transfer: {
                  id: 'tr1',
                  target_name: '王五',
                  target_student_id: '20230005',
                  expires_at: '2026-12-07T18:00:00+08:00',
                  created_at: '2026-12-06T18:00:00+08:00',
                },
              },
            ],
          },
          request_id: 'r3',
        }),
      })
    )

    const router = makeTestRouter()
    await router.push('/tickets')
    await router.isReady()

    const wrapper = mount(MyTicketsView, {
      global: { plugins: [router] },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('2 张有效票')
    expect(wrapper.text()).toContain('NO.0018')
    expect(wrapper.text()).toContain('NO.0086')
    expect(wrapper.text()).toContain('正在转让给 王五')
  })

  it('TransferCreateView 拦截包含英文逗号的非法输入与未勾选确认提交', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          data: {
            id: 't1',
            ticket_no: '0086',
            status: 'ACTIVE',
            revision: 1,
            owner_name_masked: '张*',
            owner_student_id_masked: '2023**01',
            can_transfer: true,
            can_render_image: true,
            image_url: '/api/v1/tickets/t1/image',
            revoke_reason: null,
            pending_transfer: null,
            event: {
              id: 'e1',
              title: '晚会',
              theme: '主题',
              venue: '礼堂',
              description: '',
              contact_info: '',
              starts_at: '2026-12-27T18:30:00+08:00',
              transfer_deadline: '2026-12-27T12:00:00+08:00',
              is_transfer_open: true,
              has_banner: false,
              banner_url: null,
              server_time: '2026-12-06T18:00:00+08:00',
            },
          },
          request_id: 'r4',
        }),
      })
    )

    const router = makeTestRouter()
    await router.push('/tickets/t1/transfer')
    await router.isReady()

    const wrapper = mount(TransferCreateView, {
      global: { plugins: [router] },
    })
    await flushPromises()

    await wrapper.find('#target-name').setValue('非,法姓名')
    await wrapper.find('#target-sid').setValue('20230009')
    await wrapper.find('form').trigger('submit')
    expect(wrapper.text()).toContain('不能包含逗号分隔符')

    await wrapper.find('#target-name').setValue('张三2')
    await wrapper.find('#target-sid').setValue('20230009')
    await wrapper.find('form').trigger('submit')
    expect(wrapper.text()).toContain('不能包含数字')

    await wrapper.find('#target-name').setValue('合法姓名')
    await wrapper.find('#target-sid').setValue('12345')
    await wrapper.find('form').trigger('submit')
    expect(wrapper.text()).toContain('7 至 8 位纯数字')

    await wrapper.find('#target-sid').setValue('20230009')
    await wrapper.find('form').trigger('submit')
    expect(wrapper.text()).toContain('请先勾选确认已核对接收方姓名与学号无误')
  })
})
