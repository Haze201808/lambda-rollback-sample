"""v1: 正しく動く版(Python)。"""

MAX_NAME_LENGTH = 10


def handler(event, context):
    name = event.get("name") if isinstance(event, dict) else None
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name は必須")
    name = name.strip()

    if len(name) > MAX_NAME_LENGTH:
        raise ValueError(f"name は{MAX_NAME_LENGTH}文字以内")

    return {
        "message": f"こんにちは、{name}さん",
        "release": "v1 (Python)",
        "lambda_version": context.function_version,
    }
