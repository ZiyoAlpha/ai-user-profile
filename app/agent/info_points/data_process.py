import json
from datetime import datetime

from loguru import logger

from app.agent.constant import MSG_ROLE_TEACHER, MSG_ROLE_USER, PRICE_BASE_LINE, CoursePayStatus, DataSource
from app.agent.info_points.schema import ChatMessage, ChatSnippet, ConsumptionData, EventLog, InfoPoint, UserBasicInfo
from app.agent.info_points.util import slice_records_to_json

# 聊天消息类型种类
# TEXT("text","text",7,"文本"),
# VOICE("voice","voice",2,"语音"),
# VIDEO("video","video",13,"视频"),
# IMAGE("picture","image",6,"图片"),
# EMOTION("emotionpic",null,5,"动画表情"),
# FILE("file","file",1,"文件"),
# LINK("link","link",12,"链接"),
# MINIPROGRAM("program","miniprogram",9,"小程序"),
# CHANNEL("channel","channels",14,"视频号"),
# CARD("card","business_card",3,"名片"),
# SYSTEM("system",null,10000,"系统消息"),
# LOCATION("location","location",8,"位置"),
# REDPACKET("redpacket",null,10,"红包"),
# VOIPINFO("voipinfo",null,15,"音视频通话"),
# MERGE("merge","merged_msg",4,"聊天消息合集"),
# UNKNOWN(null,null,-1,"未知类型");


def _extract_user_chat_history(messages: list[ChatMessage]) -> list[dict]:
    """
    消息列表预处理
    """
    chat_history = []
    for msg in messages:
        msg_type = msg.msg_type
        msg_role = msg.role
        msg_time = msg.time
        if msg_type in ["system"]:
            continue
        chat = {"t": msg_time, "r": msg_role if msg_role == MSG_ROLE_TEACHER else "学员"}
        if msg_type == "picture":
            chat["c"] = "发送了一张图片"
        elif msg_type == "video":
            chat["c"] = "发送了一个视频"
        elif msg_type == "link":
            chat["c"] = "发送了一个链接"
        elif msg_type == "emotionpic":
            chat["c"] = "发送了一个动画表情"
        elif msg_type == "file":
            chat["c"] = "发送了一个文件"
        # elif msg_type == "program":
        # chat["c"] = "发送了一个小程序"
        elif msg_type == "channel":
            chat["c"] = "发送了一个视频号"
        elif msg_type == "card":
            chat["c"] = "发送了一个名片"
        elif msg_type == "location":
            chat["c"] = "发送了位置信息"
        elif msg_type == "redpacket":
            chat["c"] = "发送了一个红包"
        elif msg_type == "voipinfo":
            vc = json.loads(msg.content)
            vc_text = vc.get("text", "")
            chat["c"] = f"拨打微信电话:{vc_text}"
        elif msg_type == "voice":
            chat["c"] = "发送了一个语音消息"
        elif msg_type == "merge":
            if msg_role == MSG_ROLE_USER:
                chat["c"] = "发送了一个聊天消息合集: " + msg.content
            else:
                chat["c"] = "发送了一个聊天消息合集"
        else:
            chat["c"] = msg.content
        chat_history.append(chat)
    return chat_history


def _merge_chat_snippets(chat_snippets: list[ChatSnippet]) -> list[ChatSnippet]:
    """
    当前会话列表：全部包含用户的会话+该会话的上一个会话
    将上下文相关的会话合并，使得每个会话有独立上下文，并移除每个合并会话后的老师消息
    """
    if not chat_snippets:
        return []
    ret: list[ChatSnippet] = []

    # 查看会话情况
    def check_snippet(snippet: ChatSnippet) -> tuple[bool, bool]:
        """
        检查会话是否是用户会话，第一条消息是否是用户消息，最后一条消息是否是用户消息
        """
        if not snippet.messages:
            return False, False
        first_user = snippet.messages[0].role == MSG_ROLE_USER
        last_user = snippet.messages[-1].role == MSG_ROLE_USER
        if first_user or last_user:
            return True, first_user
        for msg in snippet.messages[1:-1]:
            if msg.role == MSG_ROLE_USER:
                return True, first_user
        return False, False

    for idx, snippet in enumerate(chat_snippets):
        is_user, first_user = check_snippet(snippet)
        if is_user:
            if first_user and ret:  # 合并到上一个用户会话
                ret[-1].messages.extend(snippet.messages)
            else:  # 是第一个会话或者该会话第一条消息不是用户，认为已包含完整上下文
                ret.append(snippet)
        else:  # 判断其下一个会话的情况
            if idx < len(chat_snippets) - 1:
                next_is_user, next_first_user = check_snippet(chat_snippets[idx + 1])
                if (
                    next_is_user and next_first_user
                ):  # 下一个会话是用户会话，且第一条消息是用户消息，需要当前会话作为上下文
                    ret.append(snippet)
                else:  # 下一个会话不是用户会话，丢弃
                    continue
            else:  # 最后一个非用户会话，丢弃
                continue
    # 移除每个合并会话后的后面几条老师消息，保留一条老师消息
    for snippet in ret:
        while (
            len(snippet.messages) > 2
            and snippet.messages[-1].role == MSG_ROLE_TEACHER
            and snippet.messages[-2].role == MSG_ROLE_TEACHER
        ):
            snippet.messages.pop()

    return ret


def handle_user_chat_history(
    chat_snippets: list[ChatSnippet], max_chars: int = 6000, context_overlap: int = 2
) -> list[str]:
    """
    - 预处理消息列表
    - 合并小会话
    - 拆分大会话
    - 返回每个切片的字符串
    """
    if not chat_snippets or len(chat_snippets) == 0:
        return None
    # 合并原始会话，使每个会话有独立上下文
    chat_snippets = _merge_chat_snippets(chat_snippets)
    ret = []  # list[str], 每个元素是一个json字符串，代表一个聊天切片
    cur_snippet = []  # list[dict],消息列表
    cur_len = 0

    def serializer(obj):
        if hasattr(obj, "model_dump"):
            return json.dumps(obj.model_dump(), ensure_ascii=False)
        elif hasattr(obj, "__dict__"):
            return json.dumps(obj.__dict__, ensure_ascii=False)
        else:
            return json.dumps(obj, ensure_ascii=False, default=str)

    # 处理消息列表 & 合并 & 拆分
    for chat_snippet in chat_snippets:
        msgs = _extract_user_chat_history(chat_snippet.messages)
        if msgs:
            len_msgs = len(serializer(msgs))
            if cur_len + len_msgs > max_chars:
                if cur_snippet:
                    ret.append(serializer(cur_snippet))
                    cur_snippet = msgs
                    cur_len = len_msgs
                else:  # msgs过大，拆分
                    # 拆分msgs
                    slices = slice_records_to_json(
                        msgs, max_chars, context_overlap=context_overlap, serializer=serializer
                    )
                    ret.extend(slices)
                    cur_snippet = []
                    cur_len = 0
            else:
                cur_snippet.extend(msgs)
                cur_len += len_msgs
        else:
            continue
    if cur_snippet:
        ret.append(serializer(cur_snippet))
    return ret


def extract_behavior_summary(data: list[EventLog]) -> list[str]:
    """
    将原始行为日志转化为精简的信息点
    Args:
        data: 行为日志列表
    Returns:
        list[str]: 精炼后的行为数据列表
    """

    def _format_time(time_str):
        # 目前需要到秒，因此直接返回
        return time_str
        # # 简化时间格式为：2025年12月21日 13:18
        # if not time_str or time_str == "未知时间":
        #     return time_str
        # try:
        #     # 修正：之前误用了 .replace('-', '月', 1)
        #     parts = time_str.split(" ")[0].split("-")
        #     if len(parts) == 3:
        #         return f"{parts[0]}年{parts[1]}月{parts[2]}日 {time_str[11:16]}"
        #     return time_str[:16]
        # except:
        #     return time_str

    def _format_extra_human(extra_data, exclude_keys=None):
        if not exclude_keys:
            exclude_keys = []

        # 排除所有以 ID、id、uuid 结尾或包含的字段，因为人读起来没意义
        human_details = []
        technical_details = []

        for k, v in extra_data.items():
            if k in exclude_keys:
                continue

            # 判断是否是 ID 类字段
            if any(id_key in k.lower() for id_key in ["id", "uuid", "手机号", "关系"]):
                technical_details.append(f"{k}({v})")
            else:
                human_details.append(f"『{k}为{v}』")

        res = "，".join(human_details)

        return res

    def _extract_browsing(item, extra_data):
        time = _format_time(item.trigger_time)
        event = item.event_name
        page = item.page_name
        content = extra_data.get("页面内容", "相关内容")
        sku_id = extra_data.get("商品ID", "")
        link_type = extra_data.get("链路类型", "")
        pv_duration = item.pv_duration or 0
        # 针对直播/课程链接的特殊处理
        if extra_data.get("课程类型", ""):
            course_name = page if page else "在线直播课"
            status = extra_data.get("上课状态", "进行中")
            course_type = extra_data.get("课程类型", "")
            return f"在 {time}，用户正在观看“{course_name}”。课程状态：『{course_type}；{status}。』。持续 {pv_duration} 秒"
        if extra_data.get("显示价格", "") and not extra_data.get("投放页ID", ""):
            return f"在 {time}，用户浏览了“{page if page else content}”。商品价格：『{float(extra_data.get('显示价格', '')) / 100!s}』。持续 {pv_duration} 秒"
        if "进入上课页面" in event:
            return f"在 {time}，用户进入了“{page if page else '课堂'}”的学习界面。"

        desc = f"在 {time}，用户浏览了“{page if page else content}”。"
        desc += f" 持续 {pv_duration} 秒" if pv_duration else ""
        context = []
        if link_type:
            context.append(f"通过『{link_type}』渠道进入")
        if sku_id:
            context.append(f"关注商品ID『{sku_id}』")

        if context:
            desc += " 该行为" + "，".join(context) + "。"

        other = _format_extra_human(extra_data, ["页面内容", "商品ID", "链路类型", "投放页ID", "商品类型", "链路站点"])
        if other:
            desc += f" 更多：{other}。"
        return desc

    def _extract_click_exposure(item, extra_data):
        time = _format_time(item.trigger_time)
        event = item.event_name

        # 针对购物车、客服、AI入口等特殊按钮的处理
        if "购物车" in event:
            page = item.page_name
            return f"在 {time}，用户在“{page}”点击了购物车图标。"

        if "客服" in event:
            return f"在 {time}，用户查看或点击了客服按钮。"

        if "AI对话" in event:
            return f"在 {time}，用户注意到了AI对话功能入口。"

        action = "看到了" if "曝光" in event else "点击了"
        target = event.split("/")[-1] if "/" in event else event
        status = extra_data.get("操作状态", "成功")

        if status == "成功":
            desc = f"在 {time}，用户成功{action}“{target}”。"
        else:
            desc = f"在 {time}，用户{action}“{target}”，但系统反馈为『{status}』。"

        other = _format_extra_human(extra_data, ["操作状态", "商品ID", "投放页ID"])
        if other:
            desc += f" 伴随信息：{other}。"
        return desc

    def _extract_system_error(item, extra_data):
        time = _format_time(item.trigger_time)
        reason = extra_data.get("异常原因", "发生了未知错误")
        source = extra_data.get("异常来源", "系统流程")

        desc = f"系统在 {time} 捕捉到一个异常情况：【{reason}】。该情况出现在“{source}”环节。"

        other = _format_extra_human(extra_data, ["异常原因", "异常来源", "异常ID"])
        if other:
            desc += f" 异常细节参考：{other}。"
        return desc

    def _extract_performance(item, extra_data):
        time = _format_time(item.trigger_time)
        page = item.page_name
        load_time = extra_data.get("页面完全加载时间", "较长")

        # todo 这里的判断逻辑需要根据实际情况调整
        return (
            f"在 {time}，用户访问的“{page}”加载完成，总耗时约 {load_time} 毫秒，体验相对流畅。"
            if int(str(load_time)) < 2000
            else f"在 {time}，用户访问的“{page}”加载较慢，耗时达 {load_time} 毫秒。"
        )

    def _extract_popup_private(item):
        event = item.event_name
        time = _format_time(item.trigger_time)

        return f"在 {time}，用户与系统进行了深度互动（{event}）。"

    def _extract_general(item, extra_data):
        time = _format_time(item.trigger_time)
        event = item.event_name

        # 针对一些常见的通用业务事件进行语义化增强
        if "进入链路首页" in event:
            source = "H5" if "H5" in event else "小程序"
            return f"在 {time}，用户通过 {source} 渠道正式进入了活动链路首页。"

        if "帖子详情页浏览" in event:
            return f"在 {time}，用户正在阅读社区帖子的详细内容。"

        if "评论回复页" in event:
            return f"在 {time}，用户正在查看或回复他人的评论。"

        if "首页banner" in event:
            target = extra_data.get("课程按钮名称", "内容")
            return f"在 {time}，用户点击了首页横幅(Banner)区域的“{target}”。"

        desc = f"在 {time}，用户触发了“{event}”。"
        other = _format_extra_human(extra_data)
        if other:
            desc += f" 备注：{other}。"
        return desc

    behaviors = []
    error_count = 0

    if data and len(data) > 0:
        for item in data:
            event = item.event_name
            extra_str = item.extra
            try:
                extra_data = json.loads(extra_str) if extra_str else {}
            except Exception:
                error_count += 1
                extra_data = {"raw": extra_str}
            ## 每一个事件单独拼接
            if event.startswith("浏览/") or "/financial/" in event:
                description = _extract_browsing(item, extra_data)
            elif (
                event.startswith("曝光/")
                or event.startswith("点击/")
                or any(x in event for x in ["按钮", "图标", "入口"])
            ):
                description = _extract_click_exposure(item, extra_data)
            elif "异常" in event:
                description = _extract_system_error(item, extra_data)
            elif event.startswith("页面性能/"):
                description = _extract_performance(item, extra_data)
            elif any(x in event for x in ["弹窗", "私域", "二维码", "老师"]):
                description = _extract_popup_private(item)
            else:  # 兜底拼接
                description = _extract_general(item, extra_data)
            # summary["behavior_points"].append(description)
            behaviors.append(description)

    if error_count > 0:
        logger.warning("行为数据extra解析失败共 {} 条，已降级处理", error_count)

    return behaviors


def _create_info_point(
    title: str,
    location: str,
    time: str,
    information_point: str,
    fact: str,
    info_categories: list[str] | str,
    scene_category: str,
    scene: str,
    emotion: str = "中性",
    source: str = DataSource.USER_INFO.value,
    data_time: str = "",
) -> InfoPoint:
    """创建标准信息点字典"""
    # 如果 info_categories 是字符串，转换为列表
    if isinstance(info_categories, str):
        info_categories = [info_categories]

    return InfoPoint(
        title=title,
        location=location,
        time=time,
        information_point=information_point,
        fact=fact,
        info_categories=info_categories,
        scene_category=scene_category,
        scene=scene,
        emotion=emotion,
        information_point_accuracy="高",
        source=source,
        data_time=data_time,
    )


def extract_basic_info_summary(basic_info: UserBasicInfo) -> list[InfoPoint]:
    """
    从用户基础信息中提取结构化的信息点列表

    Args:
        basic_info: 用户基础信息字典

    Returns:
        list[dict]: 基础信息点列表
    """
    basic_info_points = []
    data_time = basic_info.data_time
    # 提取性别和年龄信息
    if basic_info.sex_zh and basic_info.age_zh:
        sex, age = basic_info.sex_zh, basic_info.age_zh
        basic_info_points.append(
            _create_info_point(
                title=f"用户是一位年龄段为{age}的{sex}",
                location=basic_info.city or "未提及",
                time="注册时",
                information_point=f"性别：{sex}，年龄段：{age}",
                fact=f"用户性别为{sex}，用户年龄段为{age}",
                info_categories="身份与背景信息",
                scene_category="基础属性",
                scene="用户档案",
                emotion="中性",
                source=DataSource.USER_INFO.value,
                data_time=data_time,
            )
        )

    # 提取城市信息
    if basic_info.city and str(basic_info.city).strip():
        city = basic_info.city
        city_level = basic_info.city_level or ""
        city_desc = f"{city}（{city_level}）" if city_level else city
        basic_info_points.append(
            _create_info_point(
                title=f"用户所在城市为{city_desc}",
                location=city,
                time="注册时",
                information_point=f"所在城市：{city_desc}",
                fact=f"用户所在城市为{city_desc}",
                info_categories="身份与背景信息",
                scene_category="基础属性",
                scene="用户档案",
                emotion="中性",
                source=DataSource.USER_INFO.value,
                data_time=data_time,
            )
        )

    # 提取设备信息
    if basic_info.model_brand or basic_info.model_name:
        device = f"{basic_info.model_brand} {basic_info.model_name}".strip()
        device_price = basic_info.model_price
        device_desc = f"{device}，价格段：{device_price}" if device_price else device
        basic_info_points.append(
            _create_info_point(
                title=f"用户使用设备为{device_desc}",
                location="未提及",
                time="注册时",
                information_point=f"使用设备：{device_desc}",
                fact=f"用户使用设备为{device_desc}",
                info_categories="设备与环境限制",
                scene_category="基础属性",
                scene="用户档案",
                emotion="中性",
                source=DataSource.USER_INFO.value,
                data_time=data_time,
            )
        )

    # 提取会员等级信息
    if basic_info.growth_level:
        level = basic_info.growth_level
        basic_info_points.append(
            _create_info_point(
                title=f"用户会员等级为{level}级",
                location="未提及",
                time="当前",
                information_point=f"会员等级：{level}级",
                info_categories="身份与背景信息",
                scene_category="基础属性",
                scene="用户档案",
                fact=f"用户会员等级为{level}级",
                emotion="中性",
                source=DataSource.USER_INFO.value,
                data_time=data_time,
            )
        )

    # 提取首次获客渠道
    if basic_info.first_ass_channel:
        channel = basic_info.first_ass_channel
        basic_info_points.append(
            _create_info_point(
                title=f"用户通过{channel}渠道获取",
                location="未提及",
                time="首次接触时",
                information_point=f"获客渠道：{channel}",
                fact=f"用户通过{channel}渠道获取",
                info_categories="身份与背景信息",
                scene_category="基础属性",
                scene="用户档案",
                emotion="中性",
                source=DataSource.USER_INFO.value,
                data_time=data_time,
            )
        )

    return basic_info_points


def normalize_datetime(dt_str: str) -> str:
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(dt_str, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    raise ValueError(f"无法解析的时间格式: {dt_str}")


def extract_consumption_summary(consumption_datas: list[ConsumptionData]):
    """
    从订单数据中提取交易事实，返回结构化的信息点列表

    Args:
        consumption_datas: 消费数据列表

    Returns:
        list[dict]: 消费信息点列表
    """
    consumption_info_points = []

    def try_normalize_time(item):
        try:
            item.order_time = normalize_datetime(item.order_time)
            return True
        except ValueError:
            logger.warning(f"无法解析订单时间 {item.order_time}, 忽略该条数据")
            return False

    consumption_datas = [item for item in consumption_datas if item.order_time and try_normalize_time(item)]

    # 按照order_time排序
    consumption_datas = sorted(consumption_datas, key=lambda x: x.order_time)

    for item in consumption_datas:
        # 提取核心字段
        order_date = item.order_time
        course_name = item.course_name or "未知课程"
        course_type = item.course_type or ""
        amount = item.order_amount or 0
        amount = int(amount) / 100
        status = item.payment_status or "未知"

        # 判断场景和情绪
        scene = "购买体验低价课" if amount <= PRICE_BASE_LINE else "购买正式课程"
        emotion = "满意" if status == CoursePayStatus.PAID.value else "犹豫"

        # 构建信息点描述（这里的构建格式会影响用户个人档案的5A阶段判断，如有修改需同步）
        info_point = f"购买了《{course_name}》"
        if course_type:
            info_point += f"（{course_type}）"
        info_point += f"，支付金额{amount}元，支付状态：{status}"

        # 构造原文内容
        fact_parts = [f'[{order_date}] 购买"{course_name}"']
        if course_type:
            fact_parts.append(f"课程类型：{course_type}")
        fact_parts.append(f"金额 {amount} 元")
        fact_parts.append(f"状态：{status}")

        consumption_info_points.append(
            _create_info_point(
                title=f"购买课程：{course_name}",
                location="未提及",
                time=str(order_date),
                information_point=info_point,
                fact="，".join(fact_parts),
                info_categories="消费行为",
                scene_category="消费与转化",
                scene=scene,
                emotion=emotion,
                source=DataSource.CONSUMER_DATA.value,
                data_time=order_date,
            )
        )

    return consumption_info_points
