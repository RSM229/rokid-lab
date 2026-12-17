/**
 * 知识库接口封装（供工作台 @ 引用面板使用；对齐小程序 pages/agent 的 /kb/* 调用链）
 * - GET  /kb/project-archive → 项目归档库（无项目时失败，回退个人库）
 * - GET  /kb/mine → 个人主库
 * - GET  /kb/{id}/folders → 文件夹树
 * - GET  /kb/{id}/documents?folder_id= → 某文件夹下文档
 * - GET  /kb/search?q=&offset=&limit=&project_id= → 跨库混排搜索（空 q 返回 browse 三段）
 * - POST /kb/mention-stats → 引用使用上报（fire-and-forget）
 */
import http from './client'

export interface KbFolderNode {
  id: number
  name: string
  parent_id: number | null
  count?: number
  children?: KbFolderNode[]
}

export interface KbDocLite {
  id: number
  name: string
}

export interface KbSearchItem {
  kind?: 'folder' | 'doc'
  id: number
  kb_id: number
  kb_name?: string
  name: string
  path?: string
  count?: number
  folder_path?: string
  score?: number
}

export interface KbSearchResponse {
  mode?: 'search' | 'browse'
  query?: string
  kb_ids?: number[]
  folders?: KbSearchItem[]
  documents?: KbSearchItem[]
  recent?: KbSearchItem[]
  popular?: KbSearchItem[]
  has_more?: boolean
  total_folders?: number
  total_documents?: number
}

export interface MentionStatItem {
  kb_id: number
  target_type: 'folder' | 'doc'
  target_id: number
}

export const kbApi = {
  mine: () => http.get<{ id: number; name?: string }>('/kb/mine', { timeout: 15_000 }),

  projectArchive: () =>
    http.get<{ id?: number; name?: string }>('/kb/project-archive', { timeout: 15_000 }),

  folders: (kbId: number) =>
    http.get<{ items: KbFolderNode[] }>(`/kb/${kbId}/folders`, { timeout: 15_000 }),

  documents: (kbId: number, folderId?: number) =>
    http.get<{ items: KbDocLite[] }>(`/kb/${kbId}/documents`, {
      params: folderId === undefined ? undefined : { folder_id: folderId },
      timeout: 15_000,
    }),

  search: (q: string, offset = 0, limit = 20, projectId?: number) =>
    http.get<KbSearchResponse>('/kb/search', {
      params: { q, offset, limit, project_id: projectId || undefined },
      timeout: 15_000,
    }),

  mentionStats: (items: MentionStatItem[]) =>
    http.post<{ written: number }>('/kb/mention-stats', { items }, { timeout: 5_000 }),
}
