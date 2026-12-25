"""项目全局配置与路径常量。"""
import os
from dotenv import load_dotenv

load_dotenv()

LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

OUTPUT_DIR = os.getenv("OUTPUT_DIR", "outputs")
CHARTS_DIR = os.path.join(OUTPUT_DIR, "charts")
DEFAULT_CLEANED_PATH = os.path.join(OUTPUT_DIR, "cleaned_data.csv")

LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "60"))
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "3"))
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "2500"))
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.3"))

MAX_OBSERVATION_CHARS = 4000
MAX_HEAD_ROWS = 5
MAX_SAMPLE_VALUES = 5
MAX_TOP_VALUES = 10
MAX_TOP_N = 10