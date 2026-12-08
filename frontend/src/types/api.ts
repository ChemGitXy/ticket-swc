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

export type QrDisplayMode = 'after_transfer_deadline' | 'always' | 'hidden'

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
  qr_display_mode?: QrDisplayMode
  is_qr_available?: boolean
  has_banner: boolean
  banner_url: string | null
  server_time: string
}

export interface TemplateConfig {
  qr_display_mode?: QrDisplayMode
  layout_mode: 'poster_with_stub' | 'full_overlay'
  canvas_width: number
  canvas_height: number
  poster_height: number
  paper_bg_color: string
  show_outer_frame: boolean
  frame_margin: number
  frame_color: string

  info_x: number
  info_y_offset: number

  show_badge: boolean
  badge_text: string
  badge_bg_color: string
  badge_text_color: string
  badge_font_size: number
  badge_bottom_gap: number

  title_override: string
  title_font_size: number
  title_color: string
  title_line_gap: number

  show_theme_line: boolean
  theme_prefix: string
  theme_override: string
  theme_font_size: number
  theme_color: string
  theme_bottom_gap: number

  show_starts_at: boolean
  starts_prefix: string
  starts_override: string
  show_venue: boolean
  venue_prefix: string
  venue_override: string
  meta_font_size: number
  meta_color: string
  meta_line_gap: number

  show_perforation: boolean
  perforation_y: number
  perforation_color: string

  show_ticket_label: boolean
  ticket_label_text: string
  ticket_label_font_size: number
  ticket_label_color: string
  ticket_label_offset_y: number

  ticket_no_prefix: string
  ticket_no_x: number
  ticket_no_y: number
  ticket_no_font_size: number
  ticket_no_color: string

  show_holder_info: boolean
  holder_prefix: string
  holder_x: number
  holder_y: number
  holder_font_size: number
  holder_color: string

  show_security_tip: boolean
  security_tip_text: string
  security_tip_font_size: number
  security_tip_color: string
  security_tip_gap: number

  qr_x: number
  qr_y: number
  qr_size: number
  qr_pad: number
  show_qr_caption: boolean
  qr_caption_text: string
  qr_caption_font_size: number
  qr_caption_color: string
}

export interface AdminEventInfo extends PublicEventInfo {
  ticket_min: number
  ticket_max: number
  ticket_width: number
  total_capacity: number
  issued_ticket_count: number
  available_ticket_count: number
  range_locked: boolean
  checkin_enabled?: boolean
  checkin_passcode_configured?: boolean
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
  checked_in?: boolean
  checked_in_at?: string | null
  revision: number
  can_transfer: boolean
  revoke_reason: string | null
  pending_transfer: PendingTransferBrief | null
}

export interface TicketDetail extends TicketListItem {
  owner_name_masked: string
  owner_student_id_masked: string
  can_render_image: boolean
  is_qr_available?: boolean
  image_url: string | null
  qr_url?: string | null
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
