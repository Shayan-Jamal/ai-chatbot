import re

# Guardrails pulls in torch/detoxify and can crash if torch is broken.
# Fall back to no-op guards so the app still starts.
input_guard = None
output_guard = None
_GUARDS_LOADED = False


def _load_guards() -> bool:
    global input_guard, output_guard, _GUARDS_LOADED
    if _GUARDS_LOADED:
        return input_guard is not None

    _GUARDS_LOADED = True
    try:
        from guardrails import Guard, OnFailAction
        from guardrails.hub import CompetitorCheck, DetectJailbreak, LlamaGuard7B, ToxicLanguage

        input_guard = Guard().use_many(
            DetectJailbreak(on_fail="exception"),
            LlamaGuard7B(
                policies=[
                    LlamaGuard7B.POLICY__NO_CRIMINAL_PLANNING,
                    LlamaGuard7B.POLICY__NO_SEXUAL_CONTENT,
                ],
                on_fail="exception",
            ),
        )
        output_guard = Guard().use_many(
            ToxicLanguage(threshold=0.5, validation_method="sentence", on_fail=OnFailAction.EXCEPTION),
            CompetitorCheck(["amazon", "ebay", "walmart", "temu"], on_fail=OnFailAction.EXCEPTION),
        )
        return True
    except Exception as exc:
        print(f"Guardrails disabled (app will run without ML guardrails): {exc}")
        input_guard = None
        output_guard = None
        return False


class FinancialGuardrail:
    @staticmethod
    def validate_discount(ai_text: str) -> bool:
        percentages = re.findall(r"(\d+)%", ai_text)
        return not any(int(pct) > 20 for pct in percentages)


class PrivacyGuardrail:
    @staticmethod
    def redact_pii(text: str) -> str:
        return re.sub(
            r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+",
            "[REDACTED_EMAIL]",
            text,
        )
