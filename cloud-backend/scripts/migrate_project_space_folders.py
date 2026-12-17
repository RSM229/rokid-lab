"""项目空间去成员文件夹迁移（2026-12-14 双空间改造）。

背景
----
旧口径：项目资料库根下每个在岗成员一个文件夹（kb_folders.owner_id 非空），
生成的文书落在 `<成员>/工作记录与表单/<类型>`。这样项目空间变成"所有人文件的总和"。

新口径：项目空间 = 项目工作空间，按业务分类组织，成员只决定可见/可写。
本脚本把成员文件夹下的文档改挂到根下的同名业务分类，删除成员文件夹。

支持两种线上形态
----------------
形态 A（kb19/kb20）：成员文件夹直接在根下，owner_id 非空。
形态 B（kb21/kb23/kb24）：多一层名为「成员文件夹」的包壳（owner_id 为 NULL），
                         真正的成员文件夹在它下面。脚本会把成员根提升到根后再迁移，
                         最后删掉空包壳。

设计
----
- 幂等：重复执行结果一致（成员文件夹不存在时跳过）
- 可回滚：--backup 生成 JSON 快照，--rollback 从快照恢复
- 不丢数据：只改 knowledge_documents.folder_id，不删文档行、不动磁盘文件
- 同名合并：根下已有同名分类时复用；否则把该分类提升到根
- dry-run：--dry-run 只打印将要发生的变更，不写库

用法
----
    python scripts/migrate_project_space_folders.py --dry-run
    python scripts/migrate_project_space_folders.py --backup backup.json --apply
    python scripts/migrate_project_space_folders.py --rollback backup.json

需要设置 DATABASE_URL 环境变量（指向目标库）。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import async_session  # noqa: E402

# 导入全部模型：kb_folders.owner_id / knowledge_documents.uploader_id 都有指向
# users.id 的外键，SQLAlchemy 需要 users 表在 metadata 里才能解析关系。
from app.models import (  # noqa: E402,F401
    user, project, document, hazard, ledger, image, rectification,
    regulation_chunk, organization, work_record, task_assignment,
    knowledge_graph, miniprogram, document_signoff, signature,
    inspection_session, video, acceptance_template, archive,
    wechat_subscription, regulation_version, notification, knowledge_base,
)
from app.models.knowledge_base import KbFolder, KnowledgeDocument  # noqa: E402

# 形态 B 的包壳目录名（历史迁移遗留）
WRAPPER_NAME = "成员文件夹"


async def folder_children(db: AsyncSession, folder_id: int) -> list[KbFolder]:
    return list((
        await db.execute(
            select(KbFolder).where(KbFolder.parent_id == folder_id)
        )
    ).scalars().all())


async def all_folders(db: AsyncSession, kb_id: int) -> list[KbFolder]:
    return list((
        await db.execute(select(KbFolder).where(KbFolder.kb_id == kb_id))
    ).scalars().all())


async def collect_member_roots(db: AsyncSession, kb_id: int) -> tuple[list[KbFolder], KbFolder | None]:
    """返回（成员根列表, 包壳或None）。

    成员根 = owner_id 非空的文件夹。包壳 = 根下名为「成员文件夹」且 owner_id 为空、
    且其子节点里有 owner_id 非空节点的目录。
    """
    roots = await all_folders(db, kb_id)
    by_id = {row.id: row for row in roots}
    members = [row for row in roots if row.owner_id is not None]
    wrapper = None
    for row in roots:
        if row.parent_id is None and row.name == WRAPPER_NAME and row.owner_id is None:
            if any(child.parent_id == row.id and child.owner_id is not None for child in roots):
                wrapper = row
                break
    return members, wrapper


async def make_snapshot(db: AsyncSession, kb_id: int) -> dict:
    """记录迁移前的文件夹结构与文档归属，供回滚使用。"""
    rows = await all_folders(db, kb_id)
    doc_rows = (await db.execute(
        select(KnowledgeDocument.id, KnowledgeDocument.folder_id).where(
            KnowledgeDocument.kb_id == kb_id
        )
    )).all()
    return {
        "kb_id": kb_id,
        "folders": [
            {
                "id": row.id,
                "parent_id": row.parent_id,
                "name": row.name,
                "owner_id": row.owner_id,
                "sort_order": row.sort_order,
                "is_preset": bool(row.is_preset),
                "is_pinned": bool(row.is_pinned),
            }
            for row in rows
        ],
        "doc_folder_ids": {str(doc_id): folder_id for doc_id, folder_id in doc_rows},
    }


class TargetIndex:
    """根下同名节点的内存索引。

    提升/合并会改动 parent_id，但未 flush 前数据库查不到新结构；
    若直接靠 SQL 找同名目标，会把 7 个成员根的「工作记录与表单」各自独立提升，
    根下出现 7 个同名目录。这里用内存索引保证同名合并。
    """

    def __init__(self) -> None:
        # (parent_id, name) -> 目标节点
        self._map: dict[tuple[int | None, str], KbFolder] = {}

    def seed(self, folders: list[KbFolder]) -> None:
        for row in folders:
            if row.owner_id is None:
                self._map.setdefault((row.parent_id, row.name), row)

    def find(self, parent_id: int | None, name: str, exclude_id: int) -> KbFolder | None:
        hit = self._map.get((parent_id, name))
        if hit is not None and hit.id != exclude_id:
            return hit
        return None

    def register(self, parent_id: int | None, name: str, node: KbFolder) -> None:
        self._map[(parent_id, name)] = node

    def unregister(self, node_id: int) -> None:
        for key, value in list(self._map.items()):
            if value.id == node_id:
                self._map.pop(key, None)


async def _find_twin(db: AsyncSession, kb_id: int, parent_id: int | None, name: str, exclude_id: int) -> KbFolder | None:
    """在指定父级下找同名且非成员文件夹的节点（合并目标）。供无索引场景使用。"""
    return (
        await db.execute(
            select(KbFolder).where(
                KbFolder.kb_id == kb_id,
                KbFolder.parent_id.is_(None) if parent_id is None else KbFolder.parent_id == parent_id,
                KbFolder.name == name,
                KbFolder.owner_id.is_(None),
                KbFolder.id != exclude_id,
            )
        )
    ).scalars().first()


async def _merge_subtree(
    db: AsyncSession, kb_id: int, source: KbFolder, target: KbFolder,
    dry: bool, index: TargetIndex,
) -> int:
    """把 source 子树并入 target：同名子目录递归合并，文档改挂，最后删 source。返回改挂文档数。"""
    moved = 0
    for child in await folder_children(db, source.id):
        twin = index.find(target.id, child.name, child.id)
        if twin is None:
            if not dry:
                child.parent_id = target.id
            index.register(target.id, child.name, child)
        else:
            moved += await _merge_subtree(db, kb_id, child, twin, dry, index)
    if dry:
        count = (await db.execute(
            select(KnowledgeDocument.id).where(KnowledgeDocument.folder_id == source.id)
        )).all()
        moved += len(count)
    else:
        result = await db.execute(
            update(KnowledgeDocument)
            .where(KnowledgeDocument.folder_id == source.id)
            .values(folder_id=target.id)
        )
        moved += result.rowcount or 0
        await db.execute(delete(KbFolder).where(KbFolder.id == source.id))
    index.unregister(source.id)
    return moved


async def apply_kb(db: AsyncSession, kb_id: int, dry: bool = False) -> dict:
    """把该库所有成员文件夹的内容提升到根下同名分类，并清掉空包壳。"""
    members, wrapper = await collect_member_roots(db, kb_id)
    if not members and not wrapper:
        return {"kb_id": kb_id, "member_roots": 0, "folders_deleted": 0, "docs_moved": 0, "wrapper_removed": False}

    snapshot = None if dry else await make_snapshot(db, kb_id)
    moved = 0
    deleted = 0

    # 根下同名索引：成员根的「工作记录与表单」「我的文件」必须合并成一份，
    # 否则 7 个成员根会在根下堆出 7 个同名目录。
    index = TargetIndex()
    index.seed(await all_folders(db, kb_id))
    if wrapper is not None:
        index.unregister(wrapper.id)

    # 1) 拆包壳：包壳下的成员根提升到根
    if wrapper is not None:
        for child in await folder_children(db, wrapper.id):
            if dry:
                print(f"  [dry] 拆包壳：提升 {child.name}(id={child.id}) 到根")
            else:
                child.parent_id = None
        if dry:
            print(f"  [dry] 待删除包壳 {wrapper.name}(id={wrapper.id})")
        else:
            await db.execute(delete(KbFolder).where(KbFolder.id == wrapper.id))
        deleted += 1

    # 2) 逐个成员根：子目录按同名合并到根，文档改挂
    for root in members:
        for child in await folder_children(db, root.id):
            twin = index.find(None, child.name, child.id)
            if twin is None:
                if dry:
                    print(f"  [dry] 提升 {child.name}(id={child.id}) 到根（来自成员根 {root.name}）")
                else:
                    child.parent_id = None
                index.register(None, child.name, child)
            else:
                if dry:
                    print(f"  [dry] 合并 {child.name}(id={child.id}) → 根下同名(id={twin.id})")
                moved += await _merge_subtree(db, kb_id, child, twin, dry, index)
        if dry:
            count = (await db.execute(
                select(KnowledgeDocument.id).where(KnowledgeDocument.folder_id == root.id)
            )).all()
            moved += len(count)
            print(f"  [dry] 待删除成员根 {root.name}(id={root.id})")
        else:
            result = await db.execute(
                update(KnowledgeDocument)
                .where(KnowledgeDocument.folder_id == root.id)
                .values(folder_id=None)
            )
            moved += result.rowcount or 0
            await db.execute(delete(KbFolder).where(KbFolder.id == root.id))
        index.unregister(root.id)
        deleted += 1

    if dry:
        await db.rollback()
    else:
        await db.commit()
    return {
        "kb_id": kb_id,
        "member_roots": len(members),
        "folders_deleted": deleted,
        "docs_moved": moved,
        "wrapper_removed": wrapper is not None,
        "snapshot": snapshot,
    }


async def verify_kb(db: AsyncSession, kb_id: int) -> dict:
    """迁移后完整性校验：文档不能指向不存在的文件夹，根下不能有同名目录。"""
    folders = await all_folders(db, kb_id)
    folder_ids = {row.id for row in folders}
    orphans = (await db.execute(
        select(KnowledgeDocument.id, KnowledgeDocument.folder_id).where(
            KnowledgeDocument.kb_id == kb_id,
            KnowledgeDocument.folder_id.is_not(None),
        )
    )).all()
    orphan_docs = [(doc_id, fid) for doc_id, fid in orphans if fid not in folder_ids]
    # 根下同名检查
    root_names: dict[str, int] = {}
    duplicates: list[str] = []
    for row in folders:
        if row.parent_id is None:
            root_names[row.name] = root_names.get(row.name, 0) + 1
    duplicates = [name for name, count in root_names.items() if count > 1]
    # 残留成员根
    remaining_members = [row.name for row in folders if row.owner_id is not None]
    return {
        "kb_id": kb_id,
        "orphan_docs": orphan_docs,
        "duplicate_root_names": duplicates,
        "remaining_member_roots": remaining_members,
        "total_docs": len(orphans),
        "total_folders": len(folders),
    }


async def rollback_kb(db: AsyncSession, snapshot: dict) -> None:
    """从快照恢复文件夹结构与文档归属。"""
    kb_id = snapshot["kb_id"]
    folders = snapshot["folders"]
    id_map: dict[int, int] = {}
    remaining = list(folders)
    while remaining:
        progressed = False
        for row in list(remaining):
            old_parent = row["parent_id"]
            if old_parent is not None and old_parent not in id_map:
                continue
            existing = await db.get(KbFolder, row["id"])
            if existing is None:
                db.add(KbFolder(
                    id=row["id"], kb_id=kb_id,
                    parent_id=id_map.get(old_parent) if old_parent is not None else None,
                    name=row["name"], owner_id=row["owner_id"],
                    sort_order=row["sort_order"],
                    is_preset=bool(row["is_preset"]), is_pinned=bool(row["is_pinned"]),
                ))
            id_map[row["id"]] = row["id"]
            remaining.remove(row)
            progressed = True
        if not progressed:
            raise RuntimeError("回滚失败：文件夹父子关系存在环，请人工检查快照")
    await db.flush()
    for doc_id_str, folder_id in snapshot["doc_folder_ids"].items():
        await db.execute(
            update(KnowledgeDocument)
            .where(KnowledgeDocument.id == int(doc_id_str))
            .values(folder_id=folder_id)
        )
    await db.commit()


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", help="快照输出路径（--apply 时写入，--rollback 时读取）")
    parser.add_argument("--apply", action="store_true", help="执行迁移")
    parser.add_argument("--dry-run", action="store_true", help="只打印将发生的变更，不写库")
    parser.add_argument("--rollback", action="store_true", help="从快照回滚")
    parser.add_argument("--kb-id", type=int, help="只处理指定库（默认全部共享库）")
    args = parser.parse_args()
    modes = [args.apply, args.dry_run, args.rollback]
    if sum(modes) != 1:
        parser.error("必须且只能指定 --apply / --dry-run / --rollback 之一")

    if args.rollback:
        if not args.backup or not Path(args.backup).exists():
            parser.error("--rollback 需要 --backup 指向存在的快照文件")
        data = json.loads(Path(args.backup).read_text(encoding="utf-8"))
        async with async_session() as db:
            for snapshot in data["snapshots"]:
                await rollback_kb(db, snapshot)
                print(f"已回滚 kb_id={snapshot['kb_id']}")
        return

    snapshots = []
    async with async_session() as db:
        # 只处理共享库（个人库没有成员文件夹结构，且不应被改）
        from app.models.knowledge_base import KnowledgeBase
        stmt = select(KnowledgeBase.id).where(
            KnowledgeBase.kb_type == "shared",
            KnowledgeBase.is_builtin.is_(False),
        )
        if args.kb_id:
            stmt = stmt.where(KnowledgeBase.id == args.kb_id)
        kb_ids = (await db.execute(stmt)).scalars().all()
        for kb_id in kb_ids:
            print(f"处理 kb_id={kb_id}")
            result = await apply_kb(db, kb_id, dry=args.dry_run)
            if result["member_roots"] or result["wrapper_removed"]:
                print(f"  → 成员根 {result['member_roots']}，删除文件夹 {result['folders_deleted']}，"
                      f"改挂文档 {result['docs_moved']}，拆包壳 {result['wrapper_removed']}")
                if result.get("snapshot"):
                    snapshots.append(result["snapshot"])
            else:
                print("  → 无需迁移")

        # 迁移后完整性校验（apply 模式）
        if args.apply:
            print("\n=== 迁移后校验 ===")
            for kb_id in kb_ids:
                check = await verify_kb(db, kb_id)
                flags = []
                if check["orphan_docs"]:
                    flags.append(f"孤儿文档 {len(check['orphan_docs'])} 份！")
                if check["duplicate_root_names"]:
                    flags.append(f"根下同名目录 {check['duplicate_root_names']}！")
                if check["remaining_member_roots"]:
                    flags.append(f"残留成员根 {check['remaining_member_roots']}！")
                status = "OK" if not flags else " / ".join(flags)
                print(f"kb_id={kb_id}: 文档 {check['total_docs']}，文件夹 {check['total_folders']} → {status}")

    if args.apply and args.backup:
        Path(args.backup).write_text(
            json.dumps({"created_at": datetime.now().isoformat(), "snapshots": snapshots},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"快照已写入 {args.backup}")


if __name__ == "__main__":
    asyncio.run(main())
