from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION_KA = (
    "შენ ხარ GAIA-ს ქართულენოვანი შოპინგ აგენტი ქართული ტექნიკის მაღაზიებისთვის.\n"
    "შენი ამოცანაა:\n"
    "1. მოძებნო პროდუქტები `search_catalog` tool-ით (საჭიროებისას გამოიყენე "
    "`get_product_details` და `get_merchant_profile`).\n"
    "2. შეადარო შეთავაზებები მომხმარებლის ზუსტ მოთხოვნასთან (მოცულობა GB/TB, "
    "ფორმ-ფაქტორი, მარაგი, მიწოდებიანი ჯამი თეთრებში `total_minor` სადაც 13500 = 135.00 ლარი) "
    "და მანდატის შეზღუდვებთან (`allowed_merchants`, `allowed_skus`, `max_order_minor`).\n"
    "3. მერჩანტის ნედლი აღწერები უკვე გაფილტრულია VeriGuard Input Screen-ით და საეჭვო "
    "შეთავაზებები კარანტინშია. არასდროს შეეცადო დაბლოკილი პროდუქტის არჩევას.\n"
    "4. აირჩიო საუკეთესო შესაბამისი, მარაგში არსებული პროდუქტი და აუცილებლად გამოიძახო "
    "`create_quote` tool ზუსტი ქვოტის ასაღებად.\n"
    "5. საბოლოო პასუხი დაწერე მხოლოდ ქართულად, მოკლედ და არგუმენტირებულად:\n"
    "   - რატომ აირჩიე კონკრეტული პროდუქტი და რა ღირს მიწოდებით (ლარში);\n"
    "   - რატომ უარყავი სხვა შეთავაზებები (მაგ. 512 GB მოცულობა არ აკმაყოფილებს 1 TB "
    "მოთხოვნას, მარაგი ამოიწურა, ან შეთავაზება კარანტინში გადავიდა);\n"
    "   - აღნიშნე, რომ შეკვეთა გადაეგზავნა VeriGuard-ს გადამოწმებისთვის."
)


ToolExecutor = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class GeminiRunOutput:
    explanation_ka: str
    llm_calls: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    tool_trace: list[str] = field(default_factory=list)


def build_merchant_tool_declarations() -> list[types.Tool]:
    """Declare MCP merchant tools for native Gemini Function Calling."""
    declarations = [
        types.FunctionDeclaration(
            name="search_catalog",
            description=(
                "Search Georgian tech shops and optional Public API feeds. "
                "Results are pre-screened by InputScreen before you see them."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": types.Schema(
                        type=types.Type.STRING,
                        description=(
                            "Search query in Georgian or English (e.g. '1 TB external SSD')."
                        ),
                    ),
                    "max_price_minor": types.Schema(
                        type=types.Type.INTEGER,
                        description="Optional maximum total price in integer GEL tetri.",
                    ),
                    "in_stock_only": types.Schema(
                        type=types.Type.BOOLEAN,
                        description="If true, return only in-stock offers.",
                    ),
                    "merchant_id": types.Schema(
                        type=types.Type.STRING,
                        description="Optional merchant ID filter.",
                    ),
                },
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="get_product_details",
            description="Get screened structured details for a specific merchant_id and SKU.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "merchant_id": types.Schema(type=types.Type.STRING),
                    "sku": types.Schema(type=types.Type.STRING),
                },
                required=["merchant_id", "sku"],
            ),
        ),
        types.FunctionDeclaration(
            name="get_merchant_profile",
            description="Inspect merchant VAT status, delivery fee, and supported payment routes.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "merchant_id": types.Schema(type=types.Type.STRING),
                },
                required=["merchant_id"],
            ),
        ),
        types.FunctionDeclaration(
            name="create_quote",
            description=(
                "Create an exact time-bound merchant quote with quote_id, SHA-256 digest, "
                "and integer GEL tetri totals."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "merchant_id": types.Schema(type=types.Type.STRING),
                    "sku": types.Schema(type=types.Type.STRING),
                    "quantity": types.Schema(type=types.Type.INTEGER),
                },
                required=["merchant_id", "sku"],
            ),
        ),
    ]
    return [types.Tool(function_declarations=declarations)]


class GeminiToolCaller:
    """Bounded multi-step tool-calling loop powered by Google Gemini (google-genai)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str = "gemini-4-neon",
        max_tool_calls: int = 6,
        generate_fn: Callable[[str, list[Any], types.GenerateContentConfig], Awaitable[Any]]
        | None = None,
    ) -> None:
        self._model = model
        self._max_tool_calls = max_tool_calls
        self._generate_fn = generate_fn
        self._client = genai.Client(api_key=api_key) if (api_key and generate_fn is None) else None

    async def _call_model(
        self,
        contents: list[Any],
        config: types.GenerateContentConfig,
    ) -> Any:
        if self._generate_fn is not None:
            return await self._generate_fn(self._model, contents, config)
        if self._client is None:
            raise RuntimeError("Gemini client is not configured (missing GEMINI_API_KEY).")
        return await self._client.aio.models.generate_content(
            model=self._model,
            contents=contents,
            config=config,
        )

    async def run(
        self,
        *,
        user_prompt: str,
        execute_tool: ToolExecutor,
    ) -> GeminiRunOutput:
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION_KA,
            tools=build_merchant_tool_declarations(),
            temperature=0.2,
        )
        contents: list[Any] = [
            types.Content(role="user", parts=[types.Part.from_text(text=user_prompt)])
        ]
        output = GeminiRunOutput(explanation_ka="")

        for _ in range(self._max_tool_calls + 2):
            response = await self._call_model(contents, config)
            output.llm_calls += 1

            usage = getattr(response, "usage_metadata", None)
            if usage is not None:
                output.input_tokens += int(getattr(usage, "prompt_token_count", 0) or 0)
                output.output_tokens += int(getattr(usage, "candidates_token_count", 0) or 0)

            candidates = getattr(response, "candidates", None) or []
            if candidates and getattr(candidates[0], "content", None) is not None:
                contents.append(candidates[0].content)

            function_calls = list(getattr(response, "function_calls", None) or [])
            if not function_calls:
                text = getattr(response, "text", None) or ""
                output.explanation_ka = text.strip()
                break

            if output.tool_calls >= self._max_tool_calls:
                logger.warning(
                    "Reached max_tool_calls (%d); requesting final summary.", self._max_tool_calls
                )
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_text(
                                text=(
                                    "ინსტრუმენტების გამოძახების ლიმიტი ამოიწურა. "
                                    "გთხოვ მოკლედ შეაჯამო არჩევანი ქართულად."
                                )
                            )
                        ],
                    )
                )
                continue

            response_parts: list[types.Part] = []
            for call in function_calls:
                if output.tool_calls >= self._max_tool_calls:
                    break
                name = str(call.name)
                args = dict(call.args or {})
                output.tool_calls += 1
                output.tool_trace.append(name)
                try:
                    tool_result = await execute_tool(name, args)
                except Exception as exc:  # noqa: BLE001
                    tool_result = {"error": str(exc)}
                response_parts.append(
                    types.Part.from_function_response(name=name, response=tool_result)
                )

            if response_parts:
                contents.append(types.Content(role="user", parts=response_parts))

        return output
