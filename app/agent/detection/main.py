"""
档案一致性检测 Main 入口

读取 detection_3.13 目录下的两个 CSV 文件：
  - user_information_point_*.csv  （信息点，每行一条）
  - user_profile_*.csv             （用户档案，每行一条）

通过 user_id 匹配后，每个 user 取得：
  - 一条 profile (AllSummaryOutput)
  - 全部 info_points (list[InfoPoint])

然后批量调用 detection agent 执行一致性检测，并将结果写出到 JSON 文件。
"""

import asyncio
import json
import os
from datetime import datetime
from pathlib import Path

import pandas as pd
from loguru import logger

# 确保以项目根目录运行
PROJECT_ROOT = Path(__file__).resolve().parents[3]

DATA_DIR = PROJECT_ROOT / "app" / "data" / "detection_3.13"
INFO_POINT_FILE = next(DATA_DIR.glob("*user_information_point*.csv"))
PROFILE_FILE = next(DATA_DIR.glob("*user_profile*.csv"))

# 并发控制：避免一次性发太多请求
CONCURRENCY = 5


# ---------------------------------------------------------------------------
# 数据加载与解析
# ---------------------------------------------------------------------------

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


def load_profiles_by_user(csv_path: Path) -> dict[str, dict]:
    """
    读取档案 CSV，按 user_id 索引，每条记录解析 datainfo_json 字段（JSON 字符串）。

    返回 {user_id: datainfo_dict}
    """
    df = pd.read_csv(csv_path)
    result: dict[str, dict] = {}
    for _, row in df.iterrows():
        uid = str(row["user_id"])
        try:
            data = json.loads(row["datainfo_json"])
        except (json.JSONDecodeError, TypeError):
            logger.warning("user_id={} 的档案 JSON 解析失败，跳过", uid)
            continue
        result[uid] = data
    logger.info("档案加载完成，共 {} 个用户", len(result))
    return result


# ---------------------------------------------------------------------------
# 单用户检测
# ---------------------------------------------------------------------------

async def detect_user(
    user_id: str,
    info_point_dicts: list[dict],
    profile_dict: dict,
    semaphore: asyncio.Semaphore,
) -> dict:
    """对单个用户执行档案一致性检测，返回结构化结果 dict。"""
    from app.agent.detection.agent import consistency_detection_graph
    from app.schema.infomation_points import InfoPoint
    from app.schema.user_insight import AllSummaryOutput

    async with semaphore:
        # 解析信息点
        info_points: list[InfoPoint] = []
        for d in info_point_dicts:
            try:
                info_points.append(InfoPoint(**d))
            except Exception:
                logger.warning("user_id={} 的信息点字段不全，跳过", user_id)
                pass

        # 解析档案（取 panorama_profile 字段，对应 AllSummaryOutput）
        panorama = profile_dict.get("panorama_profile", {})
        try:
            generated_profile = AllSummaryOutput(**panorama)
        except Exception as e:
            logger.warning("user_id={} 档案解析失败: {}，跳过", user_id, e)
            return {"user_id": user_id, "error": str(e)}

        state = {
            "user_id": user_id,
            "info_points": info_points,
            "generated_profile": generated_profile,
        }

        try:
            result = await consistency_detection_graph.ainvoke(state)
            detection: dict = result["detection_result"].model_dump()
            detection["total_cost"] = result.get("total_cost", 0.0)
            logger.info(
                "user_id={} 检测完成，结论: {}",
                user_id,
                detection["result"]["conclusion"],
            )
            return detection
        except Exception as e:
            logger.exception("user_id={} 检测失败: {}", user_id, e)
            return {"user_id": user_id, "error": str(e)}


# ---------------------------------------------------------------------------
# 批量入口
# ---------------------------------------------------------------------------

def load_sample_data(sample_path: Path) -> tuple[dict[str, list[dict]], dict[str, dict]]:
    """
    从 sample JSON 文件加载测试数据。

    Args:
        sample_path: sample JSON 文件路径。

    Returns:
        (info_map, profile_map) 两个字典，格式与 CSV 加载函数一致。
    """
    with open(sample_path, "r", encoding="utf-8") as f:
        samples = json.load(f)

    info_map: dict[str, list[dict]] = {}
    profile_map: dict[str, dict] = {}

    for sample in samples:
        uid = str(sample["user_id"])
        info_map[uid] = sample.get("info_points", [])
        profile_map[uid] = sample.get("profile", {})

    logger.info("从样本文件加载完成，共 {} 个用户", len(samples))
    return info_map, profile_map


async def run_batch(
    user_ids: list[str] | None = None,
    concurrency: int = CONCURRENCY,
    use_sample: bool = False,
    sample_path: Path | None = None,
) -> list[dict]:
    """
    批量执行一致性检测。

    Args:
        user_ids: 指定要检测的 user_id 列表；若为 None 则检测所有公共用户。
        concurrency: 并发数。
        use_sample: 是否使用样本数据（跳过 CSV 读取）。
        sample_path: 样本文件路径，默认为 data/detection_3.13/sample/sample_3users.json。

    Returns:
        所有用户的检测结果列表。
    """
    if use_sample:
        if sample_path is None:
            sample_path = DATA_DIR / "sample" / "sample_3users.json"
        info_map, profile_map = load_sample_data(sample_path)
    else:
        info_map = load_info_points_by_user(INFO_POINT_FILE)
        profile_map = load_profiles_by_user(PROFILE_FILE)

    # 取信息点与档案共有的 user_id
    common_ids = sorted(set(info_map.keys()) & set(profile_map.keys()))
    if user_ids:
        common_ids = [uid for uid in user_ids if uid in common_ids]

    logger.info("共 {} 个用户待检测（并发度 {}）", len(common_ids), concurrency)

    semaphore = asyncio.Semaphore(concurrency)
    tasks = [
        detect_user(uid, info_map[uid], profile_map[uid], semaphore)
        for uid in common_ids
    ]
    results = await asyncio.gather(*tasks)
    return list(results)


# ---------------------------------------------------------------------------
# 结果持久化
# ---------------------------------------------------------------------------

def save_results(results: list[dict], output_dir: Path | None = None) -> Path:
    """将结果列表保存为带时间戳的 JSON 文件，返回输出路径。"""
    if output_dir is None:
        output_dir = PROJECT_ROOT / "app" / "data" / "detection_results"
    output_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = output_dir / f"detection_result_{ts}.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    logger.info("检测结果已保存至: {}", output_path)
    return output_path


# ---------------------------------------------------------------------------
# 统计摘要
# ---------------------------------------------------------------------------

def print_summary(results: list[dict]) -> None:
    """打印简要统计信息。"""
    total = len(results)
    errors = sum(1 for r in results if "error" in r)
    conclusions: dict[str, int] = {}
    for r in results:
        c = r.get("result", {}).get("conclusion")
        if c:
            conclusions[c] = conclusions.get(c, 0) + 1
    total_cost = sum(r.get("total_cost", 0.0) for r in results)

    logger.info("========== 检测摘要 ==========")
    logger.info("总用户数  : {}", total)
    logger.info("成功检测  : {}", total - errors)
    logger.info("失败/跳过 : {}", errors)
    for conclusion, count in sorted(conclusions.items()):
        logger.info("  {}: {}", conclusion, count)
    logger.info("总花费    : {:.4f} 元", total_cost)
    logger.info("================================")


# ---------------------------------------------------------------------------
# 样本导出（用于测试）
# ---------------------------------------------------------------------------

def export_sample(n: int = 3, output_dir: Path | None = None) -> Path:
    """
    从数据中抽取前 n 个用户的完整数据（信息点 + 档案），写入 JSON 文件供测试使用。

    Args:
        n: 抽取用户数量，默认 3。
        output_dir: 输出目录，默认写到 data/detection_3.13/sample/ 下。

    Returns:
        输出文件路径。
    """
    info_map = load_info_points_by_user(INFO_POINT_FILE)
    profile_map = load_profiles_by_user(PROFILE_FILE)

    common_ids = sorted(set(info_map.keys()) & set(profile_map.keys()))
    sample_ids = common_ids[:n]

    samples = []
    for uid in sample_ids:
        samples.append(
            {
                "user_id": uid,
                "info_points": info_map[uid],       # list[dict]，原始 elem JSON
                "profile": profile_map[uid],         # dict，原始 datainfo_json JSON
                "info_points_count": len(info_map[uid]),
            }
        )

    if output_dir is None:
        output_dir = DATA_DIR / "sample"
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / f"sample_{n}users.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(samples, f, ensure_ascii=False, indent=2)

    logger.info("样本导出完成，共 {} 个用户，文件路径: {}", len(samples), output_path)
    for s in samples:
        logger.info(
            "  user_id={}, info_points_count={}",
            s["user_id"],
            s["info_points_count"],
        )
    return output_path


# ---------------------------------------------------------------------------
# __main__
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    # 检查是否有 --sample 参数，有则使用样本数据
    use_sample_mode = "--sample" in sys.argv

    if use_sample_mode:
        logger.info("使用样本数据模式（跳过 CSV 读取）")
        results = asyncio.run(run_batch(use_sample=True))
    else:
        # 跑全量 user_id（信息点与档案均存在的用户）
        results = asyncio.run(run_batch())

    save_results(results)
    print_summary(results)
