import { test, expect } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import * as fs from 'node:fs'
import * as os from 'node:os'
import * as path from 'node:path'

function readLatestCredentialOrCodeFromContainer(recipientEmail: string): {
  credential?: string
  code?: string
} {
  const dockerBin = 'C:\\Program Files\\Docker\\Docker\\resources\\bin\\docker.exe'
  const pyCmd = `
import glob, json, re, sys
target = sys.argv[1].lower()
out = {}
for f in sorted(glob.glob('/var/lib/event-ticket/sandbox_mail/*.json')):
    d = json.load(open(f, encoding='utf-8'))
    if d.get('recipient', '').lower() == target:
        body = d.get('text_body', '')
        m_cred = re.search(r'登录凭证：(\\S+)', body)
        m_code = re.search(r'验证码为：(\\d{6})', body)
        if m_cred:
            out['credential'] = m_cred.group(1)
        if m_code:
            out['code'] = m_code.group(1)
print(json.dumps(out))
`
  const raw = execFileSync(
    dockerBin,
    ['compose', 'exec', '-T', 'api', 'python3', '-c', pyCmd, recipientEmail],
    { cwd: path.resolve(process.cwd(), '..'), encoding: 'utf-8' }
  )
  return JSON.parse(raw.trim())
}

function generateValidExcelViaBackend(rows: string[][]): string {
  const tmpFile = path.join(os.tmpdir(), `e2e_roster_${Date.now()}.xlsx`)
  const pyBin = path.resolve(process.cwd(), '..', 'backend', '.venv', 'Scripts', 'python.exe')
  const script = `
import json, sys
from openpyxl import Workbook
rows = json.loads(sys.argv[1])
out_path = sys.argv[2]
wb = Workbook()
ws = wb.active
ws.append(['姓名', '学号', '邮箱'])
for r_i, row in enumerate(rows, start=2):
    for c_i, val in enumerate(row, start=1):
        c = ws.cell(row=r_i, column=c_i, value=val)
        c.number_format = '@'
wb.save(out_path)
`
  execFileSync(pyBin, ['-c', script, JSON.stringify(rows), tmpFile], { encoding: 'utf-8' })
  return tmpFile
}

test.beforeAll(() => {
  const dockerBin = 'C:\\Program Files\\Docker\\Docker\\resources\\bin\\docker.exe'
  execFileSync(
    dockerBin,
    [
      'compose',
      'exec',
      '-T',
      'api',
      'python3',
      '-m',
      'app.cli',
      'init-admin',
      '--password',
      'AdminE2E#2027',
      '--reset',
    ],
    { cwd: path.resolve(process.cwd(), '..'), encoding: 'utf-8' }
  )
})

test('管理端导入发信、学生移动端登录存图、单张转票与新用户邮箱验证接收全链路', async ({
  page,
  browser,
  isMobile,
}) => {
  const consoleErrors: string[] = []
  page.on('pageerror', (err) => consoleErrors.push(err.message))

  const runTag = String(Date.now()).slice(-5)
  const suffix = isMobile ? 'm' : 'd'
  const senderSid = `0025${runTag}${suffix === 'm' ? '1' : '3'}`
  const senderName = isMobile ? '周明轩' : '陆星辰'
  const senderEmail = `sender_${suffix}_${Date.now()}@example.com`

  const receiverSid = `0026${runTag}${suffix === 'm' ? '2' : '4'}`
  const receiverName = isMobile ? '沈知夏' : '顾清欢'
  const receiverEmail = `recv_${suffix}_${Date.now()}@example.com`

  // 1. 管理员登录后台导入名单并确认批量发信
  const adminContext = await browser.newContext({ viewport: { width: 1366, height: 860 } })
  const adminPage = await adminContext.newPage()
  await adminPage.goto('/admin/login')
  await adminPage.fill('#admin-user', 'admin')
  await adminPage.fill('#admin-pass', 'AdminE2E#2027')
  await adminPage.click('button[type="submit"]')
  await expect(adminPage).toHaveURL(/\/admin\/dashboard/)
  await expect(adminPage.locator('h2')).toContainText('票务运行总览')

  await adminPage.goto('/admin/imports')
  const xlsxPath = generateValidExcelViaBackend([[senderName, senderSid, senderEmail]])
  try {
    await adminPage.locator('input[type="file"]').setInputFiles(xlsxPath)
    await expect(adminPage.getByText('校验通过 · 待确认发票')).toBeVisible()
    await adminPage.getByRole('button', { name: /确认发票/ }).click()
    await expect(adminPage.getByText('已完成发票')).toBeVisible()
  } finally {
    if (fs.existsSync(xlsxPath)) fs.unlinkSync(xlsxPath)
  }

  await adminPage.goto('/admin/mail')
  const sendBtn = adminPage.getByRole('button', { name: /确认批量发送待发凭证/ })
  await sendBtn.click()
  await adminPage.getByRole('button', { name: '确认立即批量入队发送' }).click()

  // 等待独立 Worker 消费发出初始凭证邮件
  let senderCred = ''
  for (let i = 0; i < 15; i++) {
    const mailInfo = readLatestCredentialOrCodeFromContainer(senderEmail)
    if (mailInfo.credential) {
      senderCred = mailInfo.credential
      break
    }
    await adminPage.waitForTimeout(600)
  }
  expect(senderCred.length).toBeGreaterThanOrEqual(16)

  // 2. 持票学生在当前视口（桌面或微信模拟视口）登录查票与存图交互
  await page.goto('/login')
  await expect(page.locator('h1')).toContainText('东北大学软件学院')
  await page.fill('#login-name', senderName)
  await page.fill('#login-sid', senderSid)
  await page.fill('#login-cred', senderCred)
  await page.click('button[type="submit"]')

  await expect(page).toHaveURL(/\/tickets$/)
  await expect(page.getByText('1 张有效票')).toBeVisible()

  // 页面刷新后会话保持有效
  await page.reload()
  await expect(page.getByText('1 张有效票')).toBeVisible()

  await page.locator('a[href^="/tickets/"]').first().click()
  await expect(page).toHaveURL(/\/tickets\/[0-9a-f-]+$/)

  const ticketImg = page.locator('img[alt^="晚会电子票 NO."]')
  await expect(ticketImg).toBeVisible()

  if (isMobile) {
    await expect(page.getByText(/微信内保存方式：请直接长按上方完整票面图片/)).toBeVisible()
    await page.getByRole('button', { name: '全屏长按存图' }).click()
    await expect(page.getByRole('dialog')).toBeVisible()
    await page.getByLabel('关闭大图预览').click()
  }

  // 3. 发起单张转票并复制一次性链接
  await page.getByRole('link', { name: '转让此票' }).click()
  await page.fill('#target-name', receiverName)
  await page.fill('#target-sid', receiverSid)
  await page.locator('input[type="checkbox"]').check()
  await page.click('button[type="submit"]')

  await expect(page.getByText('转票邀请已创建 · 待对方确认')).toBeVisible()
  const inviteUrl = await page.locator('textarea').inputValue()
  expect(inviteUrl).toContain('/invite#')
  const inviteHash = inviteUrl.slice(inviteUrl.indexOf('/invite#'))

  // 4. 新接收人在独立浏览器会话中打开链接，验证地址栏脱敏、邮箱验证并接收建号
  const receiverContext = await browser.newContext()
  const receiverPage = await receiverContext.newPage()
  await receiverPage.goto(inviteHash)

  // 验证 URL fragment 已被清理，不留在地址栏
  await expect(receiverPage).toHaveURL(/\/invite$/)
  await expect(receiverPage.getByText('新接收同学邮箱验证')).toBeVisible()

  await receiverPage.fill('#invite-email', receiverEmail)
  await receiverPage.getByRole('button', { name: '获取验证码' }).click()

  let otpCode = ''
  for (let i = 0; i < 15; i++) {
    const info = readLatestCredentialOrCodeFromContainer(receiverEmail)
    if (info.code) {
      otpCode = info.code
      break
    }
    await receiverPage.waitForTimeout(600)
  }
  expect(otpCode).toMatch(/^\d{6}$/)

  await receiverPage.fill('#invite-code', otpCode)
  await receiverPage.getByRole('button', { name: '验证邮箱并进入下一步' }).click()
  await expect(receiverPage.getByRole('button', { name: '确认接受并建立账号' })).toBeVisible()

  await receiverPage.getByRole('button', { name: '确认接受并建立账号' }).click()
  await expect(receiverPage.getByText('转票接收成功')).toBeVisible()
  await receiverPage.getByRole('button', { name: '立即查看并保存电子票' }).click()
  await expect(receiverPage.locator('img[alt^="晚会电子票 NO."]')).toBeVisible()

  // 原持票人刷新后变为零票空状态
  await page.goto('/tickets')
  await expect(page.getByText('当前名下暂无电子票')).toBeVisible()

  // 5. 管理员后台验证导出有效名单下载成功
  await adminPage.goto('/admin/tickets')
  const [download] = await Promise.all([
    adminPage.waitForEvent('download'),
    adminPage.getByRole('button', { name: '导出有效持票名单 (.xlsx)' }).click(),
  ])
  expect(download.suggestedFilename()).toContain('.xlsx')

  await receiverContext.close()
  await adminContext.close()
  expect(consoleErrors).toEqual([])
})
