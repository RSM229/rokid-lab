/**
 * 工作台 Markdown 块级解析器（移植自小程序 utils/markdown-blocks.ts + utils/markdown.ts + pages/agent/text.ts）
 * 确定性、无 HTML、无第三方依赖；只支持渲染所需子集：
 * 标题、段落、列表（最多两层）、表格、代码块、引用、分隔线。
 * 解析失败时保留原文段落，不丢内容。
 */

export interface MdInline {
  text: string
  bold?: boolean
  code?: boolean
  cite?: boolean
}

export interface MdListItem {
  segments: MdInline[]
  depth: number
}

export type MdBlock =
  | { type: 'heading'; level: number; segments: MdInline[] }
  | { type: 'paragraph'; segments: MdInline[] }
  | { type: 'list'; ordered: boolean; items: MdListItem[] }
  | { type: 'table'; header: MdInline[][]; rows: MdInline[][][] }
  | { type: 'code'; lang: string; text: string }
  | { type: 'quote'; segments: MdInline[] }
  | { type: 'hr' }

function parseInline(text: string): MdInline[] {
  const segments: MdInline[] = []
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\[\[[0-9]+\]\]|\[[^\]]+\]\([^)]*\))/g
  let last = 0
  for (const match of text.matchAll(pattern)) {
    const start = match.index ?? 0
    if (start > last) segments.push({ text: text.slice(last, start) })
    const raw = match[0]
    if (raw.startsWith('**')) segments.push({ text: raw.slice(2, -2), bold: true })
    else if (raw.startsWith('`')) segments.push({ text: raw.slice(1, -1), code: true })
    else if (raw.startsWith('[[')) segments.push({ text: raw, cite: true })
    else {
      const label = raw.replace(/^\[([^\]]+)\]\([^)]*\)$/, '$1')
      segments.push({ text: label })
    }
    last = start + raw.length
  }
  if (last < text.length) segments.push({ text: text.slice(last) })
  return segments.filter((item) => item.text.length > 0)
}

function hasPipe(line: string): boolean {
  let escaped = false
  for (const char of line) {
    if (char === '\\' && !escaped) {
      escaped = true
      continue
    }
    if (char === '|' && !escaped) return true
    escaped = false
  }
  return false
}

function splitRow(line: string): string[] {
  let text = line.trim()
  if (text.startsWith('|')) text = text.slice(1)
  if (text.endsWith('|') && !text.endsWith('\\|')) text = text.slice(0, -1)
  const cells: string[] = []
  let current = ''
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index]
    if (char === '\\' && text[index + 1] === '|') {
      current += '|'
      index += 1
      continue
    }
    if (char === '|') {
      cells.push(current.trim())
      current = ''
      continue
    }
    current += char
  }
  cells.push(current.trim())
  return cells
}

function isSeparator(line: string): boolean {
  if (!hasPipe(line)) return false
  const cells = splitRow(line)
  return cells.length > 0 && cells.every((cell) => /^:?-{3,}:?$/.test(cell.trim()))
}

function isTableStart(lines: string[], index: number): boolean {
  return index + 1 < lines.length && hasPipe(lines[index]) && isSeparator(lines[index + 1])
}

function isHeading(line: string): boolean {
  return /^\s*#{1,6}\s+/.test(line)
}

function isHr(line: string): boolean {
  return /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(line)
}

function listMarker(line: string): { ordered: boolean; content: string; depth: number } | null {
  const match = /^(\s*)([-*+]|\d+\.)\s+(.*)$/.exec(line)
  if (!match) return null
  return {
    ordered: /\d/.test(match[2]),
    content: match[3],
    depth: Math.min(1, Math.floor(match[1].length / 2)),
  }
}

export function parseMarkdown(markdown: string): MdBlock[] {
  const lines = String(markdown || '').replace(/\r\n/g, '\n').split('\n')
  const blocks: MdBlock[] = []
  let index = 0

  while (index < lines.length) {
    const line = lines[index]
    if (!line.trim()) {
      index += 1
      continue
    }

    if (/^\s*```/.test(line)) {
      const lang = line.trim().replace(/^```/, '').trim()
      const body: string[] = []
      index += 1
      while (index < lines.length && !/^\s*```/.test(lines[index])) {
        body.push(lines[index])
        index += 1
      }
      if (index < lines.length) index += 1
      blocks.push({ type: 'code', lang, text: body.join('\n') })
      continue
    }

    const heading = /^\s*(#{1,6})\s+(.*)$/.exec(line)
    if (heading) {
      blocks.push({ type: 'heading', level: heading[1].length, segments: parseInline(heading[2].trim()) })
      index += 1
      continue
    }

    if (isTableStart(lines, index)) {
      const header = splitRow(line).map(parseInline)
      index += 2
      const rows: MdInline[][][] = []
      while (index < lines.length && lines[index].trim() && hasPipe(lines[index])) {
        const cells = splitRow(lines[index])
        const normalized = Array.from({ length: header.length }, (_, cellIndex) =>
          parseInline(cells[cellIndex] || ''),
        )
        rows.push(normalized)
        index += 1
      }
      blocks.push({ type: 'table', header, rows })
      continue
    }

    const marker = listMarker(line)
    if (marker) {
      const ordered = marker.ordered
      const items: MdListItem[] = []
      while (index < lines.length) {
        const current = listMarker(lines[index])
        if (!current) break
        if (current.depth === 0 && current.ordered !== ordered) break
        items.push({ segments: parseInline(current.content), depth: current.depth })
        index += 1
      }
      blocks.push({ type: 'list', ordered, items })
      continue
    }

    if (/^\s*>/.test(line)) {
      const quoted: string[] = []
      while (index < lines.length && /^\s*>/.test(lines[index])) {
        quoted.push(lines[index].replace(/^\s*>\s?/, ''))
        index += 1
      }
      blocks.push({ type: 'quote', segments: parseInline(quoted.join('\n')) })
      continue
    }

    if (isHr(line)) {
      blocks.push({ type: 'hr' })
      index += 1
      continue
    }

    const paragraph: string[] = []
    while (index < lines.length) {
      const current = lines[index]
      if (!current.trim()) break
      if (
        paragraph.length &&
        (isHeading(current) ||
          isTableStart(lines, index) ||
          listMarker(current) ||
          /^\s*>/.test(current) ||
          /^\s*```/.test(current) ||
          isHr(current))
      ) {
        break
      }
      paragraph.push(current.trim())
      index += 1
    }
    blocks.push({ type: 'paragraph', segments: parseInline(paragraph.join('\n')) })
  }

  return blocks
}

/* ===================== 文本清洗（同小程序 utils/markdown.ts / pages/agent/text.ts） ===================== */

/**
 * 清洗后端返回的 Markdown 文本，使其在纯文本兜底展示时更可读：
 * 去掉标题/加粗/列表/分隔线等标记，并压缩连续空行。
 */
export function cleanMarkdown(text: string): string {
  if (!text) return text
  let s = text
  s = s.replace(/```([\s\S]*?)```/g, (_, code: string) =>
    code.replace(/^[a-zA-Z0-9_+-]+\n/, '').replace(/```/g, ''),
  )
  s = s.replace(/`([^`]*)`/g, '$1')
  s = s.replace(/^[ \t]*#{1,6}[ \t]+/gm, '')
  s = s.replace(/\*\*\*(.*?)\*\*\*/g, '$1')
  s = s.replace(/___(.*?)___/g, '$1')
  s = s.replace(/\*\*(.*?)\*\*/g, '$1')
  s = s.replace(/__(.*?)__/g, '$1')
  s = s.replace(/\*(.*?)\*/g, '$1')
  s = s.replace(/~~(.*?)~~/g, '$1')
  s = s.replace(/^[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*$/gm, '')
  s = s.replace(/^[ \t]*[-*+][ \t]+/gm, '')
  s = s.replace(/^[ \t]*\d+\.[ \t]+/gm, '')
  s = s.replace(/^[ \t]*>[ \t]?/gm, '')
  s = s.replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
  s = s.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
  s = s.replace(/[ \t]*\n[ \t]*\n[ \t\n]*/g, '\n')
  s = s.replace(/^[ \t]+|[ \t]+$/gm, '')
  return s.trim()
}

/** 正则字面量转义（引用名里可能带括号/点号等） */
export function escapeRe(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/**
 * 统一清理「AI 输出把角标/标点拆行」造成的排版残留（移植自 pages/agent/text.ts）：
 * A. 任何行不许以角标 [[n]] 开头（行首角标挪到上一行末尾）
 * B. 任何行不许只剩标点、或只剩角标（并回上一行）
 */
export function normalizeCiteArtifacts(text: string): string {
  const CITE_ONLY = /^(?:\[\[\d{1,3}\]\][ \t]*)+$/
  const PUNCT_ONLY = /^[。，；：、！？…—－·•°º。）》】」』"'`\s]+$/
  const PUNCT_START = /^[。，；：、！？…—－·•°º）》】」』]/
  const CITE_LEADING = /^[ \t]*(?:\[\[\d{1,3}\]\][ \t]*)+/
  const ORPHAN_SYMBOL = /^[°º·•]+$/
  const lines = text.split('\n')
  const out: string[] = []
  const lastNonEmpty = () => {
    let p = out.length - 1
    while (p >= 0 && out[p].trim() === '') p--
    return p
  }
  const appendToPrev = (piece: string, joiner = ' ') => {
    const p = lastNonEmpty()
    if (p < 0) return false
    out[p] = out[p].replace(/[ \t]+$/, '') + joiner + piece
    return true
  }
  for (const raw of lines) {
    let line = raw.replace(/[ \t]+$/, '')
    const wasNonEmpty = line.trim() !== ''
    const lead = CITE_LEADING.exec(line)
    if (lead) {
      if (appendToPrev(lead[0].replace(/[ \t]+/g, ''))) {
        line = line.slice(lead[0].length)
      } else {
        line = line.replace(CITE_LEADING, '')
      }
    }
    if (wasNonEmpty && line.trim() === '') continue
    const trimmed = line.trim()
    if (trimmed && ORPHAN_SYMBOL.test(trimmed)) continue
    if (trimmed && CITE_ONLY.test(trimmed)) {
      if (appendToPrev(trimmed.replace(/[ \t]+/g, ''))) continue
    } else if (trimmed && (PUNCT_ONLY.test(trimmed) || PUNCT_START.test(trimmed))) {
      if (appendToPrev(trimmed, '')) continue
    }
    out.push(line)
  }
  return out.join('\n').replace(/\n{3,}/g, '\n\n')
}

/** [[n]] → 上标数字（¹ ² ³ …） */
const SUPERSCRIPT_DIGITS = ['⁰', '¹', '²', '³', '⁴', '⁵', '⁶', '⁷', '⁸', '⁹']
export function citeToSuperscript(num: string): string {
  return num
    .split('')
    .map((d) => SUPERSCRIPT_DIGITS[Number(d)] ?? d)
    .join('')
}

export const CITE_MARK_RE = /\[\[(\d{1,3})\]\]/g

/* ===================== @ 引用分段（移植自 pages/agent/mention.ts） ===================== */

export interface MentionLike {
  name?: string
}

export interface MentionSegment {
  kind: 'text' | 'mention'
  value: string
  token?: string
}

/** 引用 token 的显示名：@[资料库 监理日志] → 监理日志 */
export function mentionDisplayName(token: string): string {
  const inner = token.replace(/^@\[资料库(?:检索)?\s*/, '').replace(/\]$/, '')
  return inner.trim()
}

/** 把消息文本切成「普通文字 / 引用」片段，供气泡渲染 */
export function splitMentionSegments(rawText: string, mentions?: MentionLike[]): MentionSegment[] {
  const text = normalizeCiteArtifacts(rawText).replace(CITE_MARK_RE, (_m, d: string) =>
    citeToSuperscript(d),
  )
  const segments: MentionSegment[] = []
  const names = (mentions || [])
    .map((m) => m.name)
    .filter((n): n is string => Boolean(n && n.trim()))
    .sort((a, b) => b.length - a.length)
  const alternatives = ['@\\[资料库(?:检索)?\\s[^\\]]*\\]']
  if (names.length) alternatives.push(`@?(?:${names.map(escapeRe).join('|')})`)
  const re = new RegExp(alternatives.join('|'), 'g')
  let cursor = 0
  for (const match of text.matchAll(re)) {
    const start = match.index ?? 0
    if (start > cursor) segments.push({ kind: 'text', value: text.slice(cursor, start) })
    const raw = match[0]
    if (raw.startsWith('@[')) {
      segments.push({ kind: 'mention', value: mentionDisplayName(raw), token: raw })
    } else {
      const name = raw.replace(/^@/, '')
      segments.push({ kind: 'mention', value: name, token: `@[资料库 ${name}]` })
    }
    cursor = start + raw.length
  }
  if (cursor < text.length) segments.push({ kind: 'text', value: text.slice(cursor) })
  return segments
}
