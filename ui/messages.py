"""背景工作回報給畫面的訊息。"""

from __future__ import annotations

from textual.message import Message


class IOResult(Message):
    """搜尋、瀏覽、首頁與開檔等工作的結果；generation 用來丟棄過期結果。"""
    def __init__(self, generation: int, kind: str, payload):
        super().__init__()
        self.generation, self.kind, self.payload = generation, kind, payload


class FavoriteResult(Message):
    def __init__(self, status: str):
        super().__init__()
        self.status = status


class IndexEvent(Message):
    """索引進度或完成；sequence 用來丟棄已被取消的舊重掃。"""
    def __init__(self, sequence: int, kind: str, payload=None):
        super().__init__()
        self.sequence, self.kind, self.payload = sequence, kind, payload
