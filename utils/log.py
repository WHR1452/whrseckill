"""结构化 JSON 日志 formatter，便于生产环境采集与检索。"""
import json
import logging


class JsonFormatter(logging.Formatter):
    """将日志记录格式化为单行 JSON（含时间/级别/logger/消息/异常）。"""

    def format(self, record: logging.LogRecord) -> str:
        log = {
            'ts': self.formatTime(record, self.datefmt),
            'level': record.levelname,
            'logger': record.name,
            'msg': record.getMessage(),
        }
        if record.exc_info:
            log['exc'] = self.formatException(record.exc_info)
        return json.dumps(log, ensure_ascii=False)
