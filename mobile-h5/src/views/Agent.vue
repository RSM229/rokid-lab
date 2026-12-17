<script setup lang="ts">
/**
 * 工作台（AI 对话页）—— 第 2 步接入 /agent/runtime/chat 与会话历史；第 3 步对齐小程序：
 * - 结构化 Markdown 块渲染（标题/段落/列表/表格可展开/代码块/引用/分隔线，来源角标 [[n]]）
 * - @ 引用资料库面板（文件夹树 + 跨库搜索 + 模糊词，结构化 mentions 随消息发送）
 * - 语音输入（浏览器 MediaRecorder → /media/audio/transcribe → 自动发送）
 * 对齐小程序 pages/agent：
 * - 无顶部标准导航（自带透明 nav：历史会话 / 项目名 / 新对话）
 * - Hero 空态：大问候语 + 副标题 + 五入口 pill（旁站/巡视/验收/见证/问题）
 * - 消息流：用户右 / 智能体左；发送中占位；失败可重发
 * - 底部输入卡（固定，位于 tabbar 之上）
 */
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { showToast } from 'vant'
import { useAuthStore } from '@/stores/auth'
import { agentApi, type ConversationSummary } from '@/api/agent'
import { kbApi, type KbDocLite, type KbFolderNode, type KbSearchItem, type MentionStatItem } from '@/api/kb'
import MdBlocks from '@/components/markdown/MdBlocks.vue'
import {
  cleanMarkdown,
  escapeRe,
  mentionDisplayName,
  normalizeCiteArtifacts,
  parseMarkdown,
  splitMentionSegments,
  type MdBlock,
  type MentionSegment,
} from '@/utils/markdown'

defineOptions({ name: 'Agent' })

/* ===================== 类型 ===================== */

interface AtMention {
  key: string
  type: 'kb_folder' | 'kb_doc' | 'kb_query'
  kb_id: number
  folder_id?: number
  doc_id?: number
  query?: string
  name: string
  path?: string
  count?: number
  token: string
}

interface AtKbItem {
  kind: 'folder' | 'doc' | 'query'
  key: string
  kbId: number
  id: number
  name: string
  path: string
  count?: number
  kbName?: string
  score?: number
}

interface AtTreeRow {
  key: string
  kind: 'folder' | 'doc'
  id: number
  kbId: number
  name: string
  path: string
  depth: number
  count: number
  hasChildren: boolean
  expanded: boolean
  checked: boolean
  meta: string
}

interface Message {
  id: string
  role: 'user' | 'assistant'
  text: string
  markdown?: string
  blocks?: MdBlock[]
  segments?: MentionSegment[]
  mentions?: Array<Record<string, unknown>>
  failed?: boolean
}

/* ===================== 基础状态 ===================== */

const auth = useAuthStore()
const input = ref('')
const sending = ref(false)
const messages = ref<Message[]>([])
const conversationId = ref('')
const heroActions = ['旁站', '巡视', '验收', '见证', '问题']

const projectName = computed(() => auth.user?.project_name || '监理智能体')
const showHero = computed(() => messages.value.length === 0)

const inputEl = ref<HTMLInputElement | null>(null)
let seq = 0
function nextId(prefix: string) {
  seq += 1
  return `${prefix}-${Date.now()}-${seq}`
}

/** 会话 id 规则与小程序一致：后端要求 conversation_id 非空（<=64 字符） */
function newConversationId(): string {
  return `h5-${Date.now()}`
}

function focusInput() {
  nextTick(() => inputEl.value?.focus())
}

function scrollToBottom() {
  nextTick(() => {
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'smooth' })
  })
}

function onPill(text: string) {
  input.value = `帮我记录：${text}`
  focusInput()
}

/* ===================== 消息装饰（Markdown 块 / 引用分段） ===================== */

function buildAssistant(raw: string, id?: string): Message {
  const markdown = normalizeCiteArtifacts(raw)
  return {
    id: id || nextId('a'),
    role: 'assistant',
    text: cleanMarkdown(markdown),
    markdown,
    blocks: parseMarkdown(markdown),
  }
}

function buildUser(
  tokenText: string,
  mentionsSnapshot: AtMention[],
  id?: string,
): Message {
  const segments = splitMentionSegments(tokenText, mentionsSnapshot)
  return {
    id: id || nextId('u'),
    role: 'user',
    text: tokenText,
    segments: segments.some((s) => s.kind !== 'text') ? segments : undefined,
    mentions: mentionsSnapshot.map(buildChatMention),
  }
}

function buildChatMention(m: AtMention): Record<string, unknown> {
  if (m.type === 'kb_query') return { type: 'kb_query', query: m.query || m.name }
  if (m.type === 'kb_folder') {
    return { type: 'kb_folder', kb_id: m.kb_id, folder_id: m.folder_id, path: m.path, name: m.name }
  }
  return { type: 'kb_doc', kb_id: m.kb_id, doc_id: m.doc_id, path: m.path, name: m.name }
}

/* ===================== 发送 / 重试 ===================== */

async function dispatch(tokenText: string, mentionsSnapshot: AtMention[]) {
  if (!conversationId.value) conversationId.value = newConversationId()
  messages.value.push(buildUser(tokenText, mentionsSnapshot))
  sending.value = true
  scrollToBottom()

  try {
    const res = await agentApi.chat({
      message: tokenText,
      conversation_id: conversationId.value,
      request_id: `h5-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
      mentions: mentionsSnapshot.map(buildChatMention),
    })
    const reply = (res.reply || '').trim()
    const actionLabels = (res.actions || []).map((a) => a.label).filter(Boolean)
    const fallback = actionLabels.length
      ? `（已返回操作入口：${actionLabels.join(' / ')}，卡片展示后续接入）`
      : '（无文本回复）'
    messages.value.push(
      buildAssistant(res.kind === 'cancelled' ? reply || '已停止生成。' : reply || fallback),
    )
  } catch (err: any) {
    const detail = err?.response?.data?.detail
    const msg = typeof detail === 'string' ? detail : err?.message || '请求失败'
    messages.value.push({
      id: nextId('a'),
      role: 'assistant',
      text: `发送失败：${msg}`,
      failed: true,
    })
  } finally {
    sending.value = false
    scrollToBottom()
  }
}

/** 发送输入框中的消息 */
async function send() {
  const raw = input.value.trim()
  if (!raw || sending.value || transcribing.value) return
  syncMentionsWithInput()
  const tokenText = inlineMentionTokens(raw)
  const snapshot = mentions.value.slice()
  reportMentionUsage(snapshot)

  input.value = ''
  if (showAt.value) {
    showAt.value = false
    atQuery.value = ''
  }
  mentions.value = []
  await dispatch(tokenText, snapshot)
}

/** 重试：删除失败占位与上一条用户消息后重发 */
function retryLast() {
  if (sending.value) return
  const last = messages.value[messages.value.length - 1]
  if (!last || last.role !== 'assistant' || !last.failed) return
  messages.value.pop()
  const lastUser = [...messages.value].reverse().find((m) => m.role === 'user')
  if (!lastUser) return
  messages.value.pop()
  const snapshot = (lastUser.mentions || [])
    .map(mentionFromPayload)
    .filter((m): m is AtMention => Boolean(m))
  void dispatch(lastUser.text, snapshot)
}

/** 历史消息里的 mentions 只有结构化字段、没有 token/key，这里补齐（仅重试路径需要） */
function mentionFromPayload(raw: Record<string, unknown>): AtMention | null {
  const name = String(raw.name || raw.query || '').trim()
  if (!name) return null
  const type = raw.type === 'kb_folder' ? 'kb_folder' : raw.type === 'kb_doc' ? 'kb_doc' : 'kb_query'
  if (type === 'kb_query') {
    return {
      key: `kb-query-${name}`,
      type,
      kb_id: 0,
      name,
      query: name,
      token: `@[资料库检索 ${name}]`,
    }
  }
  const kbId = Number(raw.kb_id) || 0
  const path = typeof raw.path === 'string' ? raw.path : ''
  const token = `@[资料库 ${name}]`
  if (type === 'kb_folder') {
    const folderId = Number(raw.folder_id) || 0
    return {
      key: `kb-folder-${folderId}`,
      type,
      kb_id: kbId,
      folder_id: folderId,
      name,
      path,
      token,
    }
  }
  const docId = Number(raw.doc_id) || 0
  return { key: `kb-doc-${docId}`, type, kb_id: kbId, doc_id: docId, name, path, token }
}

/* ===================== @ 引用资料库 ===================== */

const mentions = ref<AtMention[]>([])
const showAt = ref(false)
const atQuery = ref('')
const atLoading = ref(false)
const atError = ref('')
const atHasMore = ref(false)
const atAllItems = ref<AtKbItem[]>([])
const atBrowseKbId = ref(0)
const atTreeRoots = ref<KbFolderNode[]>([])
const atExpandedIds = ref<number[]>([])
const atFolderDocs = ref<Record<number, KbDocLite[]>>({})
let atTreeProjectId: number | undefined
let atSearchTimer: number | null = null
let atSearchSeq = 0

const mentionChips = computed(() => mentions.value.slice(0, 3))
const mentionOverflow = computed(() => Math.max(0, mentions.value.length - 3))
const mentionsSummary = computed(() => {
  const folders = mentions.value.filter((m) => m.type === 'kb_folder')
  const docs = mentions.value.filter((m) => m.type === 'kb_doc')
  const queries = mentions.value.filter((m) => m.type === 'kb_query')
  const total = folders.reduce((sum, m) => sum + (m.count || 0), 0) + docs.length
  const parts: string[] = []
  if (folders.length) parts.push(`${folders.length} 个文件夹（整棵子树）`)
  if (docs.length) parts.push(`${docs.length} 份文档`)
  if (queries.length) parts.push(`${queries.length} 个关键词`)
  if (!parts.length) return ''
  return `将在 ${parts.join(' + ')}${total ? `，共 ${total} 份资料` : ''}范围内检索`
})

const atItems = computed(() => {
  const chosen = new Set(mentions.value.map((m) => m.key))
  return atAllItems.value.filter((item) => !chosen.has(item.key))
})

const atRows = computed<AtTreeRow[]>(() => {
  const kbId = atBrowseKbId.value
  const selected = new Set(mentions.value.map((m) => m.key))
  const rows: AtTreeRow[] = []
  const pushDocs = (folderId: number, depth: number, path: string) => {
    for (const doc of atFolderDocs.value[folderId] || []) {
      const key = `kb-doc-${doc.id}`
      rows.push({
        key,
        kind: 'doc',
        id: doc.id,
        kbId,
        name: doc.name,
        path: path || '根目录',
        depth,
        count: 0,
        hasChildren: false,
        expanded: false,
        checked: selected.has(key),
        meta: path || '根目录',
      })
    }
  }
  const walk = (nodes: KbFolderNode[], depth: number, parentPath: string) => {
    for (const node of nodes) {
      const path = parentPath ? `${parentPath} / ${node.name}` : node.name
      const children = node.children || []
      const key = `kb-folder-${node.id}`
      const expanded = atExpandedIds.value.includes(node.id)
      const docs = atFolderDocs.value[node.id]
      rows.push({
        key,
        kind: 'folder',
        id: node.id,
        kbId,
        name: node.name,
        path,
        depth,
        count: node.count || 0,
        hasChildren: children.length > 0 || (docs ? docs.length > 0 : (node.count || 0) > 0),
        expanded,
        checked: selected.has(key),
        meta: node.count ? `${node.count} 份资料` : '空文件夹',
      })
      if (expanded) {
        walk(children, depth + 1, path)
        pushDocs(node.id, depth + 1, path)
      }
    }
  }
  walk(atTreeRoots.value, 0, '')
  pushDocs(0, 0, '')
  return rows
})

function toKbItem(raw: KbSearchItem): AtKbItem {
  const isFolder = raw.kind === 'folder'
  return {
    kind: isFolder ? 'folder' : 'doc',
    key: `${isFolder ? 'kb-folder' : 'kb-doc'}-${raw.id}`,
    kbId: raw.kb_id,
    id: raw.id,
    name: raw.name,
    path: raw.path || '',
    count: raw.count,
    kbName: raw.kb_name,
    score: raw.score || 0,
  }
}

function toggleAtPanel() {
  if (showAt.value) finishAtPanel()
  else void openAtPanel()
}

async function openAtPanel() {
  showAt.value = true
  atQuery.value = ''
  atError.value = ''
  atAllItems.value = []
  await loadAtTree()
}

function finishAtPanel() {
  showAt.value = false
  atQuery.value = ''
  focusInput()
}

async function loadAtTree() {
  atLoading.value = true
  atError.value = ''
  try {
    const projectId = auth.user?.project_id
    if (!atBrowseKbId.value || atTreeProjectId !== projectId) {
      // 与「资料库」页口径一致：优先项目资料库（根），没有项目库时退回个人库
      const project = await kbApi.projectArchive().catch(() => null)
      if (project && project.id) {
        atBrowseKbId.value = project.id
      } else {
        atBrowseKbId.value = (await kbApi.mine()).id
      }
      atTreeProjectId = projectId
      atExpandedIds.value = []
      atFolderDocs.value = {}
    }
    const kbId = atBrowseKbId.value
    const [folderRes, docRes] = await Promise.all([
      kbApi.folders(kbId),
      kbApi.documents(kbId, 0),
    ])
    atTreeRoots.value = folderRes.items || []
    atFolderDocs.value = { ...atFolderDocs.value, 0: docRes.items || [] }
  } catch {
    atTreeRoots.value = []
    atFolderDocs.value = {}
    atError.value = '资料目录加载失败，请重试'
  } finally {
    atLoading.value = false
  }
}

async function searchAtKb(query: string, offset = 0) {
  const seqNo = ++atSearchSeq
  atLoading.value = true
  atError.value = ''
  try {
    const result = await kbApi.search(query, offset, 20, auth.user?.project_id || undefined)
    if (seqNo !== atSearchSeq) return
    if (result.mode === 'browse' && offset === 0) {
      atAllItems.value = (result.recent || []).concat(result.folders || []).map(toKbItem)
      atHasMore.value = false
      return
    }
    const incoming: AtKbItem[] = []
    for (const folder of result.folders || []) incoming.push(toKbItem(folder))
    for (const doc of result.documents || []) incoming.push(toKbItem(doc))
    const keyword = query.trim()
    // 模糊词入口：不挑具体文件、只「按这个词查资料」，仅首页出现
    if (offset === 0 && keyword) {
      incoming.unshift({
        kind: 'query',
        key: `kb-query-${keyword}`,
        kbId: 0,
        id: 0,
        name: keyword,
        path: '',
        score: 1000,
      })
    }
    atAllItems.value = offset > 0 ? atAllItems.value.concat(incoming) : incoming
    atHasMore.value = Boolean(result.has_more)
  } catch {
    if (seqNo === atSearchSeq && offset === 0) {
      atAllItems.value = []
      atHasMore.value = false
      atError.value = '资料库搜索失败，请重试'
    }
  } finally {
    if (seqNo === atSearchSeq) atLoading.value = false
  }
}

watch(atQuery, (raw) => {
  if (atSearchTimer !== null) {
    window.clearTimeout(atSearchTimer)
    atSearchTimer = null
  }
  if (!raw.trim()) {
    atSearchSeq += 1
    void loadAtTree()
    return
  }
  atSearchTimer = window.setTimeout(() => {
    atSearchTimer = null
    void searchAtKb(raw)
  }, 250)
})

function loadMoreAt() {
  if (!atHasMore.value || atLoading.value) return
  void searchAtKb(atQuery.value.trim(), atItems.value.length)
}

async function toggleAtExpand(row: AtTreeRow) {
  const index = atExpandedIds.value.indexOf(row.id)
  if (index >= 0) {
    atExpandedIds.value.splice(index, 1)
    return
  }
  atExpandedIds.value.push(row.id)
  if (!atFolderDocs.value[row.id]) {
    try {
      const res = await kbApi.documents(row.kbId, row.id)
      atFolderDocs.value = { ...atFolderDocs.value, [row.id]: res.items || [] }
    } catch {
      atFolderDocs.value = { ...atFolderDocs.value, [row.id]: [] }
    }
  }
}

/** 点行：有子项的文件夹 = 展开/收起；其余（文件、空文件夹）= 勾选/取消 */
function onAtRowTap(row: AtTreeRow) {
  if (row.kind === 'folder' && row.hasChildren) {
    void toggleAtExpand(row)
    return
  }
  toggleAtCheck(row)
}

function toggleAtCheck(row: AtTreeRow) {
  applyAtPick({
    kind: row.kind,
    key: row.key,
    kbId: row.kbId,
    id: row.id,
    name: row.name,
    path: row.path,
    count: row.count,
  })
}

/** 选中/取消一条引用：搜索列表点击与树形目录勾选框共用同一套登记/撤销逻辑 */
function applyAtPick(item: {
  kind: 'folder' | 'doc' | 'query'
  key: string
  kbId: number
  id: number
  name: string
  path: string
  count?: number
}) {
  const already = mentions.value.some((m) => m.key === item.key)
  if (already) {
    removeMentionByKey(item.key)
    return
  }
  if (item.kind === 'query') {
    const token = `@[资料库检索 ${item.name}]`
    appendMention(token, {
      key: item.key,
      type: 'kb_query',
      kb_id: 0,
      path: '',
      name: item.name,
      query: item.name,
      token,
    })
    return
  }
  // token 只放名字：完整路径由顶部「已选」区的第二行承担，输入框保持清爽
  const token = `@[资料库 ${item.name}]`
  const mention: AtMention =
    item.kind === 'folder'
      ? {
          key: item.key,
          type: 'kb_folder',
          kb_id: item.kbId,
          folder_id: item.id,
          path: item.path,
          name: item.name,
          token,
          count: item.count,
        }
      : {
          key: item.key,
          type: 'kb_doc',
          kb_id: item.kbId,
          doc_id: item.id,
          path: item.path,
          name: item.name,
          token,
        }
  appendMention(token, mention)
}

/** 把引用追加进输入框（显示 @名字），同时登记引用 */
function appendMention(token: string, mention: AtMention) {
  mentions.value = mentions.value.concat([mention])
  const display = '@' + (mention.name || mentionDisplayName(token))
  const current = input.value
  input.value = current ? `${current.replace(/\s+$/, '')} ${display} ` : `${display} `
  focusInput()
}

function removeMentionByKey(key: string) {
  const target = mentions.value.find((m) => m.key === key)
  if (!target) return
  mentions.value = mentions.value.filter((m) => m.key !== key)
  const display = `@${target.name}`
  input.value = input.value
    .split(display)
    .join('')
    .split(target.token)
    .join('')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

/** 用户手动删掉输入框里的引用名时，同步撤销对应引用 */
function syncMentionsWithInput() {
  if (!mentions.value.length) return
  const kept = mentions.value.filter(
    (m) => input.value.includes(m.token) || input.value.includes(m.name),
  )
  if (kept.length !== mentions.value.length) mentions.value = kept
}

/** 把输入框里的「@名字」还原成 token（@[资料库 名字]），长名先替换避免前缀误伤 */
function inlineMentionTokens(text: string): string {
  let out = text || ''
  const sorted = [...mentions.value].sort((a, b) => (b.name?.length || 0) - (a.name?.length || 0))
  for (const m of sorted) {
    const name = (m.name || '').trim()
    if (!name || !m.token) continue
    out = out.replace(new RegExp(`@${escapeRe(name)}`, 'g'), m.token)
  }
  return out
}

/** 上报被真正用进对话的引用（fire-and-forget，个性化排序原料） */
function reportMentionUsage(snapshot: AtMention[]) {
  const items: MentionStatItem[] = snapshot
    .filter((m) => m.type === 'kb_folder' || m.type === 'kb_doc')
    .map((m) =>
      m.type === 'kb_folder'
        ? { kb_id: m.kb_id, target_type: 'folder' as const, target_id: m.folder_id || 0 }
        : { kb_id: m.kb_id, target_type: 'doc' as const, target_id: m.doc_id || 0 },
    )
  if (!items.length) return
  kbApi.mentionStats(items).catch(() => undefined)
}

/* ===================== 语音输入（MediaRecorder → /media/audio/transcribe） ===================== */

const recording = ref(false)
const transcribing = ref(false)
let mediaRecorder: MediaRecorder | null = null
let mediaStream: MediaStream | null = null
let recordChunks: Blob[] = []
let recordStartedAt = 0

function pickRecorderMime(): string {
  if (typeof MediaRecorder === 'undefined') return ''
  const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4']
  for (const mime of candidates) {
    if (typeof MediaRecorder.isTypeSupported === 'function' && MediaRecorder.isTypeSupported(mime)) {
      return mime
    }
  }
  return ''
}

function toggleRecord() {
  if (recording.value) {
    stopRecording()
    return
  }
  void startRecording()
}

async function startRecording() {
  if (sending.value || transcribing.value) return
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
    showToast('当前浏览器不支持录音')
    return
  }
  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true })
  } catch (err: any) {
    const name = err?.name || ''
    showToast(
      name === 'NotAllowedError'
        ? '未授权麦克风，请在浏览器中允许使用麦克风'
        : name === 'NotFoundError'
          ? '未检测到麦克风设备'
          : '无法访问麦克风',
    )
    return
  }
  try {
    const mime = pickRecorderMime()
    mediaRecorder = mime
      ? new MediaRecorder(mediaStream, { mimeType: mime })
      : new MediaRecorder(mediaStream)
  } catch {
    try {
      mediaRecorder = new MediaRecorder(mediaStream)
    } catch {
      stopMediaTracks()
      showToast('录音初始化失败')
      return
    }
  }
  recordChunks = []
  mediaRecorder.ondataavailable = (event) => {
    if (event.data && event.data.size > 0) recordChunks.push(event.data)
  }
  mediaRecorder.onstop = () => {
    void finishRecording()
  }
  recordStartedAt = Date.now()
  try {
    mediaRecorder.start()
  } catch {
    stopMediaTracks()
    showToast('录音启动失败，请重试')
    return
  }
  recording.value = true
}

function stopRecording() {
  if (!recording.value) return
  recording.value = false
  try {
    mediaRecorder?.stop()
  } catch {
    /* 已停止则忽略 */
  }
}

function stopMediaTracks() {
  mediaStream?.getTracks().forEach((track) => track.stop())
  mediaStream = null
  mediaRecorder = null
}

async function finishRecording() {
  const mimeType = mediaRecorder?.mimeType || 'audio/webm'
  const elapsed = Date.now() - recordStartedAt
  const blob = new Blob(recordChunks, { type: mimeType })
  recordChunks = []
  stopMediaTracks()

  if (elapsed < 600 || blob.size < 800) {
    showToast('说话时间太短')
    return
  }
  transcribing.value = true
  try {
    const ext = mimeType.includes('mp4') ? 'm4a' : 'webm'
    const res = await agentApi.transcribeAudio(blob, `voice.${ext}`, 'zh')
    const text = (res.text || '').trim()
    if (!text) throw new Error('没有识别到有效语音')
    transcribing.value = false
    input.value = text
    await send()
  } catch (err: any) {
    const detail = err?.response?.data?.detail
    showToast(typeof detail === 'string' ? detail : err?.message || '语音识别失败')
  } finally {
    transcribing.value = false
  }
}

/* ===================== 历史会话 ===================== */

const showHistory = ref(false)
const conversations = ref<ConversationSummary[]>([])
const loadingConversations = ref(false)
const loadingDetail = ref(false)

async function openHistory() {
  showHistory.value = true
  loadingConversations.value = true
  try {
    const res = await agentApi.conversations()
    conversations.value = res.conversations || []
  } catch {
    showToast('会话列表加载失败')
    conversations.value = []
  } finally {
    loadingConversations.value = false
  }
}

function newConversation() {
  messages.value = []
  conversationId.value = ''
  input.value = ''
  mentions.value = []
  showAt.value = false
  atQuery.value = ''
  showHistory.value = false
}

async function pickConversation(c: ConversationSummary) {
  if (loadingDetail.value) return
  showHistory.value = false
  loadingDetail.value = true
  try {
    const detail = await agentApi.conversationDetail(c.conversation_id, { limit: 50 })
    conversationId.value = detail.conversation_id || c.conversation_id
    messages.value = (detail.messages || []).map((m, i) => {
      const id = `m-${m.id ?? i}`
      const text = m.text || ''
      if (m.role === 'user') {
        const segments = splitMentionSegments(text, m.mentions || [])
        return {
          id,
          role: 'user' as const,
          text,
          segments: segments.some((s) => s.kind !== 'text') ? segments : undefined,
          mentions: m.mentions as Array<Record<string, unknown>> | undefined,
        }
      }
      return buildAssistant(text, id)
    })
    scrollToBottom()
  } catch {
    showToast('会话加载失败')
  } finally {
    loadingDetail.value = false
  }
}

onBeforeUnmount(() => {
  if (atSearchTimer !== null) window.clearTimeout(atSearchTimer)
  if (mediaRecorder && mediaRecorder.state !== 'inactive') {
    mediaRecorder.ondataavailable = null
    mediaRecorder.onstop = null
    try {
      mediaRecorder.stop()
    } catch {
      /* ignore */
    }
  }
  mediaStream?.getTracks().forEach((track) => track.stop())
  mediaStream = null
})
</script>

<template>
  <div class="agent-page">
    <header class="agent-nav">
      <button type="button" class="nav-btn" aria-label="历史会话" @click="openHistory">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
          <path d="M4 7h16M4 12h16M4 17h16" />
        </svg>
      </button>
      <div class="nav-title">
        <span class="nav-title-text">{{ projectName }}</span>
        <span class="nav-caret">▾</span>
      </div>
      <button type="button" class="nav-btn" aria-label="新对话" @click="newConversation">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
          <path d="M12 5v14M5 12h14" />
        </svg>
      </button>
    </header>

    <!-- 空态：Hero -->
    <section v-if="showHero" class="hero">
      <h1 class="hero-greeting">你好，你想完成哪项工作</h1>
      <p class="hero-subtitle">帮我记录</p>
      <div class="hero-actions">
        <button
          v-for="act in heroActions"
          :key="act"
          type="button"
          class="hero-pill"
          @click="onPill(act)"
        >
          {{ act }}
        </button>
      </div>
    </section>

    <!-- 消息流 -->
    <section v-else class="messages">
      <div v-for="m in messages" :key="m.id" class="msg" :class="m.role">
        <div class="bubble" :class="{ failed: m.failed }">
          <!-- 智能体：结构化 Markdown 块 -->
          <MdBlocks v-if="m.role === 'assistant' && !m.failed && m.blocks?.length" :blocks="m.blocks" />
          <!-- 用户：@ 引用分段（蓝名） -->
          <template v-else-if="m.role === 'user' && m.segments">
            <template v-for="(seg, si) in m.segments" :key="si">
              <span v-if="seg.kind === 'mention'" class="bubble-mention">{{ seg.value }}</span>
              <template v-else>{{ seg.value }}</template>
            </template>
          </template>
          <template v-else>{{ m.text }}</template>
        </div>
        <button v-if="m.failed" type="button" class="retry-btn" @click="retryLast">点击重发</button>
      </div>
      <div v-if="sending" class="msg assistant">
        <div class="bubble typing"><span class="dot" /><span class="dot" /><span class="dot" /></div>
      </div>
      <div v-if="loadingDetail" class="msg assistant">
        <div class="bubble typing">正在加载会话…</div>
      </div>
    </section>

    <footer class="input-bar">
      <div v-if="recording || transcribing" class="record-hint">
        <span v-if="recording" class="rec-dot" />
        {{ recording ? '录音中…点击麦克风结束并发送' : '语音识别中…' }}
      </div>
      <div class="input-card">
        <button
          type="button"
          class="input-icon at-toggle"
          :class="{ active: showAt || mentions.length > 0 }"
          aria-label="引用资料库"
          @click="toggleAtPanel"
        >
          @
        </button>
        <input
          ref="inputEl"
          v-model="input"
          class="input-field"
          type="text"
          placeholder="发消息或按住说话"
          enterkeyhint="send"
          :disabled="sending"
          @keyup.enter="send()"
        />
        <button
          v-if="!input.trim()"
          type="button"
          class="input-icon mic-btn"
          :class="{ recording }"
          :aria-label="recording ? '结束录音' : '语音输入'"
          :disabled="transcribing || sending"
          @click="toggleRecord"
        >
          <span v-if="recording" class="stop-square" />
          <svg v-else viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <rect x="9" y="3" width="6" height="11" rx="3" />
            <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
          </svg>
        </button>
        <button
          type="button"
          class="send-fab"
          :class="{ active: !!input.trim() && !sending && !transcribing }"
          :disabled="sending || transcribing || !input.trim()"
          aria-label="发送"
          @click="send()"
        >
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 19V5M6 11l6-6 6 6" />
          </svg>
        </button>
      </div>
    </footer>

    <!-- @ 引用资料库面板 -->
    <div v-if="showAt" class="at-mask" @click="finishAtPanel" />
    <section v-if="showAt" class="at-panel">
      <header class="at-panel-head">
        <span class="at-panel-title">
          引用资料库{{ mentions.length ? `（已选 ${mentions.length} 项）` : '' }}
        </span>
        <button type="button" class="at-panel-done" @click="finishAtPanel">完成</button>
      </header>

      <div v-if="mentions.length" class="at-selected">
        <button
          v-for="m in mentions"
          :key="m.key"
          type="button"
          class="at-selected-item"
          @click="removeMentionByKey(m.key)"
        >
          <span class="at-selected-icon">{{ m.type === 'kb_folder' ? '📁' : m.type === 'kb_doc' ? '📄' : '🔍' }}</span>
          <span class="at-selected-body">
            <span class="at-selected-name">{{ m.type === 'kb_query' ? `检索：${m.name}` : m.name }}</span>
            <span class="at-selected-sub">
              {{
                m.type === 'kb_folder'
                  ? (m.count ? `整棵子树 · ${m.count} 份` : '空文件夹')
                  : m.type === 'kb_query'
                    ? '按关键词检索'
                    : (m.path || '未分类')
              }}
            </span>
          </span>
          <span class="at-selected-x">×</span>
        </button>
        <span v-if="mentionOverflow" class="at-selected-more">+{{ mentionOverflow }}</span>
      </div>
      <div v-if="mentionsSummary" class="at-scope-hint">{{ mentionsSummary }}</div>

      <input
        v-model="atQuery"
        class="at-search"
        type="search"
        placeholder="搜索资料库：文件夹或文件名"
        enterkeyhint="search"
      />

      <div class="at-list">
        <!-- 空查询：树形目录 -->
        <template v-if="!atQuery">
          <div v-if="atLoading && !atRows.length" class="at-empty">加载中…</div>
          <div v-else-if="atError && !atRows.length" class="at-empty error">{{ atError }}</div>
          <div v-else-if="!atRows.length" class="at-empty">资料库里还没有内容</div>
          <template v-else>
            <div
              v-for="row in atRows"
              :key="row.key"
              class="at-row"
              :style="{ paddingLeft: `${10 + row.depth * 16}px` }"
              @click="onAtRowTap(row)"
            >
              <span class="at-check" :class="{ on: row.checked }" @click.stop="toggleAtCheck(row)">
                {{ row.checked ? '✓' : '' }}
              </span>
              <span
                v-if="row.kind === 'folder'"
                class="at-arrow"
                :class="{ off: !row.hasChildren }"
                @click.stop="row.hasChildren && toggleAtExpand(row)"
              >
                {{ row.expanded ? '▾' : '▸' }}
              </span>
              <span v-else class="at-arrow off" />
              <span class="at-row-icon">{{ row.kind === 'folder' ? '📁' : '📄' }}</span>
              <span class="at-row-main">
                <span class="at-row-name">{{ row.name }}</span>
                <span class="at-row-meta">{{ row.meta }}</span>
              </span>
            </div>
          </template>
        </template>

        <!-- 有搜索词：扁平搜索结果 -->
        <template v-else>
          <div v-if="atError && !atItems.length" class="at-empty error">{{ atError }}</div>
          <div v-else-if="!atItems.length && !atLoading" class="at-empty">
            {{ atAllItems.length ? '已全部选入上方' : '没有更多匹配的资料' }}
          </div>
          <button
            v-for="item in atItems"
            :key="item.key"
            type="button"
            class="at-item"
            @click="applyAtPick(item)"
          >
            <span class="at-item-icon">{{ item.kind === 'folder' ? '📁' : item.kind === 'doc' ? '📄' : '🔍' }}</span>
            <span class="at-item-body">
              <span class="at-item-line">
                <span v-if="item.kbName" class="at-item-kb">{{ item.kbName }}</span>
                <span class="at-item-label">
                  {{
                    item.kind === 'query'
                      ? `按「${item.name}」检索资料库`
                      : item.kind === 'folder'
                        ? item.path
                        : item.name
                  }}
                </span>
              </span>
              <span class="at-item-desc">
                {{
                  item.kind === 'query'
                    ? '不挑具体文件，让智能体在这个关键词上找依据'
                    : item.kind === 'folder'
                      ? (item.count ? `${item.count} 份资料·含子文件夹` : '空文件夹')
                      : (item.path || '未分类')
                }}
              </span>
            </span>
          </button>
          <div v-if="atLoading" class="at-empty">搜索中…</div>
          <button v-if="atHasMore && !atLoading" type="button" class="at-more" @click="loadMoreAt">
            加载更多
          </button>
        </template>
      </div>

      <button type="button" class="at-done-bar" :class="{ active: mentions.length > 0 }" @click="finishAtPanel">
        {{ mentions.length ? `完成（已选 ${mentions.length} 项）` : '完成' }}
      </button>
    </section>

    <!-- 历史会话抽屉 -->
    <van-popup
      v-model:show="showHistory"
      position="left"
      :style="{ width: '78%', height: '100%' }"
      safe-area-inset-top
      safe-area-inset-bottom
    >
      <div class="history">
        <div class="history-head">
          <span class="history-title">历史会话</span>
          <button type="button" class="history-new" @click="newConversation">＋ 新对话</button>
        </div>
        <div v-if="loadingConversations" class="history-empty">加载中…</div>
        <div v-else-if="!conversations.length" class="history-empty">暂无历史会话</div>
        <div v-else class="history-list">
          <button
            v-for="c in conversations"
            :key="c.conversation_id"
            type="button"
            class="history-item"
            :class="{ active: c.conversation_id === conversationId }"
            @click="pickConversation(c)"
          >
            <span class="history-item-title">{{ c.title || '新对话' }}</span>
            <span class="history-item-time">{{ c.updated_at }}</span>
          </button>
        </div>
      </div>
    </van-popup>
  </div>
</template>

<style scoped>
.agent-page {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: calc(100dvh - 56px - env(safe-area-inset-bottom));
  padding: env(safe-area-inset-top) 0 0;
  background: linear-gradient(180deg, #f7f9fb 0%, #eef3f8 100%);
}

/* 透明 nav */
.agent-nav {
  position: sticky;
  top: 0;
  z-index: 5;
  display: flex;
  align-items: center;
  height: 44px;
  padding: 0 8px;
  background: rgba(247, 249, 251, 0.92);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
}
.nav-btn {
  width: 36px;
  height: 36px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: none;
  background: transparent;
  color: #243b55;
  cursor: pointer;
}
.nav-title {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  color: #11131a;
  font-size: 16px;
  font-weight: 600;
}
.nav-caret {
  font-size: 11px;
  color: #8a94a6;
}

/* Hero 空态 */
.hero {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 0 20px 110px;
}
.hero-greeting {
  margin: 0 0 6px;
  font-size: 24px;
  font-weight: 600;
  line-height: 1.5;
  letter-spacing: 1px;
  color: #243b55;
}
.hero-subtitle {
  margin: 0 0 22px;
  font-size: 14px;
  color: #98a2ab;
  line-height: 1.5;
}
.hero-actions {
  display: flex;
  gap: 8px;
}
.hero-pill {
  flex: 1;
  min-width: 0;
  padding: 12px 4px;
  border-radius: 10px;
  background: #ffffff;
  border: 1px solid rgba(17, 19, 26, 0.08);
  box-shadow: 0 1px 6px rgba(22, 38, 74, 0.06);
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  color: #11131a;
  text-align: center;
  cursor: pointer;
  transition: background 0.18s ease, transform 0.12s ease;
}
.hero-pill:active {
  background: #f2f4f7;
  transform: translateY(1px);
}

/* 消息流 */
.messages {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px 14px 150px;
}
.msg {
  display: flex;
  flex-direction: column;
  max-width: 88%;
}
.msg.user {
  align-self: flex-end;
  align-items: flex-end;
}
.msg.assistant {
  align-self: flex-start;
  align-items: flex-start;
  max-width: 92%;
}
.bubble {
  padding: 10px 13px;
  border-radius: 14px;
  font-size: 15px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}
.msg.user .bubble {
  background: linear-gradient(135deg, #3b8cff, #0b5fd0);
  color: #ffffff;
  border-bottom-right-radius: 4px;
}
.msg.assistant .bubble {
  background: #ffffff;
  color: #11131a;
  border: 1px solid rgba(17, 19, 26, 0.06);
  box-shadow: 0 1px 6px rgba(22, 38, 74, 0.05);
  border-bottom-left-radius: 4px;
}
.msg.assistant .bubble.failed {
  color: #c0392b;
  border-color: rgba(192, 57, 43, 0.25);
}
.bubble-mention {
  display: inline;
  color: #0a84ff;
  font-weight: 500;
  word-break: break-all;
}
.retry-btn {
  margin-top: 4px;
  padding: 0;
  border: none;
  background: transparent;
  color: var(--app-primary);
  font-size: 12px;
  cursor: pointer;
}
.bubble.typing {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: #8a94a6;
  font-size: 13px;
}
.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #b3bcc8;
  animation: blink 1.2s infinite ease-in-out;
}
.dot:nth-child(2) {
  animation-delay: 0.2s;
}
.dot:nth-child(3) {
  animation-delay: 0.4s;
}
@keyframes blink {
  0%, 80%, 100% {
    opacity: 0.3;
  }
  40% {
    opacity: 1;
  }
}

/* 底部输入卡 */
.input-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: calc(56px + env(safe-area-inset-bottom));
  padding: 8px 12px;
  background: linear-gradient(180deg, rgba(247, 249, 251, 0), rgba(247, 249, 251, 0.92) 30%);
  z-index: 10;
}
.record-hint {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  margin-bottom: 6px;
  padding: 5px 10px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.94);
  box-shadow: 0 2px 10px rgba(22, 38, 74, 0.1);
  font-size: 12.5px;
  color: #243b55;
}
.rec-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #e5484d;
  animation: blink 1s infinite ease-in-out;
}
.input-card {
  display: flex;
  align-items: center;
  gap: 6px;
  background: #ffffff;
  border: 1px solid rgba(17, 19, 26, 0.08);
  border-radius: 24px;
  box-shadow: 0 2px 12px rgba(22, 38, 74, 0.08);
  padding: 6px 6px 6px 8px;
}
.input-field {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  font-size: 15px;
  color: #11131a;
  line-height: 24px;
}
.input-field::placeholder {
  color: #98a2ab;
}
.input-icon {
  width: 34px;
  height: 34px;
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: #6b7686;
  font-size: 18px;
  font-weight: 500;
  cursor: pointer;
  padding: 0;
}
.input-icon:disabled {
  opacity: 0.45;
}
.at-toggle.active {
  color: #0a84ff;
  background: rgba(10, 132, 255, 0.1);
}
.mic-btn {
  background: #f2f4f7;
  color: #243b55;
}
.mic-btn.recording {
  background: #fde8e8;
  color: #e5484d;
}
.stop-square {
  width: 11px;
  height: 11px;
  border-radius: 2px;
  background: #e5484d;
}
.send-fab {
  width: 36px;
  height: 36px;
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: none;
  border-radius: 50%;
  background: #d8e0e8;
  color: #ffffff;
  cursor: pointer;
  transition: background 0.2s ease;
}
.send-fab.active {
  background: linear-gradient(135deg, #3b8cff, #0b5fd0);
}

/* @ 引用资料库面板 */
.at-mask {
  position: fixed;
  inset: 0;
  z-index: 20;
  background: rgba(17, 19, 26, 0.18);
}
.at-panel {
  position: fixed;
  left: 12px;
  right: 12px;
  bottom: calc(64px + 56px + env(safe-area-inset-bottom));
  z-index: 21;
  height: 52vh;
  max-height: calc(100vh - 140px);
  display: flex;
  flex-direction: column;
  padding: 12px 12px 0;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.99);
  border: 1px solid rgba(17, 19, 26, 0.12);
  box-shadow: 0 12px 32px rgba(10, 46, 92, 0.2);
  box-sizing: border-box;
}
.at-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  flex-shrink: 0;
}
.at-panel-title {
  font-size: 14.5px;
  font-weight: 700;
  color: #11131a;
}
.at-panel-done {
  padding: 5px 12px;
  border: none;
  border-radius: 999px;
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 600;
  color: #ffffff;
  background: #2f3237;
  cursor: pointer;
}
.at-selected {
  display: flex;
  gap: 6px;
  overflow-x: auto;
  flex-shrink: 0;
  padding-bottom: 4px;
}
.at-selected-item {
  flex: none;
  display: flex;
  align-items: center;
  gap: 5px;
  max-width: 220px;
  padding: 5px 8px;
  border: 1px solid rgba(17, 19, 26, 0.08);
  border-radius: 8px;
  background: #f7f9fb;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
}
.at-selected-icon {
  flex: none;
  font-size: 13px;
  line-height: 1;
}
.at-selected-body {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}
.at-selected-name {
  font-size: 12px;
  font-weight: 600;
  color: #11131a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.at-selected-sub {
  font-size: 10px;
  color: #8a94a6;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.at-selected-x {
  flex: none;
  color: #8a94a6;
  font-size: 14px;
  line-height: 1;
}
.at-selected-more {
  flex: none;
  align-self: center;
  font-size: 12px;
  color: #8a94a6;
}
.at-scope-hint {
  flex-shrink: 0;
  margin-bottom: 6px;
  font-size: 11.5px;
  color: #5b6472;
}
.at-search {
  flex-shrink: 0;
  width: 100%;
  height: 36px;
  margin-bottom: 6px;
  padding: 0 10px;
  box-sizing: border-box;
  border: 1px solid rgba(17, 19, 26, 0.1);
  border-radius: 9px;
  background: #f7f9fb;
  font-family: inherit;
  font-size: 13.5px;
  color: #11131a;
  outline: none;
}
.at-search::placeholder {
  color: #98a2ab;
}
.at-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
}
.at-empty {
  padding: 18px 8px;
  text-align: center;
  font-size: 12.5px;
  color: #98a2ab;
}
.at-empty.error {
  color: #c0392b;
}
.at-row {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 9px 6px 9px 10px;
  border-radius: 8px;
  cursor: pointer;
}
.at-row:active {
  background: rgba(234, 243, 255, 0.75);
}
.at-check {
  flex: none;
  width: 17px;
  height: 17px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1.5px solid rgba(17, 19, 26, 0.22);
  border-radius: 4px;
  font-size: 11px;
  font-weight: 700;
  color: #ffffff;
  box-sizing: border-box;
}
.at-check.on {
  background: #2f3237;
  border-color: #2f3237;
}
.at-arrow {
  flex: none;
  width: 14px;
  text-align: center;
  font-size: 11px;
  color: #6b7686;
}
.at-arrow.off {
  visibility: hidden;
}
.at-row-icon {
  flex: none;
  font-size: 13px;
  line-height: 1;
}
.at-row-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}
.at-row-name {
  font-size: 13px;
  color: #11131a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.at-row-meta {
  font-size: 10.5px;
  color: #8a94a6;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.at-item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 10px 6px;
  border: none;
  border-radius: 8px;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
}
.at-item:active {
  background: rgba(234, 243, 255, 0.92);
}
.at-item-icon {
  width: 22px;
  height: 22px;
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  line-height: 1;
}
.at-item-body {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  flex: 1;
}
.at-item-line {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}
.at-item-kb {
  flex-shrink: 0;
  max-width: 100px;
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 10px;
  color: #0060df;
  background: rgba(47, 50, 55, 0.08);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.at-item-label {
  font-size: 13.5px;
  font-weight: 600;
  color: #11131a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.at-item-desc {
  font-size: 11px;
  color: #8a94a6;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.at-more {
  display: block;
  width: 100%;
  padding: 8px 0;
  border: none;
  background: transparent;
  font-family: inherit;
  font-size: 12.5px;
  color: #3b8cff;
  cursor: pointer;
}
.at-done-bar {
  flex-shrink: 0;
  align-self: stretch;
  height: 42px;
  margin: 6px -12px 0;
  border: none;
  border-radius: 0 0 13px 13px;
  font-family: inherit;
  font-size: 14px;
  font-weight: 600;
  color: #8a94a6;
  background: rgba(234, 243, 255, 0.9);
  cursor: pointer;
}
.at-done-bar.active {
  color: #ffffff;
  background: #2f3237;
}

/* 历史会话抽屉 */
.history {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: #ffffff;
}
.history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 14px 10px;
  border-bottom: 1px solid rgba(17, 19, 26, 0.06);
}
.history-title {
  font-size: 15px;
  font-weight: 600;
  color: #11131a;
}
.history-new {
  border: none;
  background: transparent;
  color: var(--app-primary);
  font-size: 13px;
  cursor: pointer;
}
.history-empty {
  padding: 24px 14px;
  color: #98a2ab;
  font-size: 13px;
  text-align: center;
}
.history-list {
  flex: 1;
  overflow-y: auto;
  padding: 6px;
}
.history-item {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  width: 100%;
  padding: 10px 10px;
  border: none;
  border-radius: 10px;
  background: transparent;
  text-align: left;
  cursor: pointer;
}
.history-item:active {
  background: #f2f4f7;
}
.history-item.active {
  background: rgba(25, 137, 250, 0.1);
}
.history-item-title {
  font-size: 14px;
  color: #11131a;
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  word-break: break-word;
}
.history-item-time {
  font-size: 11px;
  color: #98a2ab;
}
</style>
