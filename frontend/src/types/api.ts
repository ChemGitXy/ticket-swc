export interface ApiSuccess<T> {
  data: T
  request_id: string
}

export interface FieldError {
  field: string
  message: string
}

export interface ApiErrorPayload {
  code: string
  message: string
  request_id: string
  field_errors?: FieldError[]
}

export interface PublicEventInfo {
  id: string
  title: string
  theme: string
  venue: string
  description: string
  contact_info: string
  starts_at: string
  transfer_deadline: string
  is_transfer_open: boolean
  has_banner: boolean
  banner_url: string | null
  server_time: string
}

export interface TemplateConfig {
  layout_mode: 'poster_with_stub' | 'full_overlay'
  canvas_width: number
  canvas_height: number
  poster_height: number
  ticket_no_x: number
  ticket_no_y: number
  ticket_no_font_size: number
  ticket_no_color: string
  qr_x: number
  qr_y: number
  qr_size: number
  show_holder_info: boolean
  holder_x: number
  holder_y: number
  holder_font_size: number
  holder_color: string
}

export interface AdminEventInfo extends PublicEventInfo {
  ticket_min: number
  ticket_max: number
  ticket_width: number
  total_capacity: number
  issued_ticket_count: number
  available_ticket_count: number
  range_locked: boolean
  template_config: TemplateConfig
  template_version: number
}

export interface UserSessionInfo {
  id: string
  name: string
  student_id: string
  email_masked: string
  role: 'USER'
  csrf_token: string
}

export interface AdminSessionInfo {
  id: string
  username: string
  role: 'ADMIN'
  csrf_token: string
}

export interface PendingTransferBrief {
  id: string
  target_name: string
  target_student_id: string
  expires_at: string
  created_at: string
}

export interface TicketListItem {
  id: string
  ticket_no: string
  status: 'ACTIVE' | 'PENDING_TRANSFER' | 'REVOKED'
  revision: number
  can_transfer: boolean
  revoke_reason: string | null
  pending_transfer: PendingTransferBrief | null
}

export interface TicketDetail extends TicketListItem {
  owner_name_masked: string
  owner_student_id_masked: string
  can_render_image: boolean
  image_url: string | null
  event: PublicEventInfo
}

export interface TransferHistoryItem {
  id: string
  direction: 'OUTGOING' | 'INCOMING'
  ticket_id: string | null
  ticket_no: string
  target_name?: string
  target_student_id?: string
  sender_name_masked?: string
  sender_student_id_masked?: string
  state: 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'CANCELLED' | 'EXPIRED'
  reason: string | null
  can_cancel?: boolean
  expires_at: string
  finished_at: string | null
  created_at: string
}

export interface InviteResolution {
  transfer_id: string
  state: 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'CANCELLED' | 'EXPIRED'
  reason: string | null
  ticket_no: string
  sender_name_masked: string
  target_name_masked: string
  target_student_id_masked: string
  recipient_has_account: boolean
  target_account_name_conflict: boolean
  viewer_match_state:
    | 'UNAUTHENTICATED'
    | 'MATCHED_USER'
    | 'MISMATCHED_USER'
    | 'VERIFIED_NEW_EMAIL'
  verified_email_masked: string | null
  current_user: {
    name: string
    student_id: string
  } | null
  expires_at: string
  finished_at: string | null
  event: PublicEventInfo
}
