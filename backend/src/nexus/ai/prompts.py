from dataclasses import dataclass
from string import Formatter

from nexus.ai.errors import PromptError


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: int
    system: str
    user: str

    @property
    def variables(self) -> set[str]:
        formatter = Formatter()
        return {
            field
            for template in (self.system, self.user)
            for _, field, _, _ in formatter.parse(template)
            if field
        }

    def render(self, values: dict[str, object]) -> list[dict[str, str]]:
        missing = self.variables - values.keys()
        extra = values.keys() - self.variables
        if missing or extra:
            raise PromptError("Prompt variables do not match the template")
        try:
            return [
                {"role": "system", "content": self.system.format_map(values)},
                {"role": "user", "content": self.user.format_map(values)},
            ]
        except (KeyError, ValueError):
            raise PromptError("Prompt variables could not be rendered") from None


class PromptRegistry:
    def __init__(self, templates: list[PromptTemplate] | None = None):
        self._templates: dict[tuple[str, int], PromptTemplate] = {}
        for template in templates or []:
            self.register(template)

    def register(self, template: PromptTemplate) -> None:
        key = (template.name, template.version)
        if not template.name or template.version < 1 or key in self._templates:
            raise PromptError("Prompt name and version must be unique and valid")
        self._templates[key] = template

    def get(self, name: str, version: int) -> PromptTemplate:
        try:
            return self._templates[(name, version)]
        except KeyError:
            raise PromptError("Prompt template was not found") from None
