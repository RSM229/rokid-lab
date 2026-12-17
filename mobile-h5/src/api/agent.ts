/**
 * Agent 对话接口封装（对齐小程序 pages/agent 的调用链）
 * - 主链路：POST /agent/runtime/chat（非流式；超时 300s，同小程序 AGENT_RUNTIME_TIMEOUT_MS）
 * - 会话：GET /agent/conversations、GET /agent/conversations/{id}
 * 注意：client.ts 默认超时 30s，对话请求单独放宽。
 */
import http from './client'

export interface AgentChatPayload {
  message: string
  /** 必填：后端为空会返回 400（小程序规则 wx-<timestamp>，H5 用 h5-<timestamp>） */
  conversation_id: string
  request_id?: string
  provider?: string
  model?: string
  mode?: string
  /** 结构化 @ 引用（对齐小程序 buildChatMentions 输出） */
  mentions?: Array<Record<string, unknown>>
}

export interface AgentAction {
  label: string
  command?: string
  url?: string
}

export interface AgentChatResponse {
  kind?: string
  reply?: string
  cards?: unknown[]
  actions?: AgentAction[]
  request_id?: string
  [key: string]: unknown
}

export interface ConversationSummary {
  conversation_id: string
  title?: string
  updated_at?: string
  message_count?: number
}

export interface ConversationDetail {
  conversation_id: string
  title?: string
  message_count?: number
  messages: Array<{ id?: number; role?: string; text?: string; at?: string; mentions?: Array<{ name?: string }> }>
}

export const AGENT_RUNTIME_TIMEOUT_MS = 300_000

export const agentApi = {
  /** runtime 对话（非流式） */
  chat: (data: AgentChatPayload) =>
    http.post<AgentChatResponse>('/agent/runtime/chat', data, { timeout: AGENT_RUNTIME_TIMEOUT_MS }),

  /** 会话列表（最近 30 条） */
  conversations: (limit = 30) =>
    http.get<{ conversations: ConversationSummary[]; project_id?: number }>('/agent/conversations', {
      params: { limit },
      timeout: 15_000,
    }),

  /** 会话详情（最近 limit 条消息，按时间正序返回） */
  conversationDetail: (conversationId: string, params?: { limit?: number; before_id?: number }) =>
    http.get<ConversationDetail>(
      `/agent/conversations/${encodeURIComponent(conversationId)}`,
      { params, timeout: 15_000 },
    ),

  /** 语音识别：上传录音文件到 /media/audio/transcribe，返回转写文本（对齐小程序 uploadAudio） */
  transcribeAudio: (blob: Blob, filename = 'voice.webm', language = 'zh') => {
    const form = new FormData()
    form.append('file', blob, filename)
    form.append('language', language)
    form.append('source', 'h5')
    return http.post<{ text?: string }>('/media/audio/transcribe', form, {
      timeout: 120_000,
      headers: {
        'Idempotency-Key': `h5-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
      },
    })
  },

  /** 删除会话 */
  deleteConversation: (conversationId: string) =>
    http.delete<{ ok: boolean }>(`/agent/conversations/${encodeURIComponent(conversationId)}`, {
      timeout: 15_000,
    }),
}
