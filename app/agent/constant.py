from enum import Enum
from typing import Final


# 用户的数据来源
class DataSource(Enum):
    CONSUMER_DATA = "消费数据"
    USER_INFO = "用户基础信息"
    BEHAVIOR_DATA = "行为数据"
    CHAT_LOGS = "聊天记录"
    SURVEY = "问卷"

    @classmethod  # 获取过滤数据的字段
    def get_filter(cls, value):
        _config = {
            cls.BEHAVIOR_DATA: ["fact", "information_point_accuracy", "source", "data_time", "location"],
            cls.CHAT_LOGS: ["fact", "information_point_accuracy", "source", "data_time"],
            cls.SURVEY: ["fact", "information_point_accuracy", "source", "time", "emotion", "location"],
            cls.USER_INFO: [
                "fact",
                "information_point_accuracy",
                "source",
                "time",
                "emotion",
                "location",
                "info_categories",
            ],
            cls.CONSUMER_DATA: ["fact", "information_point_accuracy", "source", "time", "location"],
        }
        try:
            member = cls(value)
            return _config[member]
        except KeyError:
            return None


# 用户的5A阶段
class UserLevel(Enum):
    OPPORTUNITY = "O(机会人群)"
    A1 = "A1(了解)"
    A2 = "A2(吸引)"
    A3 = "A3(种草)"
    A4 = "A4(购买)"
    A5 = "A5(复购)"


# 正价课价格基准线 元
PRICE_BASE_LINE: Final = 100


# 课程支付状态
class CoursePayStatus(Enum):
    PAID = "已支付"
    REFUNDED = "已退款"


# 标识当前聊天记录是去除老师的
NO_TEACHER: Final = "NO_TEACHER_"

# 各个环节进行切片处理时，最大的并发数量
MAX_CONCURRENT_TASKS: Final = 8


# 各个环节切片的最大字数
MAX_CHAT_SLICE_WORDS: Final = 5000
MAX_QUESTIONNAIRE_SLICE_WORDS: Final = 2000
MAX_BEHAVIOR_SLICE_WORDS: Final = 5000

# 生成档案使用的模型
MODEL_NAME_FOR_GENERATE_ARCHIVES: Final = "qwen3-max-preview"

MSG_ROLE_USER: Final = "用户"
MSG_ROLE_TEACHER: Final = "老师"
