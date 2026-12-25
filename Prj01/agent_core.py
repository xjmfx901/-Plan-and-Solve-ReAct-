"""ReAct 循环核心：解析 Action / Action Input / Final Answer，执行工具并记录日志。"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Optional

from llm_client import LLMClient
from tools.registry import ToolRegistry


def parse_react_response(text: str) -> tuple[Optional[str], Optional[str], Optional[dict], Optional[str]]:
    """解析 ReAct 响应。
    返回 (thought, action, action_input, final_answer)。
    如果存在 Final Answer，则返回 final_answer 文本，action 为 None。
    """
    if not text:
        return "", None, None, None

    # 优先识别 Final Answer
    fa_match = re.search(r"Final\s*Answer\s*[:：]\s*(.*)", text, re.DOTALL | re.IGNORECASE)
    if fa_match:
        body = fa_match.group(1).strip()
        return None, None, None, body

    # Thought
    thought_match = re.search(
        r"Thought\s*[:：]\s*(.*?)(?=\n\s*Action\s*[:：]|\Z)",
        text,
        re.DOTALL | re.IGNORECASE,
    )
    thought = thought_match.group(1).strip() if thought_match else ""

    # Action
    action_match = re.search(r"\n?\s*Action\s*[:：]\s*([^\n]+)", text, re.IGNORECASE)
    action = None
    if action_match:
        action_raw = action_match.group(1).strip().strip('`"\'')
        # 去掉尾部标注
        action_raw = action_raw.split()[0] if action_raw else ""
        action = re.sub(r"[^a-zA-Z0-9_]", "", action_raw) or None

    # Action Input
    ai_match = re.search(
        r"Action\s*Input\s*[:：]\s*(.*?)(?=\n\s*(?:Thought|Action|Observation|Final\s*Answer)\s*[:：]|\Z)",
        text,
        re.DOTALL | re.IGNORECASE,
    )
    action_input: Optional[dict] = None
    if ai_match:
        ai_str = ai_match.group(1).strip()
        # 去掉代码块
        cleaned = re.sub(r"^```json\s*", "", ai_str, flags=re.IGNORECASE)
        cleaned = re.sub(r"^```\s*", "", cleaned)
        cleaned = re.sub(r"\s*```\s*$", "", cleaned)
        try:
            action_input = json.loads(cleaned)
        except Exception:
            # 提取第一个 JSON 对象
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    action_input = json.loads(cleaned[start : end + 1])
                except Exception:
                    action_input = {"_parse_error": ai_str}
            else:
                action_input = {"_parse_error": ai_str}

    return thought, action, action_input, None


class ReActAgent:
    """通用 ReAct 智能体循环。"""

    def __init__(
        self,
        name: str,
        system_prompt: str,
        registry: ToolRegistry,
        llm_client: LLMClient,
        max_steps: int = 8,
        max_observation_chars: int = 4000,
    ):
        self.name = name
        self.system_prompt = system_prompt
        self.registry = registry
        self.llm = llm_client
        self.max_steps = max_steps
        self.max_observation_chars = max_observation_chars

    def run(self, user_message: str, log_list: list[dict]) -> str:
        """执行 ReAct 循环，返回最终答案文本。"""
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_message},
        ]

        final_answer_text: Optional[str] = None

        for step in range(1, self.max_steps + 1):
            try:
                content, usage = self.llm.chat(messages)
            except Exception as e:
                # LLM 调用失败：记录日志并终止
                log_list.append(
                    {
                        "time": datetime.now().isoformat(),
                        "agent": self.name,
                        "step": step,
                        "thought": "",
                        "action": None,
                        "action_input": None,
                        "observation_summary": f"LLM_ERROR: {e}",
                        "llm_usage": {"prompt_tokens": 0, "completion_tokens": 0},
                    }
                )
                break

            thought, action, action_input, final_text = parse_react_response(content)

            log_entry = {
                "time": datetime.now().isoformat(),
                "agent": self.name,
                "step": step,
                "thought": (thought or "")[:500],
                "action": action,
                "action_input": action_input
                if isinstance(action_input, dict)
                else (str(action_input) if action_input is not None else None),
                "observation_summary": "",
                "llm_usage": usage,
            }

            if final_text is not None:
                log_entry["observation_summary"] = "FINAL_ANSWER"
                log_list.append(log_entry)
                final_answer_text = final_text
                break

            if action:
                # 执行工具
                if action_input is None:
                    obs = {"success": False, "data": {}, "error": "Action Input 缺失"}
                elif isinstance(action_input, dict) and "_parse_error" in action_input:
                    obs = {
                        "success": False,
                        "data": {},
                        "error": "Action Input 不是合法 JSON 对象，请使用合法 JSON",
                    }
                else:
                    obs = self.registry.execute(action, action_input)

                obs_str = json.dumps(obs, ensure_ascii=False, default=str)
                log_entry["observation_summary"] = obs_str[:300]
                log_list.append(log_entry)

                obs_for_llm = obs_str[: self.max_observation_chars]
                if len(obs_str) > self.max_observation_chars:
                    obs_for_llm += "\n...(已截断，JSON 完整内容已省略)"

                messages.append({"role": "assistant", "content": content})
                messages.append(
                    {"role": "user", "content": f"Observation: {obs_for_llm}"}
                )
            else:
                # 既没有 Action 也没有 Final Answer
                log_list.append(log_entry)
                messages.append({"role": "assistant", "content": content})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "请继续：要么按格式调用一个工具（Thought / Action / Action Input），"
                            "要么输出 Final Answer。"
                        ),
                    }
                )

        if final_answer_text is None:
            # 强制输出
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "已达到最大步数或遇到异常。请直接输出 Final Answer，"
                        "只输出 JSON 代码块，不要输出任何解释文字。"
                    ),
                }
            )
            try:
                content, usage = self.llm.chat(messages)
                _, _, _, final_text = parse_react_response(content)
                final_answer_text = final_text if final_text is not None else content
                log_list.append(
                    {
                        "time": datetime.now().isoformat(),
                        "agent": self.name,
                        "step": self.max_steps + 1,
                        "thought": "",
                        "action": None,
                        "action_input": None,
                        "observation_summary": "FORCED_FINAL",
                        "llm_usage": usage,
                    }
                )
            except Exception as e:
                final_answer_text = json.dumps(
                    {"error": f"强制输出失败: {e}"}, ensure_ascii=False
                )

        return final_answer_text or ""


def parse_json_result(text: Optional[str]) -> Optional[dict]:
    """从模型输出文本中尽量提取 JSON 对象。"""
    if text is None:
        return None
    if isinstance(text, dict):
        return text
    s = str(text).strip()
    # 去掉代码块
    s = re.sub(r"^```json\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^```\s*", "", s)
    s = re.sub(r"\s*```\s*$", "", s)
    try:
        return json.loads(s)
    except Exception:
        pass
    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(s[start : end + 1])
        except Exception:
            pass
    return None