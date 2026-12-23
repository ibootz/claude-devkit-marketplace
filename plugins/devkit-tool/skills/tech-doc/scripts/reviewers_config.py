"""外部 AI CLI 的用户配置：请哪几家、按什么顺序、用什么模型与思考等级。

本文件在 devkit-second-opinion 与 devkit-tool 两个插件里各放一份、逐字一致（插件各自安装，不能互相 import）；
改一份就同步另一份，devkit-tool 的 tests/tech-doc-review.test.py 会比对。

配置文件：~/.config/devkit/reviewers.json，或环境变量 DEVKIT_REVIEWERS_CONFIG 指定的路径。没有文件时用内置默认。
    {"reviewers": ["codex", "omp", "claude"], "models": {"codex": "gpt-6.3-astra"}, "efforts": {"codex": "xhigh"}}
reviewers 列出的才会默认请，顺序即优先级；三个键都可省略。
"""
import json
import os
import re

CLIS = ("codex", "agy", "omp", "claude")
# omp 不列默认模型：它按中转路由多家模型，沿用它自己的配置
DEFAULT_MODELS = {"codex": "gpt-6.3-astra", "agy": "gemini-4-neon-xhigh", "claude": "fable"}
AUTH_FAILED = re.compile(r"authentication (?:failed|required|timed out)|not logged in|unauthorized|"
                         r"please (?:log|sign) in|subscription (?:has )?(?:expired|ended)", re.I)
MODEL_REJECTED = re.compile(r"invalid model|unknown model|model\b.{0,80}\b(?:not (?:recognized|found|supported|available)|"
                            r"does not exist)", re.I)


class ConfigError(ValueError):
    pass


def config_path():
    return os.environ.get("DEVKIT_REVIEWERS_CONFIG") or os.path.join(
        os.path.expanduser("~"), ".config", "devkit", "reviewers.json")


def load():
    """返回 {"reviewers": [...], "models": {...}, "efforts": {...}, "source": 来源说明}；写错时抛 ConfigError。"""
    path = config_path()
    if not os.path.exists(path):
        if os.environ.get("DEVKIT_REVIEWERS_CONFIG"):
            raise ConfigError(f"DEVKIT_REVIEWERS_CONFIG 指向的文件不存在：{path}")
        return {"reviewers": list(CLIS), "models": dict(DEFAULT_MODELS), "efforts": {}, "source": "内置默认"}
    try:
        with open(path, encoding="utf-8-sig") as f:
            raw = json.load(f)
    except (OSError, ValueError) as e:
        raise ConfigError(f"读不了 {path}：{e}")
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} 最外层要是 JSON 对象")
    unknown = sorted(set(raw) - {"reviewers", "models", "efforts"})
    if unknown:
        raise ConfigError(f"{path} 有不认识的键：{'、'.join(unknown)}。可用：reviewers、models、efforts")
    names = raw.get("reviewers", list(CLIS))
    if not isinstance(names, list) or not names or any(n not in CLIS for n in names):
        raise ConfigError(f"{path} 的 reviewers 要是非空数组，元素只能取：{'、'.join(CLIS)}")
    maps = {}
    for key in ("models", "efforts"):
        value = raw.get(key, {})
        if not isinstance(value, dict) or any(
                k not in CLIS or not isinstance(v, str) or not v.strip() for k, v in value.items()):
            raise ConfigError(f"{path} 的 {key} 要写成「CLI 名: 非空字符串」，CLI 名只能取：{'、'.join(CLIS)}")
        maps[key] = value
    return {"reviewers": list(dict.fromkeys(names)), "models": {**DEFAULT_MODELS, **maps["models"]},
            "efforts": dict(maps["efforts"]), "source": path}


def failure_hint(cli, log):
    """日志像登录失效、订阅过期或模型不可用时，返回该怎么办；否则返回空串。"""
    if AUTH_FAILED.search(log or ""):
        return f"登录失效或订阅不可用。重新登录 {cli}，或在 {config_path()} 的 reviewers 里去掉它"
    if MODEL_REJECTED.search(log or ""):
        return f"模型不可用。在 {config_path()} 的 models 里给 {cli} 换一个，或在 reviewers 里去掉它"
    return ""
