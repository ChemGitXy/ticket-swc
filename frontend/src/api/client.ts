import type { ApiErrorPayload, ApiSuccess } from '@/types/api'

export class HttpApiError extends Error {
  status: number
  code: string
  requestId: string
  fieldErrors: Array<{ field: string; message: string }>

  constructor(status: number, payload: ApiErrorPayload) {
    super(payload.message || '请求处理失败')
    this.name = 'HttpApiError'
    this.status = status
    this.code = payload.code || 'ERROR'
    this.requestId = payload.request_id || '-'
    this.fieldErrors = payload.field_errors || []
  }
}

type CsrfProvider = () => string | null
type UnauthorizedHandler = (scope: 'user' | 'admin') => void

let userCsrfGetter: CsrfProvider = () => null
let adminCsrfGetter: CsrfProvider = () => null
let unauthorizedCallback: UnauthorizedHandler | null = null

export function configureApiAuthHooks(opts: {
  getUserCsrf: CsrfProvider
  getAdminCsrf: CsrfProvider
  onUnauthorized?: UnauthorizedHandler
}) {
  userCsrfGetter = opts.getUserCsrf
  adminCsrfGetter = opts.getAdminCsrf
  unauthorizedCallback = opts.onUnauthorized ?? null
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  body?: unknown
  scope?: 'public' | 'user' | 'admin'
  params?: Record<string, string | number | boolean | undefined | null>
  skipAutoRedirectOn401?: boolean
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    method = 'GET',
    body,
    scope = 'user',
    params,
    skipAutoRedirectOn401 = false,
  } = options

  let url = `/api/v1${path}`
  if (params) {
    const search = new URLSearchParams()
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null && v !== '') {
        search.set(k, String(v))
      }
    }
    const qs = search.toString()
    if (qs) url += `?${qs}`
  }

  const headers: Record<string, string> = {
    Accept: 'application/json',
  }

  const isFormData = typeof FormData !== 'undefined' && body instanceof FormData
  if (body !== undefined && !isFormData) {
    headers['Content-Type'] = 'application/json'
  }

  if (method !== 'GET') {
    const csrf = scope === 'admin' ? adminCsrfGetter() : userCsrfGetter()
    if (csrf) {
      headers['X-CSRF-Token'] = csrf
    }
  }

  let response: Response
  try {
    response = await fetch(url, {
      method,
      headers,
      credentials: 'include',
      body:
        body === undefined
          ? undefined
          : isFormData
            ? body
            : JSON.stringify(body),
    })
  } catch {
    throw new HttpApiError(0, {
      code: 'NETWORK_ERROR',
      message: '网络连接中断，请检查手机或电脑网络后重试；若刚刚提交了操作，请刷新确认最新状态',
      request_id: '-',
    })
  }

  let jsonBody: unknown = null
  try {
    jsonBody = await response.json()
  } catch {
    jsonBody = null
  }

  if (!response.ok) {
    const payload: ApiErrorPayload =
      jsonBody && typeof jsonBody === 'object' && 'message' in jsonBody
        ? (jsonBody as ApiErrorPayload)
        : {
            code: response.status === 429 ? 'RATE_LIMITED' : 'HTTP_ERROR',
            message:
              response.status === 429
                ? '操作过于频繁，请稍后再试'
                : response.status === 503
                  ? '系统服务繁忙或正在维护，请稍后重试'
                  : `请求未成功 (HTTP ${response.status})`,
            request_id: response.headers.get('X-Request-ID') || '-',
          }

    if (response.status === 401 && !skipAutoRedirectOn401 && unauthorizedCallback) {
      if (scope === 'admin' || scope === 'user') {
        unauthorizedCallback(scope)
      }
    }
    throw new HttpApiError(response.status, payload)
  }

  return (jsonBody as ApiSuccess<T>).data
}
