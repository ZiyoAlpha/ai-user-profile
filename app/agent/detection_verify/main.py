"""
档案一致性检测二次验证 Main 入口

读取 detection 结果文件和信息点数据，对非"完全一致"的结果进行二次验证。
"""

import asyncio
import copy
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from loguru import logger

from app.agent.detection_verify.schema import (
    CorrectedDetectionResult,
    UserVerificationResult,
)
from app.schema.infomation_points import InfoPoint

# 确保以项目根目录运行
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "app" / "data" / "detection_3.13"

# 并发控制
CONCURRENCY = 5


# ---------------------------------------------------------------------------
# 数据加载
# ---------------------------------------------------------------------------


def load_detection_results(result_path: Path) -> list[dict]:
    """加载detection结果文件"""
    with open(result_path, "r", encoding="utf-8") as f:
        results = json.load(f)
    logger.info("加载detection结果: {}，共 {} 条", result_path.name, len(results))
    return results


def load_info_points_by_user(csv_path: Path) -> dict[str, list[dict]]:
    """
    读取信息点 CSV，按 user_id 聚合，每条记录解析 elem 字段（JSON 字符串）。

    返回 {user_id: [elem_dict, ...]}
    """
    df = pd.read_csv(csv_path)
    result: dict[str, list[dict]] = {}
    for _, row in df.iterrows():
        uid = str(row["user_id"])
        try:
            elem = json.loads(row["elem"])
        except (json.JSONDecodeError, TypeError):
            logger.warning("user_id={} 的信息点 JSON 解析失败，跳过该条", uid)
            continue
        result.setdefault(uid, []).append(elem)
    logger.info("信息点加载完成，共 {} 个用户", len(result))
    return result


def load_sample_data(sample_path: Path) -> dict[str, list[dict]]:
    """
    从 sample JSON 文件加载信息点数据。

    返回 {user_id: [info_point_dict, ...]}
    """
    with open(sample_path, "r", encoding="utf-8") as f:
        samples = json.load(f)

    info_map: dict[str, list[dict]] = {}
    for sample in samples:
        uid = str(sample["user_id"])
        info_map[uid] = sample.get("info_points", [])

    logger.info("从样本文件加载完成，共 {} 个用户", len(samples))
    return info_map


# ---------------------------------------------------------------------------
# 单用户验证
# ---------------------------------------------------------------------------


async def verify_user(
    user_id: str,
    detection_result: dict,
    info_point_dicts: list[dict],
    semaphore: asyncio.Semaphore,
) -> dict:
    """对单个用户执行二次验证，返回结构化结果 dict。"""
    from app.agent.detection_verify.agent import verification_graph

    async with semaphore:
        # 解析信息点
        info_points: list[InfoPoint] = []
        for d in info_point_dicts:
            try:
                info_points.append(InfoPoint(**d))
            except Exception:
                logger.warning("user_id={} 的信息点字段不全，跳过", user_id)
                pass

        # 获取原始结论和冲突
        original_conclusion = detection_result.get("result", {}).get("conclusion", "")
        original_conflicts = detection_result.get("result", {}).get("factual_conflicts", [])

        # 如果是"完全一致"或冲突为空，跳过验证
        if original_conclusion == "完全一致" or not original_conflicts:
            return {
                "user_id": user_id,
                "skipped": True,
                "reason": "原始结论为完全一致或无冲突，无需验证",
                "original_result": detection_result,
            }

        state = {
            "user_id": user_id,
            "info_points": info_points,
            "original_conclusion": original_conclusion,
            "original_conflicts": original_conflicts,
        }

        try:
            result = await verification_graph.ainvoke(state)
            verification: UserVerificationResult = result["verification_result"]

            # 构建修正后的检测结果（使用深拷贝避免修改原始数据）
            corrected_result = copy.deepcopy(detection_result)
            corrected_result["verification"] = verification.model_dump()

            # 如果有修正结论，更新结果
            if verification.corrected_conclusion:
                corrected_result["result"]["conclusion"] = verification.corrected_conclusion
                # 只保留原始冲突字段中真实存在的冲突
                real_conflicts = [
                    {
                        "field": vc.original_field,
                        "info_point_value": vc.original_info_point_value,
                        "profile_value": vc.original_profile_value,
                    }
                    for vc in verification.verified_conflicts
                    if vc.is_real_conflict
                ]
                corrected_result["result"]["factual_conflicts"] = real_conflicts

            corrected_result["total_cost"] = detection_result.get("total_cost", 0.0) + result.get("total_cost", 0.0)

            logger.info(
                "user_id={} 验证完成，原始结论: {}，修正结论: {}",
                user_id,
                original_conclusion,
                verification.corrected_conclusion or "维持原判",
            )

            return {
                "user_id": user_id,
                "skipped": False,
                "original_result": detection_result,
                "verification_result": verification.model_dump(),
                "corrected_result": corrected_result,
            }
        except Exception as e:
            logger.exception("user_id={} 验证失败: {}", user_id, e)
            return {
                "user_id": user_id,
                "error": str(e),
                "original_result": detection_result,
            }


# ---------------------------------------------------------------------------
# 批量入口
# ---------------------------------------------------------------------------


async def run_verification(
    detection_result_path: Path,
    info_points_source: Path | None = None,
    use_csv: bool = True,
    user_ids: list[str] | None = None,
    concurrency: int = CONCURRENCY,
) -> list[dict]:
    """
    批量执行二次验证。

    Args:
        detection_result_path: detection结果文件路径
        info_points_source: 信息点数据源路径（CSV文件或sample JSON文件）
        use_csv: 是否使用CSV格式（True则解析elem字段，False则直接使用JSON）
        user_ids: 指定要验证的 user_id 列表；若为 None 则验证所有非"完全一致"的用户
        concurrency: 并发数

    Returns:
        合并后的结果列表，每个元素包含 detection 和 verification（如有）
    """
    # 加载detection结果
    detection_results = load_detection_results(detection_result_path)
    detection_map = {r["user_id"]: r for r in detection_results}

    # 加载信息点
    if info_points_source is None:
        # 默认使用CSV文件
        info_point_file = next(DATA_DIR.glob("*user_information_point*.csv"))
        info_map = load_info_points_by_user(info_point_file)
    elif use_csv:
        info_map = load_info_points_by_user(info_points_source)
    else:
        info_map = load_sample_data(info_points_source)

    # 筛选需要验证的用户（有冲突的）
    users_to_verify = []
    for uid, result in detection_map.items():
        conflicts = result.get("result", {}).get("factual_conflicts", [])
        if conflicts and uid in info_map:  # 只有有冲突的才需要验证
            users_to_verify.append(uid)

    if user_ids:
        users_to_verify = [uid for uid in user_ids if uid in users_to_verify]

    logger.info("共 {} 个用户需要验证（并发度 {}）", len(users_to_verify), concurrency)

    semaphore = asyncio.Semaphore(concurrency)
    tasks = [
        verify_user(uid, detection_map[uid], info_map[uid], semaphore)
        for uid in users_to_verify
    ]
    verify_results = await asyncio.gather(*tasks)

    # 构建验证结果映射
    verify_map = {r["user_id"]: r for r in verify_results}

    # 合并所有结果：包含所有用户，detection + verification（仅对有冲突的用户）
    combined_results = []
    for detection in detection_results:
        uid = detection["user_id"]
        combined = {
            "user_id": uid,
            "detection": detection.get("result", {}),
            "detection_cost": detection.get("total_cost", 0.0),
        }

        # 只有验证成功且未跳过的用户才添加verification
        if uid in verify_map:
            vr = verify_map[uid]
            if not vr.get("skipped") and "verification_result" in vr:
                combined["verification"] = vr["verification_result"]
                if "corrected_result" in vr:
                    combined["corrected"] = vr["corrected_result"].get("result", {})
                    combined["total_cost"] = vr["corrected_result"].get("total_cost", 0.0)
            if vr.get("error"):
                combined["verification_error"] = vr["error"]

        combined_results.append(combined)

    return combined_results


# ---------------------------------------------------------------------------
# 结果持久化
# ---------------------------------------------------------------------------


def save_combined_results(
    combined_results: list[dict],
    output_dir: Path | None = None,
) -> Path:
    """将合并后的结果（detection + verification）保存为单个JSON文件"""
    if output_dir is None:
        output_dir = PROJECT_ROOT / "app" / "data" / "detection_results"
    output_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    # 保存合并结果
    output_path = output_dir / f"detection_with_verification_{ts}.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(combined_results, f, ensure_ascii=False, indent=2)
    logger.info("合并结果已保存至: {}", output_path)

    return output_path


# ---------------------------------------------------------------------------
# 统计摘要
# ---------------------------------------------------------------------------


def print_summary(combined_results: list[dict]) -> None:
    """打印简要统计信息"""
    total = len(combined_results)
    
    # 统计detection结论分布
    detection_conclusions = {}
    for r in combined_results:
        c = r.get("detection", {}).get("conclusion", "")
        detection_conclusions[c] = detection_conclusions.get(c, 0) + 1

    # 统计验证情况
    verified_count = sum(1 for r in combined_results if "verification" in r)
    errors = sum(1 for r in combined_results if "verification_error" in r)

    # 统计结论变化
    conclusion_changes = 0
    real_conflict_count = 0
    false_positive_count = 0

    for r in combined_results:
        vr = r.get("verification", {})
        if vr:
            if vr.get("corrected_conclusion"):
                conclusion_changes += 1
            for vc in vr.get("verified_conflicts", []):
                if vc.get("is_real_conflict"):
                    real_conflict_count += 1
                else:
                    false_positive_count += 1

    total_cost = sum(r.get("total_cost", r.get("detection_cost", 0.0)) for r in combined_results)

    logger.info("========== 结果摘要 ==========")
    logger.info("总用户数    : {}", total)
    logger.info("Detection结论分布:")
    for c, count in sorted(detection_conclusions.items()):
        logger.info("  {}: {}", c, count)
    logger.info("二次验证数  : {}", verified_count)
    logger.info("验证失败数  : {}", errors)
    logger.info("结论修正数  : {}", conclusion_changes)
    logger.info("真实冲突数  : {}", real_conflict_count)
    logger.info("误判冲突数  : {}", false_positive_count)
    logger.info("总花费      : {:.4f} 元", total_cost)
    logger.info("================================")


# ---------------------------------------------------------------------------
# __main__
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    # 解析命令行参数
    # 用法: python -m app.agent.detection_verify.main [文件名] [--sample]
    # 示例: python -m app.agent.detection_verify.main detection_result_20260313_145401.json
    results_dir = PROJECT_ROOT / "app" / "data" / "detection_results"

    # 检查是否有指定文件名参数
    detection_result_path = None
    for arg in sys.argv[1:]:
        if not arg.startswith("--") and arg.endswith(".json"):
            # 如果是完整路径则直接使用，否则在 results_dir 中查找
            if "/" in arg or "\\" in arg:
                detection_result_path = Path(arg)
            else:
                detection_result_path = results_dir / arg
            break

    # 如果没有指定文件，使用最新的detection结果文件
    if detection_result_path is None:
        result_files = sorted(results_dir.glob("detection_result_*.json"), reverse=True)
        if not result_files:
            logger.error("未找到detection结果文件")
            sys.exit(1)
        detection_result_path = result_files[0]

    if not detection_result_path.exists():
        logger.error("文件不存在: {}", detection_result_path)
        sys.exit(1)

    logger.info("使用detection结果文件: {}", detection_result_path)

    # 检查是否有 --sample 参数
    use_sample = "--sample" in sys.argv
    if use_sample:
        sample_path = DATA_DIR / "sample" / "sample_3users.json"
        info_source = sample_path
        use_csv_flag = False
    else:
        info_source = None  # 使用默认CSV
        use_csv_flag = True

    combined_results = asyncio.run(
        run_verification(
            detection_result_path=detection_result_path,
            info_points_source=info_source,
            use_csv=use_csv_flag,
        )
    )

    save_combined_results(combined_results)
    print_summary(combined_results)
