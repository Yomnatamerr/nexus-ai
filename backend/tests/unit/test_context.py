import json
from types import SimpleNamespace

from pydantic import BaseModel

from nexus.orchestration.context import TokenEstimator


class LookupArgs(BaseModel):
    query: str


def _tool(schema):
    return SimpleNamespace(name="lookup", description="Look up a value", args_schema=schema)


def test_count_tools_supports_pydantic_model_schema():
    estimator = TokenEstimator()
    tool = _tool(LookupArgs)

    count = estimator.count_tools([tool])

    expected = (
        estimator.count_text(
            json.dumps(
                [
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "schema": LookupArgs.model_json_schema(),
                    }
                ],
                ensure_ascii=False,
                default=str,
            )
        )
        + 16
    )
    assert count == expected


def test_count_tools_supports_dictionary_json_schema():
    estimator = TokenEstimator()
    schema = {"type": "object", "properties": {"query": {"type": "string"}}}
    tool = _tool(schema)

    count = estimator.count_tools([tool])

    expected = (
        estimator.count_text(
            json.dumps(
                [{"name": tool.name, "description": tool.description, "schema": schema}],
                ensure_ascii=False,
                default=str,
            )
        )
        + 16
    )
    assert count == expected


def test_count_tools_tolerates_missing_and_unsupported_schema():
    estimator = TokenEstimator()
    missing = SimpleNamespace(name="lookup", description="Look up a value")
    unsupported = _tool(object())

    count = estimator.count_tools([missing, unsupported])

    schemas = [
        {"name": missing.name, "description": missing.description, "schema": {}},
        {"name": unsupported.name, "description": unsupported.description, "schema": {}},
    ]
    assert count == estimator.count_text(json.dumps(schemas, ensure_ascii=False, default=str)) + 32
