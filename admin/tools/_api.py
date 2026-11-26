"""Lecture robuste des réponses JSON de l'API PrestaShop.

Particularités de PrestaShop :
- une liste vide est renvoyée comme `[]` au lieu de `{"orders": []}` ;
- `GET /orders/1?display=full` renvoie `{"orders": [{...}]}` (pluriel),
  alors que `GET /orders/1` renvoie `{"order": {...}}` (singulier).
"""


def json_dict(response) -> dict:
    """Corps JSON de la réponse, toujours sous forme de dict ({} si vide/erreur)."""
    try:
        data = response.json() if hasattr(response, "json") else response
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def single(response, singular: str, plural: str) -> dict:
    """Un seul objet, quel que soit le format renvoyé ({} si absent)."""
    data = json_dict(response)
    if isinstance(data.get(singular), dict):
        return data[singular]
    items = data.get(plural)
    if isinstance(items, list) and items and isinstance(items[0], dict):
        return items[0]
    return {}
