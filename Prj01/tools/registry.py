"""工具注册中心：注册、查询、执行工具，统一异常捕获。"""
from __future__ import annotations

import json
from typing import Dict

from .base import BaseTool


class ToolRegistry:
    """工具注册表。"""

    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}

    def register(self, tool: BaseTool):
        if not tool.name:
            raise ValueError("工具必须定义 name")
        self._tools[tool.name] = tool

    def get(self, name: str) -> BaseTool | None:
        return self._tools.get(name)

    def list_names(self) -> list[str]:
        return list(self._tools.keys())

    def list_descriptions(self) -> str:
        """生成供 LLM 使用的工具说明文本。"""
        lines = []
        for tool in self._tools.values():
            lines.append(f"- {tool.name}: {tool.description}")
            try:
                params_str = json.dumps(tool.parameters, ensure_ascii=False)
            except Exception:
                params_str = "{}"
            lines.append(f"  参数 schema: {params_str}")
        return "\n".join(lines)

    def execute(self, name: str, params: dict) -> dict:
        """执行工具，返回统一 JSON 结构 dict。"""
        if name not in self._tools:
            return {
                "success": False,
                "data": {},
                "error": f"工具不存在: {name}，可用工具: {self.list_names()}",
            }
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return {
                "success": False,
                "data": {},
                "error": "Action Input 必须是 JSON 对象（dict）",
            }

        tool = self._tools[name]
        required = tool.parameters.get("required", []) if isinstance(tool.parameters, dict) else []
        for req in required:
            if req not in params or params[req] in (None, ""):
                return {
                    "success": False,
                    "data": {},
                    "error": f"缺少必需参数: {req}",
                }

        try:
            result = tool.run(params)
        except Exception as e:
            return {
                "success": False,
                "data": {},
                "error": f"工具 {name} 执行异常: {type(e).__name__}: {e}",
            }

        if not isinstance(result, dict):
            return {"success": False, "data": {}, "error": "工具返回值不是 dict"}
        result.setdefault("success", False)
        result.setdefault("data", {})
        result.setdefault("error", None)
        return result