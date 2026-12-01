"""Shared production-view parsing; an unresearched luxury has no slider."""
import re

class ProductionViewError(ValueError):
    """The resource view cannot be interpreted; repeating worker allocations will not fix its shape."""


class LuxuryResearchRequired(ProductionViewError):
    """The game explicitly says luxury harvesting requires research."""


def production_template(payload, resource_type):
    template_data = None
    html = []
    for item in payload if isinstance(payload, list) else []:
        if not isinstance(item, list) or len(item) < 2:
            continue
        if item[0] == "updateTemplateData" and isinstance(item[1], dict):
            data = item[1].get("js_ResourceSlider")
            if isinstance(data, dict) and isinstance(data.get("slider"), dict):
                template_data = item[1]
                break
        if item[0] == "changeView" and isinstance(item[1], list):
            html.extend(part for part in item[1] if isinstance(part, str))
    if template_data is None:
        text = re.sub(r"<[^>]*>", " ", " ".join(html))
        # Only explicit research notices mean 'locked'. Missing/changed data
        # or a login redirect must not silently become a successful skip.
        if resource_type == "tradegood" and re.search(r"\bSe\s+pesquisar\b.*?\bRiqueza\b", text, re.I | re.S):
            raise LuxuryResearchRequired("Bem de luxo indisponível: pesquisa Riqueza pendente.")
        raise ProductionViewError(f"Não foi possível ler o controle de trabalhadores de {resource_type}; resposta do jogo sem slider válido.")
    return template_data
