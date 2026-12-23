"""One naming and validation policy for the supervisor and every role."""

BASE = "gpt-6.3-astra"
MODELS = [BASE, "gpt-6.2-sol", "gpt-6.1-terra"]
LEVELS = ["light", "medium", "high", "xhigh", "max"]
EFFORTS = LEVELS + ["low"]
POLICY = (
    "模型可选 " + "、".join(MODELS) + "。默认 Astra。"
    "推理强度从轻到重为 light（接口 low）、medium、high、xhigh、max。"
    "按实际需要为不同成员分别选择，保留用户明确指定的档位。"
)


def engine(model, effort):
    if model not in MODELS or effort not in EFFORTS:
        raise ValueError("模型或推理档位无效。")
    return model, "low" if effort == "light" else effort


def effective(p, model="", effort=""):
    m, e = engine(model or p.get("model", BASE), effort or p["effort"])
    return dict(p, model=m, effort=e)
